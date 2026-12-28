# 성능 측정: 방법과 결과 (#294)

> 작업 배경과 계획은 [PLAN.md](PLAN.md)에 있다.
> 용어(p50, p95, 샘플링 등)와 표 읽는 법은 [8장](#8-용어와-표-읽는-법)에 있다.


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
| review_rating_stats | 8 | 별점(1\~5)마다 COUNT ×5 |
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
| 측정 커밋 | `273ce4e` (앱 코드는 `3887029`와 같음. 측정 스크립트만 추가된 커밋) | `2329632` (단위 1\~6 + 쿼리 수 고정 테스트) |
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

### 차트 (리팩토링한 8개 엔드포인트)

회색 막대가 before, 파란 막대가 after다. 두 막대는 같은 자리에 겹쳐 그려지므로, 회색이 보이는 길이만큼 줄어든 것이다.

```mermaid
---
config:
  themeVariables:
    xyChart:
      plotColorPalette: "#B0B0B0, #2563EB"
---
xychart-beta horizontal
    title "쿼리 수 (회색 before, 파랑 after)"
    x-axis [product_main, product_list, product_search, product_ranking, product_detail, product_category, random_products, review_rating_stats]
    y-axis "쿼리 수" 0 --> 70
    bar [61, 32, 32, 32, 19, 12, 7, 8]
    bar [3, 2, 2, 2, 14, 3, 3, 2]
```

```mermaid
---
config:
  themeVariables:
    xyChart:
      plotColorPalette: "#B0B0B0, #2563EB"
---
xychart-beta horizontal
    title "avg 응답시간 ms (회색 before, 파랑 after)"
    x-axis [product_main, product_list, product_search, product_ranking, product_detail, product_category, random_products, review_rating_stats]
    y-axis "ms" 0 --> 700
    bar [672.4, 410.9, 392.4, 378.6, 216.9, 163.9, 122.3, 93.1]
    bar [76.0, 72.3, 71.1, 43.8, 168.6, 46.8, 45.2, 34.6]
```

- 두 차트의 모양이 거의 같다. 3장에서 본 것처럼 응답시간 대부분이 쿼리 왕복이라서, 쿼리 수가 줄어든 만큼 응답시간도 줄었다.
- 예외는 product_detail이다. N+1이 아니라 서로 다른 집계 쿼리를 합친 것이라 줄어든 폭(19→14)이 작고, 응답시간도 22%만 줄었다.
- product_detail을 빼면 after 막대가 모두 비슷한 길이(쿼리 2\~3개, 35\~76ms)로 모인다. 데이터 양과 상관없이 쿼리 수가 고정됐다는 뜻이다 (`test_query_counts.py`).

### 테스트의 쿼리 수와 다른 이유

PLAN.md 9장의 쿼리 수는 **테스트 DB(고정 가상 데이터)** 기준이고, 이 장의 쿼리 수는 **운영 DB benchmark** 기준이다. 같은 엔드포인트라도 숫자가 다르며, 원인은 두 가지다.

**1. 측정 경로가 달라서 (after도 다름)**

| 엔드포인트 | 테스트 before → after | benchmark before → after | 차이 원인 |
|---|---:|---:|---|
| product_detail | 19 → 11 | 19 → 14 | benchmark는 요청마다 롤백해서 매번 "그날 첫 조회" 경로(SAVEPOINT · daily_view INSERT · RELEASE, +3)를 탄다 (1장 "DB 변경 격리"). 비로그인 호출이라 인증과는 관계없다. 테스트에서도 "오늘 첫 조회" 요청은 14개로 고정돼 있다 (PLAN.md 9장 "쿼리 수 고정") |
| random_products | 6 → 2 | 7 → 3 | benchmark는 JWT 토큰으로 인증해서 사용자 조회 쿼리가 1개 더 나간다. 테스트는 `force_authenticate`를 써서 이 쿼리가 없다 |

- product_detail의 before는 둘 다 19지만 구성이 다르다. 테스트는 소분류가 여러 개이고 오늘 조회 기록이 이미 있는 제품이고, benchmark(제품 203)는 소분류 1개에 첫 조회 경로(+3)다. 그래서 감소 폭(8개, 5개)을 서로 비교하지 않는다.
- benchmark의 14는 PLAN.md 9장 "쿼리 수 고정"에 나오는 실험(기타원료 prefetch를 빼면 11→14)과 숫자만 같다. 그 실험은 테스트가 회귀를 잡는지 확인하려고 일부러 해 본 것이고 코드에 남지 않았다. 제품 203은 기타원료가 0개라 그 회귀가 있더라도 원료마다 나가는 쿼리가 생기지 않는다.

**2. 데이터 양이 달라서 (before만 다르고 after는 같음)**

| 엔드포인트 | 테스트 before → after | benchmark before → after |
|---|---:|---:|
| product_list · search · ranking | 8 / 20 → 2 | 32 → 2 |
| product_main | 11 / 27 → 3 | 61 → 3 |
| product_category | 5 / 8 → 3 | 12 → 3 |
| review_rating_stats | 8 → 2 | 8 → 2 |

before는 제품·소분류·카테고리 수만큼 쿼리가 늘어서 데이터가 많은 운영 DB에서 더 크다 (테스트의 두 숫자는 데이터를 늘리기 전과 후). after는 데이터 양과 상관없이 같다. 숫자가 다른 것 자체가 N+1이 해결됐다는 근거다.

### 응답 스냅샷 비교

`perf/snapshots/before_1211/`과 `after_1211/`을 비교했다. 15개 중 13개는 같았다. 다른 2개는 응답에 랜덤 요소가 있어서 달라진 것이다.

- product_main: `randomGuides`만 다르다 (`order_by("?")`). `topProductsToday`와 `topSmallCategories`는 같다.
- random_products: 응답 자체가 랜덤이다 (5장).

응답이 같은지에 대한 합격/불합격은 여전히 테스트로 판정한다 ([PLAN.md](PLAN.md) 3장).

### 쿼리 1개당 비용

before의 product_list 기준으로 쿼리 1개당 약 11.4ms가 걸렸다 (364.9ms ÷ 32). 12-07 사무실 Wi-Fi에서는 약 14.5ms였다.
쿼리 1개당 왕복 비용은 네트워크마다 다르지만, 왕복 횟수를 줄인 효과는 어느 네트워크에서나 그대로 적용된다.

## 7. 운영 환경 비교 (배포 전후 14일)

1\~6장은 로컬 Mac에서 운영 DB로 측정한 값이다. 실제 사용자가 겪는 응답시간은 운영 서버(Cloud Run 서울)에서 Sentry가 기록한 값으로 확인한다.
배포 전 14일의 기준값과 배포 후 14일의 값을 같은 조건으로 조회해 비교했다. 결과는 [배포 후 결과](#배포-후-결과)에 있다. 용어는 [8장](#8-용어와-표-읽는-법)에 정리했다.

### 조회 조건

| 항목 | 값 |
|---|---|
| 화면 | Sentry → Explore → Traces → Aggregates 탭 |
| 필터 | `is_transaction:true (transaction:/products/* OR transaction:/review/*)` |
| Visualize | `p50(span.duration)`, `p95(span.duration)`, `count(spans)` |
| Group by | `transaction` |
| 기간 (배포 전) | 2026-11-27 ~ 2026-12-11 (14일, 조회 시각 2026-12-11 18:11 KST) |
| 기간 (배포 후) | 2026-12-11 19:10 ~ 2026-12-25 19:10 KST (14일, 2026-12-27 조회) |
| 샘플링 | 요청의 10%만 기록 (`traces_sample_rate=0.1`) |

필터는 우리 API만 남기기 위한 것이다. 이 필터가 없으면 자동 스캐너가 보내는 존재하지 않는 경로 요청(`/API/config/database.js` 등)이 표에 섞인다.
배포 후에는 기간만 바꿔 같은 조건으로 조회했다. 새 버전이 처음 받은 요청이 2026-12-11 19:05 KST라서, 배포 후 기간에는 이전 버전의 요청이 섞이지 않는다.

### 배포 전 기준값

**리팩토링한 엔드포인트**

| 엔드포인트 | p50 | p95 | count (추정) | 기록된 요청 수 (약) | before 쿼리 수 | 쿼리 1개당 (p50 ÷ 쿼리 수) |
|---|---:|---:|---:|---:|---:|---:|
| /products/main/ | 442.1ms | 543.7ms | 100 | 10 | 61 | 약 7.2ms |
| /products/ranking/ | 322.1ms | 1.87s | 150 | 15 | 32 | 약 10.1ms |
| /products/list/ | 253.8ms | 836.2ms | 870 | 87 | 32 | 약 7.9ms |
| /products/search/ | 242.5ms | 297.8ms | 90 | 9 | 32 | 약 7.6ms |
| /products/{id}/ | 207.7ms | 1.86s | 850 | 85 | 16\~19 | 약 11\~13ms |
| /products/category/ | 132.3ms | 145.2ms | 70 | 7 | 12 | 약 11.0ms |
| /review/product/{product_id}/rating/ | 65.6ms | 1.67s | 390 | 39 | 8 | 약 8.2ms |
| /review/random-products/ | – | – | 0 | 0 | 7 | – |

**대조군 (이번에 바꾸지 않은 엔드포인트)**

| 엔드포인트 | p50 | p95 | count (추정) | 기록된 요청 수 (약) |
|---|---:|---:|---:|---:|
| /review/product/{product_id}/reviews/{review_id}/ | 85.6ms | 1.64s | 370 | 37 |
| /review/product/{product_id}/images/{image_id}/ | 42.5ms | 42.5ms | 10 | 1 |
| /products/{id}/coupang/ | 472.8ms | 989.8ms | 280 | 28 |

- product_detail의 before 쿼리 수가 범위인 이유: 실제 사용자 요청은 대부분 그날 첫 조회가 아니라서 16개(daily_view INSERT 없음)에 가깝다. 19개는 그날 첫 조회일 때다.
- random-products는 리뷰를 쓴 직후에만 호출돼서 14일 동안 기록된 요청이 없다. 운영 비교에서는 빼고 로컬 benchmark(6장)로만 판단한다.
- coupang은 외부 쿠팡 API 응답시간에 좌우되므로 대조군으로는 참고만 한다.

### 기준값 해석

- **운영에서도 쿼리 1개당 7\~13ms가 든다.** 로컬(11\~14ms)보다 조금 짧을 뿐 크게 다르지 않다. 운영 서버와 DB가 같은 서울 리전이어도 쿼리마다 왕복 비용이 든다는 뜻이다. 그래서 쿼리 수를 줄인 효과가 운영에서도 크게 나타날 것으로 예상한다.
- **p95는 비교에 쓰지 않는다.** ranking, detail, rating, reviews의 p95가 1.6\~1.9초로 p50의 수 배에서 수십 배다. 쿼리 수와 관계없는 대조군(reviews)에서도 같은 현상이 보여서, 콜드 스타트 같은 서버 쪽 요인으로 본다. 기록된 요청 수가 적으면 이런 요청 한두 건이 p95를 크게 바꾼다.
- **기록된 요청 수가 적은 엔드포인트는 방향만 본다.** main, search, category는 14일 동안 7\~10건이다. p50이 줄었는지만 확인하고, 개선 폭의 근거는 로컬 benchmark로 든다.

### 배포 전 트레이스 (/products/main/)

p50(442.1ms)에 가까운 요청 하나의 waterfall이다. 트레이스 ID `5e4c4da534e84133ab83a81c6e7f911f` (총 443.84ms, span 66개).

![/products/main/ 배포 전 트레이스 waterfall](images/main_trace_before.png)

위에서 아래로 시간순이고, 보라색 막대 하나가 쿼리 1개다. 막대가 계단처럼 이어지는 건 쿼리가 하나씩 차례로 실행되기 때문이다.

| 순서 | 쿼리 | 개수 | 내용 |
|---:|---|---:|---|
| 1 | `connect` | 1 | DB 연결 (약 31.7ms). 쿼리 수에는 들어가지 않는다 |
| 2 | `small_categories` | 1 | 인기 소분류 목록 |
| 3 | `middle_categories`, `big_categories` 번갈아 | 28 | 소분류 14개마다 중분류·대분류 조회 (N+1) |
| 4 | `products` | 1 | 오늘 조회수 상위 10개 제품 |
| 5 | `product_images`, 리뷰 `COUNT`, 리뷰 `AVG` 반복 | 30 | 제품 10개마다 대표 이미지·리뷰 수·평균 조회 (N+1) |
| 6 | `ingredient_guides` | 1 | 랜덤 추천 가이드 |

- 쿼리 61개로, 3장의 before 쿼리 구성과 같다. after에서는 2·4·6의 3개만 남는다.
- 반복되는 쿼리 하나는 약 5\~7ms로 가볍다. 쿼리가 앞 쿼리가 끝난 뒤에야 시작되므로 waterfall이 계단 모양이 되고, 전체 시간은 그 합만큼 늘어난다.
- Sentry가 이 엔드포인트에서 N+1 Query 이슈 2개를 이미 감지하고 있었다. 배포 후 두 이슈의 발생이 멈추는지 확인한다.

| Sentry 이슈 | 반복되는 쿼리 | 해결한 작업 단위 |
|---|---|---|
| `PYTHON-DJANGO-2C` | `middle_categories` 조회 | 단위 2 |
| `PYTHON-DJANGO-2B` | `product_images` 조회 | 단위 1·2 |

### 배포 후 예상

쿼리 1개당 비용이 그대로라고 가정하고 배포 전에 적어 둔 대략적인 예상이다. 실제 값은 아래 [배포 후 결과](#배포-후-결과)에 있다.

| 엔드포인트 | 배포 전 p50 | after 쿼리 수 | 예상 p50 |
|---|---:|---:|---|
| /products/main/ | 442.1ms | 3 | 50ms 안팎 |
| /products/list/, search, ranking | 242\~322ms | 2 | 30\~50ms |
| /products/category/ | 132.3ms | 3 | 40ms 안팎 |
| /review/product/{product_id}/rating/ | 65.6ms | 2 | 30ms 안팎 |
| /products/{id}/ | 207.7ms | 11\~14 | 150ms 안팎 |

### 배포 후 결과

**Sentry (배포 전과 같은 조건)**

| 엔드포인트 | p50 전 | p50 후 | 변화 | 기록된 요청 수 (약, 전 → 후) |
|---|---:|---:|---:|---:|
| /products/main/ | 442.1ms | – | – | 10 → 0 |
| /products/ranking/ | 322.1ms | 71.9ms | -78% | 15 → 18 |
| /products/list/ | 253.8ms | 89.7ms | -65% | 87 → 28 |
| /products/search/ | 242.5ms | 69.5ms | -71% | 9 → 3 |
| /products/{id}/ | 207.7ms | 132.5ms | -36% | 85 → 93 |
| /products/category/ | 132.3ms | 61.1ms | -54% | 7 → 6 |
| /review/product/{product_id}/rating/ | 65.6ms | 57.4ms | -13% | 39 → 31 |
| (대조군) /review/product/{product_id}/reviews/{review_id}/ | 85.6ms | 93.4ms | +9% | 37 → 30 |
| (대조군, 참고) /products/{id}/coupang/ | 472.8ms | 365.8ms | -23% | 28 → 37 |

Sentry 값만으로는 부족한 점이 두 가지 있었다. main은 배포 후 기록이 0건이고, 12-20 무렵부터 일부 span이 버려졌다(원인은 확인하지 못했다).
그래서 샘플링 없이 모든 요청이 남는 Cloud Run 요청 로그로 한 번 더 비교했다.

**Cloud Run 요청 로그 (GET, 상태 코드 200인 모든 요청)**

| 엔드포인트 | 요청 수 (전 → 후) | p50 전 | p50 후 | 변화 |
|---|---:|---:|---:|---:|
| /products/main/ | 55 → 13 | 494.5ms | 133.6ms | -73% |
| /products/ranking/ | 179 → 165 | 293.8ms | 71.7ms | -76% |
| /products/list/ | 804 → 402 | 253.7ms | 86.7ms | -66% |
| /products/search/ | 66 → 81 | 247.4ms | 82.7ms | -67% |
| /products/{id}/ | 953 → 1,008 | 211.5ms | 145.3ms | -31% |
| /products/category/ | 44 → 45 | 135.1ms | 66.5ms | -51% |
| /review/product/{product_id}/rating/ | 433 → 338 | 62.4ms | 60.0ms | -4% |
| (대조군) /review/product/{product_id}/reviews/{review_id}/ | 407 → 336 | 81.9ms | 79.4ms | -3% |

기간은 배포 전 2026-11-27 18:11부터 14일, 배포 후 2026-12-25 19:10까지 14일이다. 요청을 처리한 버전(리비전)으로 전후를 나눴다.
Sentry와 재는 구간이 달라서 두 표의 값을 서로 섞어 비교하지 않는다.

### 배포 후 해석

- **8개 중 6개 엔드포인트에서 p50이 31\~76% 줄었다** (Cloud Run 로그 기준). 대조군(reviews)은 -3%라서 운영 환경 전체가 빨라진 영향으로 보기 어렵다. Sentry에서도 main을 뺀 5개가 같은 방향이다.
- **main은 요청 수가 13건으로 적지만 전후 범위가 겹치지 않는다.** 배포 전 가장 빠른 요청이 340.1ms, 배포 후 가장 느린 요청이 275.7ms다.
- **rating은 운영에서 개선 효과가 보이지 않는다.** -4%로 대조군과 비슷하다. before 코드도 리뷰가 없는 제품은 쿼리 2개로 바로 응답했기 때문에(PLAN.md 9장 단위 4), 운영 요청 대부분이 리뷰 없는 제품이라면 줄어들 쿼리가 없다. 위 기준값 표에서 rating의 쿼리 수를 8개로 두고 계산한 "쿼리 1개당 8.2ms"도 이 경우에는 맞지 않는다.
- **random-products는 확인하지 못했다.** Sentry에 배포 전후 모두 기록이 없다. 로컬 benchmark(6장)로만 판단한다.
- **예상보다 덜 줄었다.** list·search·ranking은 30\~50ms를 예상했지만 72\~87ms, main은 50ms 안팎을 예상했지만 134ms다. 예상에 넣지 않은 DB 연결 비용(요청마다 약 30ms)이 한 원인으로 보인다. 나머지 차이는 확인하지 않았다.
- **느린 요청은 그대로 남아 있다.** 로그에서 rating과 reviews는 요청의 약 10%가 배포 전후 모두 4초 이상 걸렸다. 쿼리 수와 관계없는 대조군에서도 같아서 콜드 스타트로 추정한다. 이번 개선으로 해결되는 문제가 아니다.

### Sentry N+1 이슈

`N+1`로 검색하면 최근 30일(2026-12-27 조회)에는 이슈 6개, 이벤트 142건이 나오고, 배포 후 14일로 좁히면 0건이다.

| Sentry 이슈 | 엔드포인트 | 30일 이벤트 수 | 배포 후 14일 |
|---|---|---:|---:|
| `PYTHON-DJANGO-26` | /products/list/ | 93 | 0 |
| `PYTHON-DJANGO-2E` | /products/ranking/ | 18 | 0 |
| `PYTHON-DJANGO-2C` | /products/main/ | 11 | 0 |
| `PYTHON-DJANGO-2B` | /products/main/ | 11 | 0 |
| `PYTHON-DJANGO-27` | /products/search/ | 5 | 0 |
| `PYTHON-DJANGO-2F` | /products/category/ | 4 | 0 |

main은 배포 후 Sentry에 기록된 요청이 없으므로, 2C·2B가 0건인 것만으로는 해결됐다고 말할 수 없다. main의 근거는 위 Cloud Run 로그와 쿼리 수 테스트(3개로 고정)다.
같은 이유로 main의 배포 후 트레이스는 남기지 못했다.

## 8. 용어와 표 읽는 법

### 응답시간 지표

| 용어 | 뜻 | 예시 |
|---|---|---|
| avg (평균) | 모든 요청 시간을 더해 요청 수로 나눈 값. 아주 느린 요청 하나에도 크게 끌려간다 | 100, 100, 100, 1000ms → avg 325ms |
| p50 (중앙값) | 요청을 빠른 순으로 줄 세웠을 때 정확히 가운데 요청의 시간. "보통 사용자"가 겪는 시간이다 | 위 예시의 p50 → 100ms |
| p95 | 빠른 순으로 줄 세웠을 때 95% 지점의 시간. "100명 중 가장 느린 5명 직전"이 겪는 시간이라, 느린 경우가 얼마나 느린지를 보여준다 | p95 800ms → 요청 95%는 800ms 안에 끝남 |
| 쿼리 수 | 요청 1번에 DB로 보낸 SQL 개수. 이번 작업의 1차 지표 | product_main before 61 → after 3 |
| 쿼리 시간 | 요청 1번 동안 SQL 실행과 DB 왕복에 쓴 시간의 합 | 3장 before 표의 "쿼리 시간" 열 |
| 왕복 (round trip) | 서버가 DB에 SQL을 보내고 결과를 받기까지 오가는 시간. SQL이 가벼워도 쿼리마다 매번 든다 | 이번 측정에서는 쿼리 1개당 약 7\~14ms |

**p50과 p95를 함께 보는 이유:** p50은 보통의 경우, p95는 느린 경우를 보여준다. p50은 그대로인데 p95만 크면 "대부분은 빠르지만 가끔 아주 느린 요청이 있다"는 뜻이다.

### Sentry 용어

| 용어 | 뜻 |
|---|---|
| 트랜잭션 (transaction) | Sentry가 기록하는 요청 1건. Django에서는 URL 패턴 이름으로 묶인다 (예: `/products/{id}/`는 제품 id와 관계없이 하나로 묶임) |
| span | 트랜잭션 안의 작업 하나하나. SQL 쿼리 1개도 span 1개다. `span.duration`은 그 작업에 걸린 시간 |
| `is_transaction:true` | span 중에서 요청 전체를 나타내는 것만 고르는 필터. 이 필터가 없으면 SQL 같은 하위 작업도 섞인다 |
| 샘플링 (sampling) | 모든 요청이 아니라 일부만 기록하는 것. 이 프로젝트는 10%만 기록한다 |
| count (추정) | 기록된 요청 수에 10을 곱해 추정한 전체 요청 수. Sentry 표의 `count(spans)` 열이고, 그래서 10 단위로 끝난다 |
| 기록된 요청 수 | 실제로 Sentry에 남은 요청 수 (count ÷ 10). p50·p95는 이 요청들로만 계산되므로, 값을 믿을 수 있는지는 이 수로 판단한다 |
| 콜드 스타트 (cold start) | Cloud Run이 요청이 없어 꺼둔 서버를 다시 켜면서 첫 요청이 느려지는 현상. 코드와 관계없이 p95를 크게 만든다 |

### benchmark 용어

| 용어 | 뜻 |
|---|---|
| before / after | 리팩토링 전 코드 / 리팩토링 후 코드로 잰 결과 |
| fixture | 측정에 쓰는 고정 데이터 id. before와 after가 같은 데이터로 측정되도록 맞춘다 (제품 203, 리뷰 17, 가이드 1) |
| 워밍업 | 측정 전에 버리는 요청 3번. 첫 요청은 연결 준비 등으로 느려서 결과에서 뺀다 |
| 스냅샷 | 엔드포인트별 마지막 응답 본문을 저장한 파일 (`perf/snapshots/`). 응답이 바뀌었는지 참고용으로 비교한다 |
| N+1 | 목록 1번 조회(1) 뒤에 항목마다 쿼리가 1번씩 더 나가는(N) 패턴. 항목이 늘수록 쿼리도 늘어난다 |
| 대조군 | 이번에 바꾸지 않은 엔드포인트. 이 값이 before와 after에서 비슷하면 측정 환경이 같았다는 근거가 된다 |

### 표 읽는 법

**6장 결과 표의 product_main 행**

| 엔드포인트 | 쿼리 before | 쿼리 after | avg before | avg after | avg 변화 | p95 before | p95 after |
|---|---:|---:|---:|---:|---:|---:|---:|
| product_main | 61 | 3 | 672.4 | 76.0 | -89% | 741.8 | 79.4 |

- 요청 1번에 쿼리가 61개 나가던 것이 3개로 줄었다.
- 30번 잰 평균 응답시간이 672.4ms에서 76.0ms로 89% 줄었다.
- 느린 쪽(p95)도 741.8ms에서 79.4ms로 줄었다. 평균만이 아니라 느린 요청도 함께 빨라졌다는 뜻이다.

**7장 기준값 표의 /products/list/ 행**

| 엔드포인트 | p50 | p95 | count (추정) | 기록된 요청 수 (약) | before 쿼리 수 | 쿼리 1개당 |
|---|---:|---:|---:|---:|---:|---:|
| /products/list/ | 253.8ms | 836.2ms | 870 | 87 | 32 | 약 7.9ms |

- 14일 동안 약 870번 호출됐고, 그중 87번이 Sentry에 기록됐다.
- 기록된 87번 중 가운데 요청이 253.8ms 걸렸다. 보통 사용자는 목록을 열 때 약 0.25초를 기다렸다.
- 95%의 요청은 836.2ms 안에 끝났다. 나머지 5%는 그보다 느렸다.
- 253.8ms를 쿼리 32개로 나누면 쿼리 1개당 약 7.9ms다. Django 처리 시간도 포함된 값이라 실제 쿼리 1개 비용은 이보다 조금 작다.
