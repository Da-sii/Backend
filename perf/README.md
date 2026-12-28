# perf: 조회 API 쿼리 개선 (#294)

조회 API의 쿼리 수를 줄이는 작업(N+1 해소 포함)의 계획, 측정 도구, 측정 결과를 모아둔 폴더다.

## 문서

| 문서 | 내용 |
|---|---|
| [PLAN.md](PLAN.md) | 배경, 범위, **검증 기준**, 테스트 데이터와 실행 방법, 작업 단위, 진행 상태, 결정 사항. **먼저 읽을 것** |
| [BENCHMARK.md](BENCHMARK.md) | 측정 조건, before 결과, 응답시간 해석, 측정 스크립트 검증, after 측정 시 주의할 점, before/after 비교 결과와 차트, 운영 환경 배포 전후 비교, 용어와 표 읽는 법 |

## 현재 상태

before 측정, 정답 기록(리팩토링 전 코드), 쿼리 수 테스트까지 커밋했다 (2026-12-07, `4b4ded8`). 작업 단위 1(list / search / ranking, 2026-12-08), 2(main), 3(category), 4(rating_stats, 2026-12-09), 5(random_products), 6(product_detail, 2026-12-10)을 끝내고 쿼리 수를 `assertNumQueries`로 고정했다. 2026-12-11에 before/after를 같은 날 연달아 측정했다. 리팩토링한 8개 엔드포인트의 쿼리 수는 203개에서 31개로, avg 응답시간 합계는 77% 줄었다 ([BENCHMARK.md](BENCHMARK.md) 6장). 2026-12-11에 배포했고, 배포 전후 14일의 운영 데이터를 비교해 8개 중 6개 엔드포인트의 p50이 31\~76% 줄어든 것을 확인했다 (7장).
자세한 진행 상황은 [PLAN.md 6장](PLAN.md#6-진행-순서와-상태)에 있다.

## 파일

| 파일 | 내용 |
|---|---|
| `products/management/commands/benchmark_endpoints.py` | 측정 스크립트 (`python manage.py benchmark_endpoints --help`) |
| `perf/results_{label}.json` | 측정 결과와 조건 (커밋, 방식, 격리, N+1 기준, 테스트 계정, fixture, 체크포인트) |
| `perf/snapshots/{label}/{endpoint}.json` | 엔드포인트별 마지막 응답 본문 (키 정렬). 참고용 |

## 측정 실행

DB 접속 정보는 `.env`를 수정하지 않고 환경변수로 덮어쓴다.

```bash
DB_HOST=... DB_PORT=5432 DB_NAME=... DB_USER=... DB_PASSWORD=... \
  python manage.py benchmark_endpoints --label after --product-id 203 --review-id 17 --guide-id 1
```

- `--label`: before / after. 결과 파일 이름에 쓰임
- `--product-id`, `--review-id`, `--guide-id`: before와 **같은 값**이어야 비교 가능
- `--only NAME ...`: 일부 엔드포인트만 측정
- `--no-output`: 결과 파일 저장 안 함
