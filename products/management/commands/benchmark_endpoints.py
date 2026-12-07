"""read-only API 엔드포인트의 응답시간·쿼리 수를 측정한다 (N+1 리팩토링 before/after 비교용).

- DRF APIClient로 in-process 호출하고, CaptureQueriesContext로 요청당 쿼리를 기록한다.
- 요청마다 transaction.atomic() + set_rollback(True)로 감싸 DB 변경(조회수 등)을 원복한다.
  쿼리 캡처는 atomic 안쪽에서 하므로 트랜잭션 제어문은 쿼리 수에 섞이지 않는다.
- CHECKPOINT_EVERY개 엔드포인트마다, 그리고 마지막에 viewCount·product_daily_view
  스냅샷을 baseline과 비교한다. 불일치하거나 DB 커넥션 에러가 나면 즉시 중단한다.
- 인증이 필요한 엔드포인트는 테스트 전용 계정(BENCHMARK_USER_EMAIL)의 JWT를 직접 발급해
  사용한다. 계정이 없으면 --create-user 없이는 만들지 않고 중단한다.
- 결과 JSON에는 측정 커밋, 측정 방식, 격리 방식, N+1 판정 기준, 테스트 계정 정보를 함께
  기록해 파일만 보고도 측정 조건을 알 수 있게 한다.
- 애플리케이션 코드(views/serializers/models)는 수정하지 않는다.

실행 예:
    DB_HOST=... DB_PORT=... DB_NAME=... DB_USER=... DB_PASSWORD=... \\
        python manage.py benchmark_endpoints --label before
    # rollback 검증: product_detail만 33회(워밍업 3 + 측정 30) 호출
    python manage.py benchmark_endpoints --only product_detail --no-output
"""

import contextlib
import io
import json
import re
import statistics
import subprocess
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, InterfaceError, OperationalError, connection
from django.db import transaction
from django.db.models import Count, Sum
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from products.models import IngredientGuide, Product, ProductDailyView
from review.models import Review
from users.utils import generate_jwt_tokens_with_metadata

BENCHMARK_USER_EMAIL = "benchmark.baseline@dasii.local"
N1_TEMPLATE_THRESHOLD = 3  # 같은 형태의 쿼리가 이 횟수 이상 반복되면 N+1 의심
CHECKPOINT_EVERY = 5

CONNECTION_ERRORS = (OperationalError, InterfaceError)


def build_endpoint_plan(ids):
    """(name, path, params, use_auth). 경로·파라미터·순서는 이전 측정을 따른다."""
    pid, rid, gid = ids["product_id"], ids["review_id"], ids["guide_id"]
    return [
        ("product_ranking", "/products/ranking/", {"period": "daily"}, False),
        ("product_ranking_category", "/products/ranking/category/", {}, False),
        ("product_list", "/products/list/", {}, False),
        ("product_category", "/products/category/", {}, False),
        ("product_search", "/products/search/", {}, False),
        ("product_main", "/products/main/", {}, False),
        ("banner_list", "/banners/", {}, False),
        ("ingredient_guide_list", "/ingredients/guides/", {}, False),
        ("product_detail", f"/products/{pid}/", {}, False),
        ("review_list", f"/review/product/{pid}/reviews/0/", {}, False),
        ("review_product_images", f"/review/product/{pid}/images/0/", {}, False),
        ("review_rating_stats", f"/review/product/{pid}/rating/", {}, False),
        ("ingredient_guide_detail", f"/ingredients/guides/{gid}/", {}, False),
        ("review_detail", f"/review/detail/{rid}/", {}, False),
        ("random_products", "/review/random-products/", {}, True),
    ]


EXCLUDED = [
    "product_coupang_redirect: 외부 쿠팡 API 호출",
    "POST/PUT/DELETE류: 데이터 변경 요청",
    "mypage_user_info: 로그인 경로를 재려면 테스트 계정 토큰이 필요한데, 이전 측정은"
    " 비로그인으로 즉시 반환되는 경로(쿼리 0개)만 재서 의미가 없어 제외",
    "review_user_check: 비로그인이면 쿼리 없이 즉시 반환되는 경로만 측정돼 제외",
    "user_reviews: 테스트 계정의 리뷰가 0개라 빈 목록만 측정돼 제외",
]

METHOD = {
    "client": "DRF APIClient (Django test client, in-process 호출)",
    "network": "클라이언트↔Django 네트워크 시간 미포함. Django↔DB 왕복 시간은 포함",
    "timer": "client.get() 호출 직전~직후 (time.perf_counter)",
    "query_capture": "CaptureQueriesContext, 요청 트랜잭션 안쪽에서 캡처"
    " (BEGIN/ROLLBACK 미포함, 뷰 내부 SAVEPOINT는 포함)",
}

ISOLATION = (
    "요청마다 transaction.atomic() + set_rollback(True)로 감싸 DB 변경을 원복한다."
    " product_detail은 실제로 viewCount를 올리고 product_daily_view를 생성/갱신하지만"
    " 요청 종료 시 롤백된다. checkpoints의 스냅샷이 baseline과 같다는 것이 그 확인이다."
    " 롤백 때문에 product_detail은 매 요청이 '그날 첫 조회' 경로"
    "(daily_view INSERT + SAVEPOINT)를 탄다."
)

N1_RULE = {
    "threshold": N1_TEMPLATE_THRESHOLD,
    "description": "마지막 측정 요청의 SQL에서 문자열·숫자 리터럴을 ?로 바꾼 뒤,"
    " 같은 형태가 threshold회 이상 반복되면 N+1 의심으로 표시(상위 3개).",
    "note": "쿼리가 많아도 서로 다른 형태라면 표시되지 않는다 (예: product_detail).",
}


def normalize_sql(sql):
    sql = re.sub(r"'[^']*'", "?", sql)
    sql = re.sub(r"\b\d+\b", "?", sql)
    return sql.strip()


def detect_n1(queries):
    templates = {}
    for q in queries:
        key = normalize_sql(q["sql"])
        templates[key] = templates.get(key, 0) + 1
    suspects = [(t, c) for t, c in templates.items() if c >= N1_TEMPLATE_THRESHOLD]
    return sorted(suspects, key=lambda x: -x[1])


def git_info():
    def run(*args):
        return subprocess.run(
            ["git", *args],
            cwd=settings.BASE_DIR,
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()

    return {
        "commit": run("rev-parse", "HEAD"),
        "branch": run("branch", "--show-current"),
        "modified_tracked_files": run("diff", "--name-only", "HEAD").splitlines(),
    }


def response_items(body):
    """응답 본문의 최상위 리스트 길이 (페이지 크기·데이터 양 기록용)."""
    if isinstance(body, list):
        return {"_root": len(body)}
    if isinstance(body, dict):
        return {k: len(v) for k, v in body.items() if isinstance(v, list)}
    return {}


def percentile(sorted_vals, pct):
    k = (len(sorted_vals) - 1) * pct
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def db_snapshot(product_id):
    """viewCount·product_daily_view 상태. 요청 트랜잭션 밖(롤백 이후)에서만 호출한다."""
    totals = Product.objects.aggregate(total=Sum("viewCount"))
    daily = ProductDailyView.objects.aggregate(rows=Count("id"), views=Sum("views"))
    return {
        "product_id": product_id,
        "view_count": Product.objects.get(id=product_id).viewCount,
        "total_view_count": totals["total"] or 0,
        "daily_view_row_count": daily["rows"],
        "daily_view_sum": daily["views"] or 0,
    }


class SnapshotMismatch(Exception):
    pass


class Command(BaseCommand):
    help = "read-only 엔드포인트 응답시간·쿼리 수 벤치마크 (요청별 rollback)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--label", default="before", help="결과 라벨 (before/after)"
        )
        parser.add_argument("--warmup", type=int, default=3)
        parser.add_argument("--iterations", type=int, default=30)
        parser.add_argument(
            "--only", nargs="+", metavar="NAME", help="지정한 엔드포인트만 측정"
        )
        parser.add_argument("--product-id", type=int, help="기본: 리뷰 가장 많은 제품")
        parser.add_argument("--review-id", type=int, help="기본: 가장 최근 리뷰")
        parser.add_argument("--guide-id", type=int, help="기본: 첫 번째 성분 가이드")
        parser.add_argument(
            "--output-dir",
            default=str(Path(settings.BASE_DIR) / "perf"),
            help="results_{label}.json·snapshots/{label}/ 저장 위치",
        )
        parser.add_argument(
            "--no-output", action="store_true", help="결과·스냅샷 파일을 저장하지 않음"
        )
        parser.add_argument(
            "--create-user",
            action="store_true",
            help="테스트 계정이 없을 때 생성 허용 (비밀번호 사용 불가 계정)",
        )

    # ------------------------------------------------------------------ setup
    def get_auth_headers(self, create_user):
        User = get_user_model()
        user = User.objects.filter(email=BENCHMARK_USER_EMAIL).first()
        if user is None:
            if not create_user:
                raise CommandError(
                    f"테스트 계정 {BENCHMARK_USER_EMAIL} 이 DB에 없습니다. "
                    "생성하려면 --create-user 를 붙여 다시 실행하세요."
                )
            user = User.objects.create(
                email=BENCHMARK_USER_EMAIL,
                nickname="benchmark_baseline",
                phone_number="010-0000-0000",
                is_terms_agreed=True,
                is_active=True,
            )
            user.set_unusable_password()
            user.save(update_fields=["password"])
            self.stdout.write(f"[INFO] 테스트 계정 생성: {user.email} (id={user.id})")
        else:
            self.stdout.write(f"[INFO] 테스트 계정 재사용: {user.email} (id={user.id})")
        tokens = generate_jwt_tokens_with_metadata(user, token_type="email")
        user_info = {
            "id": user.id,
            "email": user.email,
            "review_count": Review.objects.filter(user=user).count(),
        }
        return {"HTTP_AUTHORIZATION": f"Bearer {tokens['access']}"}, user_info

    def pick_fixture_ids(self, opts):
        ids = {
            "product_id": opts["product_id"],
            "review_id": opts["review_id"],
            "guide_id": opts["guide_id"],
        }
        if ids["product_id"] is None:
            p = (
                Product.objects.annotate(rc=Count("reviews"))
                .order_by("-rc", "id")
                .first()
            )
            ids["product_id"] = p.id if p else None
        if ids["review_id"] is None:
            r = Review.objects.order_by("-id").first()
            ids["review_id"] = r.id if r else None
        if ids["guide_id"] is None:
            g = IngredientGuide.objects.order_by("id").first()
            ids["guide_id"] = g.id if g else None
        missing = [k for k, v in ids.items() if v is None]
        if missing:
            raise CommandError(f"fixture를 찾을 수 없습니다: {missing}")
        return ids

    # -------------------------------------------------------------- measuring
    def call_once(self, client, path, params, headers):
        """요청 1회를 트랜잭션으로 감싸 실행하고 롤백한다."""
        quiet = io.StringIO()
        with transaction.atomic():
            with CaptureQueriesContext(connection) as ctx:
                t0 = time.perf_counter()
                with contextlib.redirect_stdout(quiet):
                    resp = client.get(path, params, **headers)
                elapsed = (time.perf_counter() - t0) * 1000
            transaction.set_rollback(True)
        return resp, elapsed, ctx.captured_queries

    def run_endpoint(self, client, name, path, params, use_auth, auth_headers, opts):
        headers = auth_headers if use_auth else {}
        warmup, iterations = opts["warmup"], opts["iterations"]
        for _ in range(warmup):
            self.call_once(client, path, params, headers)

        durations, counts, qtimes = [], [], []
        resp = queries = None
        for _ in range(iterations):
            resp, elapsed, queries = self.call_once(client, path, params, headers)
            durations.append(elapsed)
            counts.append(len(queries))
            qtimes.append(sum(float(q["time"]) for q in queries) * 1000)

        durations.sort()
        suspects = detect_n1(queries)
        return {
            "name": name,
            "method": "GET",
            "path": path,
            "params": params,
            "auth": use_auth,
            "status_code": resp.status_code,
            "avg_ms": round(statistics.mean(durations), 2),
            "p50_ms": round(percentile(durations, 0.50), 2),
            "p95_ms": round(percentile(durations, 0.95), 2),
            "avg_query_count": round(statistics.mean(counts), 1),
            "min_query_count": min(counts),
            "max_query_count": max(counts),
            "avg_query_time_ms": round(statistics.mean(qtimes), 2),
            "n1_suspects": [{"template": t, "count": c} for t, c in suspects[:3]],
        }, resp

    @staticmethod
    def response_body(resp):
        try:
            return json.loads(resp.content.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {"_non_json_body": resp.content.decode("utf-8", "replace")}

    # ------------------------------------------------------------------- main
    def handle(self, *args, **opts):
        label = opts["label"]
        out_dir = Path(opts["output_dir"])
        snap_dir = out_dir / "snapshots" / label

        db = connection.settings_dict
        self.stdout.write(f"[INFO] DB: {db['HOST']}:{db['PORT']}/{db['NAME']}")

        auth_headers, user_info = self.get_auth_headers(opts["create_user"])
        ids = self.pick_fixture_ids(opts)
        self.stdout.write(f"[INFO] fixture ids: {ids}")

        plan = build_endpoint_plan(ids)
        if opts["only"]:
            known = {p[0] for p in plan}
            unknown = set(opts["only"]) - known
            if unknown:
                raise CommandError(f"알 수 없는 엔드포인트: {sorted(unknown)}")
            plan = [p for p in plan if p[0] in opts["only"]]

        client = APIClient(SERVER_NAME="127.0.0.1")
        baseline = db_snapshot(ids["product_id"])
        self.stdout.write(f"[INFO] baseline snapshot: {baseline}")

        results, checkpoints, bodies = [], [], {}
        status, abort_reason, connection_lost = "completed", None, False
        total = len(plan)
        try:
            for idx, (name, path, params, use_auth) in enumerate(plan, start=1):
                self.stdout.write(f"[RUN {idx}/{total}] {name} {path}")
                result, resp = self.run_endpoint(
                    client, name, path, params, use_auth, auth_headers, opts
                )
                bodies[name] = self.response_body(resp)
                result["response_items"] = response_items(bodies[name])
                results.append(result)

                if idx % CHECKPOINT_EVERY == 0 and idx != total:
                    snap = db_snapshot(ids["product_id"])
                    ok = snap == baseline
                    checkpoints.append({"after_n": idx, "snapshot": snap, "ok": ok})
                    self.stdout.write(
                        f"[CHECKPOINT {idx}/{total}] {'OK' if ok else 'MISMATCH'} {snap}"
                    )
                    if not ok:
                        raise SnapshotMismatch(f"#{idx} {name} 이후 스냅샷 불일치")
        except CONNECTION_ERRORS as e:
            status, abort_reason = "aborted", f"DB 커넥션 에러: {type(e).__name__}: {e}"
            connection_lost = True
        except SnapshotMismatch as e:
            status, abort_reason = "aborted", str(e)
        except DatabaseError as e:
            status, abort_reason = "aborted", f"DB 에러: {type(e).__name__}: {e}"

        final = None
        if not connection_lost:
            try:
                final = db_snapshot(ids["product_id"])
            except CONNECTION_ERRORS as e:
                self.stderr.write(f"[WARN] 최종 스냅샷 실패: {e}")
        final_ok = final == baseline if final is not None else None
        checkpoints.append({"after_n": len(results), "snapshot": final, "ok": final_ok})

        payload = {
            "label": label,
            "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            **git_info(),
            "db_host": db["HOST"],
            "method": METHOD,
            "isolation": ISOLATION,
            "n1_rule": N1_RULE,
            "warmup_per_endpoint": opts["warmup"],
            "iterations_per_endpoint": opts["iterations"],
            "status": status,
            "abort_reason": abort_reason,
            "completed_endpoints": len(results),
            "planned_endpoints": total,
            "benchmark_user": user_info,
            "fixture_ids": ids,
            "baseline_snapshot": baseline,
            "checkpoints": checkpoints,
            "final_snapshot_ok": final_ok,
            "results": results,
            "excluded": EXCLUDED,
        }

        if not opts["no_output"]:
            snap_dir.mkdir(parents=True, exist_ok=True)
            if not opts["only"]:
                # 전체 측정이면 이전 실행의 스냅샷(제외된 엔드포인트 포함)을 지우고 새로 쓴다
                for old in snap_dir.glob("*.json"):
                    old.unlink()
            for name, body in bodies.items():
                with open(snap_dir / f"{name}.json", "w", encoding="utf-8") as f:
                    json.dump(body, f, ensure_ascii=False, indent=2, sort_keys=True)
                    f.write("\n")
            result_path = out_dir / f"results_{label}.json"
            with open(result_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.write("\n")
            self.stdout.write(f"[INFO] 저장: {result_path}, {snap_dir}/")

        self.print_tables(results)
        self.stdout.write(
            f"\n[SNAPSHOT] baseline={baseline}\n[SNAPSHOT] final   ={final} "
            f"-> {'OK (rollback 정상)' if final_ok else 'MISMATCH/UNKNOWN'}"
        )
        if status != "completed":
            raise CommandError(
                f"측정 중단: {abort_reason} ({len(results)}/{total} 완료)"
            )
        if final_ok is not True:
            raise CommandError("최종 스냅샷이 baseline과 다릅니다.")

    def print_tables(self, results):
        if not results:
            return
        header = (
            f"{'name':26s} {'st':>3s} {'avg':>8s} {'p50':>8s} {'p95':>8s} "
            f"{'q':>6s} {'q(min-max)':>10s} {'qtime':>8s}  n1"
        )

        def row(r):
            n1 = "N+1?" if r["n1_suspects"] else ""
            return (
                f"{r['name']:26s} {r['status_code']:3d} {r['avg_ms']:8.1f} "
                f"{r['p50_ms']:8.1f} {r['p95_ms']:8.1f} {r['avg_query_count']:6.1f} "
                f"{str(r['min_query_count']) + '-' + str(r['max_query_count']):>10s} "
                f"{r['avg_query_time_ms']:8.1f}  {n1}"
            )

        self.stdout.write("\n=== 응답시간 느린 순 (ms) ===\n" + header)
        for r in sorted(results, key=lambda x: -x["avg_ms"]):
            self.stdout.write(row(r))
        self.stdout.write("\n=== 쿼리 많은 순 ===\n" + header)
        for r in sorted(results, key=lambda x: (-x["avg_query_count"], -x["avg_ms"])):
            self.stdout.write(row(r))
