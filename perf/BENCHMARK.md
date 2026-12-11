# 성능 측정: 방법과 결과 (#294)

> 작업 배경과 계획은 [PLAN.md](PLAN.md)에 있다.


## 1. 측정 조건

| 항목 | 내용 |
|---|---|
| 측정 커밋 (before) | `3887029` (main, #293 머지 직후. 쿼리 개선 이전) |
| 측정 일시 (before) | 2026-12-07 17:12 KST |
| 실행 방법 | `python manage.py benchmark_endpoints --label before --product-id 203 --review-id 17 --guide-id 1` |
| 운영 DB 접속 | `.env`는 그대로 두고, 실행할 때만 `DB_*` 환경변수를 운영 값으로 덮어씀 (레포 밖 로컬 래퍼 스크립트 사용, 커밋하지 않음) |
| DB | Supabase 서울 리전 (`aws-1-ap-northeast-2`, session pooler 5432) |
| 호출 방식 | DRF `APIClient`로 Django를 프로세스 안에서 직접 호출 |
| 응답시간에 포함되는 것 | Django 처리 시간 + Django↔DB 왕복 시간 |
| 응답시간에 포함되지 않는 것 | 클라이언트↔서버 네트워크, 웹서버(gunicorn 등), 커넥션 생성 시간 |
| 반복 횟수 | 엔드포인트마다 워밍업 3회(버림) + 측정 30회 → avg / p50 / p95 |
| 쿼리 수 | `CaptureQueriesContext`로 요청 1회당 실행된 SQL 개수 (30회 평균. 이번 측정에서는 30회 모두 같은 값) |
| 테스트 계정 | `benchmark.baseline@dasii.local` (id 185, 비밀번호로 로그인 불가). `random_products`에만 사용 |
| fixture | 제품 203 (리뷰가 가장 많은 제품), 리뷰 17 (가장 최근 리뷰), 성분 가이드 1. **after도 같은 id로 측정할 것** |

### DB 변경 격리

`product_detail`은 호출할 때마다 `viewCount`를 올리고 `product_daily_view` 행을 생성하거나 갱신한다.
운영 DB를 오염시키지 않으려고 **요청마다 `transaction.atomic()` + `set_rollback(True)`로 감싸서 되돌렸다.**

- 5·10번째 엔드포인트 뒤와 마지막(15번째)에 `viewCount`, `product_daily_view` 행 수와 합계를 측정 전 값과 비교했고, 모두 같았다.
- 별도 검증으로 `product_detail`만 33회 호출해 본 결과도 측정 전후 값이 같았다.
- 부작용: 롤백 때문에 `product_detail`은 매 요청이 **"그날 첫 조회" 경로**(daily_view INSERT)를 탄다. 같은 제품을 그날 두 번째로 조회할 때보다 쿼리가 3개 많다.

### N+1 의심 판정 기준

마지막 측정 요청의 SQL에서 숫자와 문자열 값을 `?`로 바꾼 뒤, **같은 형태의 SQL이 3번 이상 반복되면** N+1 의심으로 표시했다.
쿼리가 많더라도 서로 다른 SQL이면 표시되지 않는다. 예를 들어 `product_detail`은 19개지만 모두 다른 집계 쿼리다.

## 2. 측정 대상

**측정 (15개, 모두 GET):** product_main, product_list, product_search, product_ranking, product_detail,
product_category, random_products, review_rating_stats, review_list, review_product_images, review_detail,
ingredient_guide_list, banner_list, ingredient_guide_detail, product_ranking_category

**제외:**

| 엔드포인트 | 제외 이유 |
|---|---|
| POST/PUT/DELETE 류 | 데이터를 변경하는 요청 |
| product_coupang_redirect | 외부 쿠팡 API를 호출해서 응답시간이 외부 서비스에 좌우됨 |
| mypage_user_info | 비로그인으로 호출하면 쿼리 없이 "로그인 필요"만 반환 (0쿼리, 0.5ms). 실제로 개선할 로그인 경로가 측정되지 않음 |
| review_user_check | 비로그인이면 쿼리 없이 바로 반환하는 경로만 측정됨 |
| user_reviews | 테스트 계정의 리뷰가 0개라 빈 목록만 측정됨 |

## 3. before 결과

### 응답시간 느린 순 (단위: ms)

| 엔드포인트 | avg | p50 | p95 | 쿼리 수 | 쿼리 시간 | N+1 의심 |
|---|---:|---:|---:|---:|---:|:---:|
| product_main | 919.0 | 925.1 | 1073.4 | 61 | 836.8 | ⚠️ |
| product_list | 511.4 | 505.7 | 596.1 | 32 | 463.9 | ⚠️ |
| product_search | 480.5 | 465.0 | 585.0 | 32 | 433.2 | ⚠️ |
| product_ranking | 447.4 | 443.3 | 498.3 | 32 | 400.5 | ⚠️ |
| product_detail | 265.1 | 260.1 | 317.5 | 19 | 237.6 |  |
| product_category | 203.5 | 200.3 | 243.9 | 12 | 181.7 | ⚠️ |
| random_products | 157.7 | 152.8 | 221.9 | 7 | 127.0 | ⚠️ |
| review_rating_stats | 107.2 | 106.1 | 116.9 | 8 | 96.5 | ⚠️ |
| review_list | 82.6 | 81.2 | 93.5 | 5 | 68.8 |  |
| review_product_images | 53.4 | 53.1 | 60.5 | 3 | 47.4 |  |
| ingredient_guide_list | 51.4 | 50.4 | 59.3 | 2 | 44.8 |  |
| banner_list | 43.7 | 42.0 | 52.8 | 2 | 36.2 |  |
| ingredient_guide_detail | 41.7 | 39.8 | 48.2 | 2 | 35.8 |  |
| review_detail | 38.3 | 38.1 | 40.9 | 2 | 32.1 |  |
| product_ranking_category | 34.5 | 34.4 | 43.0 | 1 | 28.8 |  |

### 응답시간 해석 배경

**응답시간의 약 89%가 쿼리 시간이다.** 응답시간은 대략 이렇게 나눌 수 있다.

```
응답시간 ≈ 쿼리 수 × (DB 왕복 시간 + DB 실행 시간) + Django 처리 시간(약 11%)
```

- **쿼리 1개의 비용은 대부분 네트워크 왕복이다 (추정).** 쿼리 1개당 평균 시간은 약 14ms이고, 쿼리 종류와 상관없이 비슷하다
  (예: product_list 464ms ÷ 32개 ≈ 14.5ms, review_detail 32ms ÷ 2개 ≈ 16ms).
  SQL 내용과 관계없이 비슷하다는 건, 시간 대부분이 SQL 실행이 아니라 DB까지 왕복하는 데 쓰인다는 뜻이다.
  `SELECT 1` 왕복이나 `EXPLAIN ANALYZE`로 따로 재지는 않았다.
- **그래서 N+1이 비싸다.** 왕복 비용은 쿼리마다 매번 든다. SQL이 무거워서가 아니라 왕복을 너무 많이 해서 느린 것이다.
  쿼리 수를 줄이면 네트워크 상태와 상관없이 그 비율만큼 왕복 비용이 줄어든다.
- **응답시간은 날마다 흔들린다.** 같은 커밋과 fixture로 12-04와 12-07에 잰 쿼리 수는 15개 모두 같았다.
  그런데 응답시간은 엔드포인트별로 -7%에서 +26%까지 달랐다 (예: product_main 772ms → 919ms).
  코드와 쿼리 수가 같으니 네트워크 왕복 시간이 달라진 것으로 보인다.
- **절대 시간은 운영 환경보다 크게 나온다.** 이 측정은 로컬 Mac에서 서울 Supabase로 왕복했다.
  운영은 Cloud Run(서울)에서 Supabase(서울)로 붙어서 왕복 시간이 더 짧을 가능성이 크다.
  ms 수치를 인용할 때는 "로컬에서 서울 DB로 측정"이라는 조건을 함께 적어야 한다.

**그래서 before/after는 같은 날 연달아 측정하고, 개선 효과는 쿼리 수를 1차 지표로 본다.**
쿼리 수와 감소 비율은 환경이 달라도 그대로 적용되고, 응답시간은 같은 날 측정한 before/after끼리만 비교한다.

### N+1 의심 엔드포인트와 반복되는 쿼리

| 엔드포인트 | 쿼리 수 | 반복되는 쿼리 |
|---|---:|---|
| product_main | 61 | 소분류마다 중분류 조회 ×14, 대분류 조회 ×14 / 제품마다 대표 이미지 조회 ×10 |
| product_list · product_search · product_ranking | 32 | 제품마다 대표 이미지 ×10, 리뷰 COUNT ×10, 리뷰 AVG ×10 (세 엔드포인트가 같은 패턴) |
| product_category | 12 | 중분류마다 소분류 조회 ×6 / 대분류마다 중분류 조회 ×3 |
| review_rating_stats | 8 | 별점(1~5)마다 COUNT ×5 |
| random_products | 7 | 제품마다 대표 이미지 ×3 |

N+1은 아니지만 쿼리가 많은 엔드포인트:

| 엔드포인트 | 쿼리 수 | 내용 |
|---|---:|---|
| product_detail | 19 | 리뷰 수, 평균, 성분 수, 소분류 등을 각각 별도 쿼리로 조회한다. 이 중 3개는 위에서 설명한 롤백 때문에 생기는 daily_view INSERT 경로다 |

## 4. 측정 스크립트 검증 (이전 측정값과 대조)

이전 스크립트(2026-08, 커밋 `55e03cc`에서 삭제)로 잰 쿼리 수와 비교했다.
이전 측정은 제품 2, 리뷰 8, 가이드 1을 썼다. 그래서 제품과 리뷰 id에 영향을 받는 엔드포인트는
**같은 id로 따로 측정(fixture A)해서** 데이터 차이를 빼고 비교했다.

| 엔드포인트 | 이전 | 이번 (B: 203/17) | 이번 (A: 2/8) | 차이 원인 |
|---|---:|---:|---:|---|
| product_main | 53 | 61 | – | **데이터.** 메인에 노출되는 소분류가 10개에서 14개로 늘었고, 소분류마다 2개씩 쿼리가 나간다 (+8). MainView 코드는 변경 없음 |
| product_ranking | 26 | 32 | – | **데이터.** 제품당 3개씩 쿼리가 나가는데, 일간 랭킹 대상이 8개에서 10개로 늘었다 (+6) |
| product_category | 9 | 12 | – | **데이터.** 중분류가 늘어서 중분류마다 나가는 소분류 조회가 늘었다 (+3) |
| product_detail | 15 | 19 | 19 | **코드 +1, 측정 방식 +3.** #284의 `get_smallCategories`가 쿼리를 1개 추가했다. 나머지 +3은 요청별 롤백 때문에 매번 daily_view INSERT 경로를 타서 생긴다. 이전 스크립트는 전체를 트랜잭션 하나로 묶어서, 워밍업 이후에는 이미 행이 있는 경로로 측정됐다 |
| product_list, product_search | 32 | 32 | – | 동일 |
| review_rating_stats | 8 | 8 | 8 | 동일 |
| random_products | 7 | 7 | – | 동일 |
| review_list | 5 | 5 | 5 | 동일 |
| review_product_images | 3 | 3 | 3 | 동일 |
| banner_list, ingredient_guide_list, ingredient_guide_detail, review_detail | 2 | 2 | 2 (review_detail) | 동일 |
| product_ranking_category | 1 | 1 | – | 동일 |

**결론:** 측정 방식 때문에 생긴 차이는 product_detail의 +3뿐이고, 원인도 설명된다.
나머지 차이는 데이터나 코드가 바뀌어서 생긴 것이다. 새 스크립트는 이전 스크립트와 같은 기준으로 측정하고 있다.

## 5. after 측정 시 주의할 점

- **fixture를 같게:** `--product-id 203 --review-id 17 --guide-id 1`
- **before와 같은 날 연달아 측정한다.** 응답시간은 날마다 최대 26%까지 흔들린다. 날짜가 다르면 before도 다시 재서 비교한다.
- **product_ranking(일간)은 그날 조회 데이터에 따라 대상 제품 수가 달라진다.** 쿼리 수를 비교할 때 `response_items`로 항목 수가 같은지 함께 확인해야 한다. 가능하면 before와 같은 날 측정하는 게 좋다.
- **random_products는 응답이 매번 랜덤이다.** 스냅샷으로 응답이 같은지 비교할 수 없고, 응답 구조만 비교할 수 있다.
- `perf/snapshots/before/`와 `after/`의 diff는 **참고용**이다. 운영 데이터가 계속 바뀌기 때문이다. 응답이 같은지에 대한 합격/불합격은 테스트로 판정한다 ([PLAN.md](PLAN.md) 3장).

## 6. before/after 결과 (2026-12-11)

### 측정 조건

| 항목 | before | after |
|---|---|---|
| 측정 커밋 | `273ce4e` (앱 코드는 `3887029`와 같음. 측정 스크립트만 추가된 커밋) | `2329632` (단위 1~6 + 쿼리 수 고정 테스트) |
| 측정 일시 | 2026-12-11 14:30 KST | 2026-12-11 14:32 KST (before 직후 연달아) |
| label | `before_1211` | `after_1211` |
| 네트워크 | 집 Wi-Fi | 집 Wi-Fi |

나머지 조건(DB, 호출 방식, 반복 횟수, fixture, 테스트 계정, 롤백 격리)은 1장과 같다.
12-07 before는 사무실 Wi-Fi에서 측정했다. 네트워크가 달라서 12-07 결과와 ms를 직접 비교하지 않고, 같은 날 연달아 잰 두 결과끼리만 비교한다.

- 두 측정 모두 체크포인트(5·10·15번째)에서 `viewCount`, `product_daily_view` 값이 측정 전과 같았다 (롤백 정상).
- 측정 조건이 같은지 확인하려고 `response_items`(응답 항목 수)를 비교했다. 15개 엔드포인트 모두 같았다 (예: product_ranking 10개, product_main 소분류 14개, 오늘의 제품 10개, 가이드 8개).

### 결과 (응답시간 단위: ms, before 응답시간 느린 순)

| 엔드포인트 | 쿼리 before | 쿼리 after | avg before | avg after | avg 변화 | p95 before | p95 after |
|---|---:|---:|---:|---:|---:|---:|---:|
| product_main | 61 | 3 | 672.4 | 76.0 | -89% | 741.8 | 79.4 |
| product_list | 32 | 2 | 410.9 | 72.3 | -82% | 595.0 | 75.7 |
| product_search | 32 | 2 | 392.4 | 71.1 | -82% | 453.8 | 76.0 |
| product_ranking | 32 | 2 | 378.6 | 43.8 | -88% | 423.8 | 49.5 |
| product_detail | 19 | 14 | 216.9 | 168.6 | -22% | 238.6 | 174.2 |
| product_category | 12 | 3 | 163.9 | 46.8 | -71% | 232.4 | 52.6 |
| random_products | 7 | 3 | 122.3 | 45.2 | -63% | 146.1 | 48.6 |
| review_rating_stats | 8 | 2 | 93.1 | 34.6 | -63% | 99.1 | 38.0 |
| review_list | 5 | 5 | 70.3 | 69.6 | -1% | 76.0 | 73.9 |
| review_product_images | 3 | 3 | 43.6 | 44.0 | +1% | 46.1 | 47.1 |
| banner_list | 2 | 2 | 37.8 | 36.0 | -5% | 56.4 | 40.5 |
| ingredient_guide_list | 2 | 2 | 36.3 | 36.9 | +2% | 44.9 | 40.0 |
| ingredient_guide_detail | 2 | 2 | 34.5 | 34.7 | +0% | 38.1 | 37.2 |
| review_detail | 2 | 2 | 34.2 | 35.4 | +4% | 37.2 | 42.1 |
| product_ranking_category | 1 | 1 | 31.5 | 30.7 | -3% | 44.0 | 32.4 |

- **리팩토링한 8개 엔드포인트:** 쿼리 수는 203개에서 31개로 줄었다. avg 응답시간 합계는 2,450.5ms에서 558.4ms로 77% 줄었다.
- **N+1 의심 표시:** before에는 7개였는데 after에는 0개다.
- **건드리지 않은 7개 엔드포인트:** 쿼리 수가 같고 응답시간 차이도 ±5% 안이다. 두 측정의 환경이 같았다는 근거로 볼 수 있다.
- **p95도 함께 줄었다.** 예를 들어 product_list의 p95는 595.0ms에서 75.7ms가 됐다. 쿼리 왕복이 많을수록 네트워크가 흔들릴 때 영향을 받는 횟수도 많아서, before는 응답시간 편차가 컸다.

### 테스트의 쿼리 수와 다른 이유

`test_query_counts.py`에 고정한 값과 benchmark의 쿼리 수는 측정 방식 때문에 다음처럼 다르다. before에도 똑같이 차이가 났다.

| 엔드포인트 | 테스트 | benchmark | 차이 원인 |
|---|---:|---:|---|
| random_products | 2 | 3 | benchmark는 JWT 토큰으로 인증해서 사용자 조회 쿼리가 1개 더 나간다. 테스트는 `force_authenticate`를 써서 이 쿼리가 없다 |
| product_detail | 11 | 14 | benchmark는 요청마다 롤백해서 매번 "그날 첫 조회" 경로(daily_view INSERT, +3)를 탄다 (1장 "DB 변경 격리") |

### 응답 스냅샷 비교

`perf/snapshots/before_1211/`과 `after_1211/`을 비교했다. 15개 중 13개는 같았다. 다른 2개는 응답에 랜덤 요소가 있어서 달라진 것이다.

- product_main: `randomGuides`만 다르다 (`order_by("?")`). `topProductsToday`와 `topSmallCategories`는 같다.
- random_products: 응답 자체가 랜덤이다 (5장).

응답이 같은지에 대한 합격/불합격은 여전히 테스트로 판정한다 ([PLAN.md](PLAN.md) 3장).

### 쿼리 1개당 비용

before의 product_list 기준으로 쿼리 1개당 약 11.4ms가 걸렸다 (364.9ms ÷ 32). 12-07 사무실 Wi-Fi에서는 약 14.5ms였다.
쿼리 1개당 왕복 비용은 네트워크마다 다르지만, 왕복 횟수를 줄인 효과는 어느 네트워크에서나 그대로 적용된다.
