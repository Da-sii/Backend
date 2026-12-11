# perf: N+1 쿼리 리팩토링 (#294)

조회 API의 N+1 쿼리를 없애는 작업의 계획, 측정 도구, 측정 결과를 모아둔 폴더예요.

## 문서

| 문서 | 내용 |
|---|---|
| [PLAN.md](PLAN.md) | 배경, 범위, **검증 기준**, 테스트 데이터와 실행 방법, 작업 단위, 진행 상태, 결정 사항. **먼저 읽으세요** |
| [BENCHMARK.md](BENCHMARK.md) | 측정 조건, before 결과, 응답시간 해석, 측정 스크립트 검증, after 측정 시 주의할 점, before/after 비교 결과 |

## 현재 상태

before 측정, 정답 기록(리팩토링 전 코드), 쿼리 수 테스트까지 커밋했어요 (2026-12-07, `4b4ded8`). 작업 단위 1(list / search / ranking, 2026-12-08), 2(main), 3(category), 4(rating_stats, 2026-12-09), 5(random_products), 6(product_detail, 2026-12-10)을 끝내고 쿼리 수를 `assertNumQueries`로 고정했어요. 2026-12-11에 before/after를 같은 날 연달아 측정했어요. 리팩토링한 8개 엔드포인트의 쿼리 수는 203개에서 31개로, avg 응답시간 합계는 77% 줄었어요 ([BENCHMARK.md](BENCHMARK.md) 6장).
자세한 진행 상황은 [PLAN.md 6장](PLAN.md#6-진행-순서와-상태)에 있어요.

## 파일

| 파일 | 내용 |
|---|---|
| `products/management/commands/benchmark_endpoints.py` | 측정 스크립트 (`python manage.py benchmark_endpoints --help`) |
| `perf/results_{label}.json` | 측정 결과와 조건 (커밋, 방식, 격리, N+1 기준, 테스트 계정, fixture, 체크포인트) |
| `perf/snapshots/{label}/{endpoint}.json` | 엔드포인트별 마지막 응답 본문 (키 정렬). 참고용 |

## 측정 실행

DB 접속 정보는 `.env`를 수정하지 않고 환경변수로 덮어써요.

```bash
DB_HOST=... DB_PORT=5432 DB_NAME=... DB_USER=... DB_PASSWORD=... \
  python manage.py benchmark_endpoints --label after --product-id 203 --review-id 17 --guide-id 1
```

- `--label`: before / after. 결과 파일 이름에 쓰여요
- `--product-id`, `--review-id`, `--guide-id`: before와 **같은 값**을 써야 비교할 수 있어요
- `--only NAME ...`: 일부 엔드포인트만 측정해요
- `--no-output`: 결과 파일을 저장하지 않아요
