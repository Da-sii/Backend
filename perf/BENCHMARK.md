# 성능 측정: 방법과 결과 (#294)

> 작업 배경과 계획은 [PLAN.md](PLAN.md)를 보세요.


## 1. 측정 조건

| 항목 | 내용 |
|---|---|
| 측정 커밋 (before) | `3887029` (main, #293 머지 직후. N+1 리팩토링 이전) |
| 측정 일시 (before) | 2026-12-07 17:12 KST |
| 실행 방법 | `python manage.py benchmark_endpoints --label before --product-id 203 --review-id 17 --guide-id 1` |
| 운영 DB 접속 | `.env`는 그대로 두고, 실행할 때만 `DB_*` 환경변수를 운영 값으로 덮어써요 (레포 밖 로컬 래퍼 스크립트 사용, 커밋하지 않음) |
| DB | Supabase 서울 리전 (`aws-1-ap-northeast-2`, session pooler 5432) |
| 호출 방식 | DRF `APIClient`로 Django를 프로세스 안에서 직접 호출 |
| 응답시간에 포함되는 것 | Django 처리 시간 + Django↔DB 왕복 시간 |
| 응답시간에 포함되지 않는 것 | 클라이언트↔서버 네트워크, 웹서버(gunicorn 등), 커넥션 생성 시간 |
| 반복 횟수 | 엔드포인트마다 워밍업 3회(버림) + 측정 30회 → avg / p50 / p95 |
| 쿼리 수 | `CaptureQueriesContext`로 요청 1회당 실행된 SQL 개수 (30회 평균. 이번 측정에서는 30회 모두 같은 값) |
| 테스트 계정 | `benchmark.baseline@dasii.local` (id 185, 비밀번호로 로그인 불가). `random_products`에만 사용 |
| fixture | 제품 203 (리뷰가 가장 많은 제품), 리뷰 17 (가장 최근 리뷰), 성분 가이드 1. **after도 같은 id로 측정해야 해요** |

### DB 변경 격리

`product_detail`은 호출할 때마다 `viewCount`를 올리고 `product_daily_view` 행을 생성하거나 갱신해요.
운영 DB를 오염시키지 않으려고 **요청마다 `transaction.atomic()` + `set_rollback(True)`로 감싸서 되돌렸어요.**

- 5·10번째 엔드포인트 뒤와 마지막(15번째)에 `viewCount`, `product_daily_view` 행 수와 합계를 측정 전 값과 비교했고, 모두 같았어요.
- 별도 검증으로 `product_detail`만 33회 호출해 본 결과도 측정 전후 값이 같았어요.
- 부작용: 롤백 때문에 `product_detail`은 매 요청이 **"그날 첫 조회" 경로**(daily_view INSERT)를 타요. 같은 제품을 그날 두 번째로 조회할 때보다 쿼리가 3개 많아요.

### N+1 의심 판정 기준

마지막 측정 요청의 SQL에서 숫자와 문자열 값을 `?`로 바꾼 뒤, **같은 형태의 SQL이 3번 이상 반복되면** N+1 의심으로 표시했어요.
쿼리가 많더라도 서로 다른 SQL이면 표시되지 않아요. 예를 들어 `product_detail`은 19개지만 모두 다른 집계 쿼리예요.

## 2. 측정 대상

**측정 (15개, 모두 GET):** product_main, product_list, product_search, product_ranking, product_detail,
product_category, random_products, review_rating_stats, review_list, review_product_images, review_detail,
ingredient_guide_list, banner_list, ingredient_guide_detail, product_ranking_category

**제외:**

| 엔드포인트 | 제외 이유 |
|---|---|
| POST/PUT/DELETE 류 | 데이터를 변경하는 요청 |
| product_coupang_redirect | 외부 쿠팡 API를 호출해서 응답시간이 외부 서비스에 좌우돼요 |
| mypage_user_info | 비로그인으로 호출하면 쿼리 없이 "로그인 필요"만 반환해요 (0쿼리, 0.5ms). 실제로 개선할 로그인 경로가 측정되지 않아요 |
| review_user_check | 비로그인이면 쿼리 없이 바로 반환하는 경로만 측정돼요 |
| user_reviews | 테스트 계정의 리뷰가 0개라 빈 목록만 측정돼요 |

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

**응답시간의 약 89%가 쿼리 시간이에요.** 응답시간은 대략 이렇게 나눌 수 있어요.

```
응답시간 ≈ 쿼리 수 × (DB 왕복 시간 + DB 실행 시간) + Django 처리 시간(약 11%)
```

- **쿼리 1개의 비용은 대부분 네트워크 왕복이에요 (추정).** 쿼리 1개당 평균 시간은 약 14ms이고, 쿼리 종류와 상관없이 비슷해요
  (예: product_list 464ms ÷ 32개 ≈ 14.5ms, review_detail 32ms ÷ 2개 ≈ 16ms).
  SQL 내용과 관계없이 비슷하다는 건, 시간 대부분이 SQL 실행이 아니라 DB까지 왕복하는 데 쓰인다는 뜻이에요.
  `SELECT 1` 왕복이나 `EXPLAIN ANALYZE`로 따로 재지는 않았어요.
- **그래서 N+1이 비싸요.** 왕복 비용은 쿼리마다 매번 들어요. SQL이 무거워서가 아니라 왕복을 너무 많이 해서 느린 거예요.
  쿼리 수를 줄이면 네트워크 상태와 상관없이 그 비율만큼 왕복 비용이 줄어요.
- **응답시간은 날마다 흔들려요.** 같은 커밋과 fixture로 12-04와 12-07에 잰 쿼리 수는 15개 모두 같았어요.
  그런데 응답시간은 엔드포인트별로 -7%에서 +26%까지 달랐어요 (예: product_main 772ms → 919ms).
  코드와 쿼리 수가 같으니 네트워크 왕복 시간이 달라진 것으로 보여요.
- **절대 시간은 운영 환경보다 크게 나와요.** 이 측정은 로컬 Mac에서 서울 Supabase로 왕복했어요.
  운영은 Cloud Run(서울)에서 Supabase(서울)로 붙어서 왕복 시간이 더 짧을 가능성이 커요.
  ms 수치를 인용할 때는 "로컬에서 서울 DB로 측정"이라는 조건을 함께 적어야 해요.

**그래서 before/after는 같은 날 연달아 측정하고, 개선 효과는 쿼리 수를 1차 지표로 봐요.**
쿼리 수와 감소 비율은 환경이 달라도 그대로 적용되고, 응답시간은 같은 날 측정한 before/after끼리만 비교해요.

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
| product_detail | 19 | 리뷰 수, 평균, 성분 수, 소분류 등을 각각 별도 쿼리로 조회해요. 이 중 3개는 위에서 설명한 롤백 때문에 생기는 daily_view INSERT 경로예요 |

## 4. 측정 스크립트 검증 (이전 측정값과 대조)

이전 스크립트(2026-08, 커밋 `55e03cc`에서 삭제)로 잰 쿼리 수와 비교했어요.
이전 측정은 제품 2, 리뷰 8, 가이드 1을 썼어요. 그래서 제품과 리뷰 id에 영향을 받는 엔드포인트는
**같은 id로 따로 측정(fixture A)해서** 데이터 차이를 빼고 비교했어요.

| 엔드포인트 | 이전 | 이번 (B: 203/17) | 이번 (A: 2/8) | 차이 원인 |
|---|---:|---:|---:|---|
| product_main | 53 | 61 | – | **데이터.** 메인에 노출되는 소분류가 10개에서 14개로 늘었고, 소분류마다 2개씩 쿼리가 나가요 (+8). MainView 코드는 변경 없음 |
| product_ranking | 26 | 32 | – | **데이터.** 제품당 3개씩 쿼리가 나가는데, 일간 랭킹 대상이 8개에서 10개로 늘었어요 (+6) |
| product_category | 9 | 12 | – | **데이터.** 중분류가 늘어서 중분류마다 나가는 소분류 조회가 늘었어요 (+3) |
| product_detail | 15 | 19 | 19 | **코드 +1, 측정 방식 +3.** #284의 `get_smallCategories`가 쿼리를 1개 추가했어요. 나머지 +3은 요청별 롤백 때문에 매번 daily_view INSERT 경로를 타서 생겨요. 이전 스크립트는 전체를 트랜잭션 하나로 묶어서, 워밍업 이후에는 이미 행이 있는 경로로 측정됐어요 |
| product_list, product_search | 32 | 32 | – | 동일 |
| review_rating_stats | 8 | 8 | 8 | 동일 |
| random_products | 7 | 7 | – | 동일 |
| review_list | 5 | 5 | 5 | 동일 |
| review_product_images | 3 | 3 | 3 | 동일 |
| banner_list, ingredient_guide_list, ingredient_guide_detail, review_detail | 2 | 2 | 2 (review_detail) | 동일 |
| product_ranking_category | 1 | 1 | – | 동일 |

**결론:** 측정 방식 때문에 생긴 차이는 product_detail의 +3뿐이고, 원인도 설명돼요.
나머지 차이는 데이터나 코드가 바뀌어서 생긴 것이에요. 새 스크립트는 이전 스크립트와 같은 기준으로 측정하고 있어요.

## 5. after 측정 시 주의할 점

- **fixture를 같게:** `--product-id 203 --review-id 17 --guide-id 1`
- **before와 같은 날 연달아 측정해요.** 응답시간은 날마다 최대 26%까지 흔들려요. 날짜가 다르면 before도 다시 재서 비교해요.
- **product_ranking(일간)은 그날 조회 데이터에 따라 대상 제품 수가 달라져요.** 쿼리 수를 비교할 때 `response_items`로 항목 수가 같은지 함께 확인해야 해요. 가능하면 before와 같은 날 측정하는 게 좋아요.
- **random_products는 응답이 매번 랜덤이에요.** 스냅샷으로 응답이 같은지 비교할 수 없고, 응답 구조만 비교할 수 있어요.
- `perf/snapshots/before/`와 `after/`의 diff는 **참고용**이에요. 운영 데이터가 계속 바뀌기 때문이에요. 응답이 같은지에 대한 합격/불합격은 테스트로 판정해요 ([PLAN.md](PLAN.md) 3장).
