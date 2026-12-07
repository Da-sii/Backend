"""계약 테스트(정답 비교·쿼리 수) 공통 도구.

- 로컬 DB 확인: 테스트 DB는 설정된 DB 서버에 test_<이름>으로 만들어진다. 운영 DB 접속 정보로
  실행하면 운영 서버에 임시 DB를 만들게 되므로, 이 모듈을 import하는 시점(테스트 DB 생성 전)에
  호스트가 로컬이 아니면 중단한다.
- 정답 비교: 응답을 JSON 텍스트로 바꿔 정답 파일과 비교한다. 텍스트로 비교하므로
  3과 3.0, null과 0 같은 타입 차이도 잡힌다. UPDATE_GOLDEN=1이면 비교 대신 정답을 기록한다.
"""

import json
import os
from pathlib import Path

from django.conf import settings

LOCAL_DB_HOSTS = {"", "localhost", "127.0.0.1", "::1"}

_db_host = settings.DATABASES["default"].get("HOST", "")
if _db_host not in LOCAL_DB_HOSTS:
    raise RuntimeError(
        f"테스트는 로컬 DB에서만 실행할 수 있습니다 (현재 DB_HOST={_db_host!r}). "
        "운영 DB 환경변수를 덮어쓰지 않은 상태로 실행하세요."
    )

UPDATE_GOLDEN = os.environ.get("UPDATE_GOLDEN") == "1"


def to_golden_text(status_code, body):
    payload = {"status": status_code, "body": body}
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def assert_golden(testcase, golden_dir, name, response, normalize=None):
    """response를 golden_dir/name.json과 비교한다. normalize(body)로 랜덤 순서 등을 정리할 수 있다."""
    body = response.json()
    if normalize is not None:
        body = normalize(body)
    actual = to_golden_text(response.status_code, body)
    path = Path(golden_dir) / f"{name}.json"

    if UPDATE_GOLDEN:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(actual, encoding="utf-8")
        return

    if not path.exists():
        testcase.fail(f"정답 파일이 없습니다: {path} (UPDATE_GOLDEN=1로 기록하세요)")
    testcase.maxDiff = None
    testcase.assertEqual(
        actual, path.read_text(encoding="utf-8"), f"정답과 다름: {name}"
    )
