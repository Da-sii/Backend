# 조회 API 쿼리 개선 작업 계획 (#294)

> 측정 방법과 before/after 수치는 [BENCHMARK.md](BENCHMARK.md)에 있다.

## 1. 배경

- 주요 조회 API에서 목록 항목마다 쿼리가 따로 나가는 **N+1 패턴**이 확인됐다.
  `product_main`은 요청 한 번에 쿼리 61개, `product_list`·`search`·`ranking`은 32개다.
- 응답시간의 약 89%가 쿼리 시간이고, 쿼리 1개당 약 14ms가 든다. 이 시간은 대부분 DB 왕복으로 추정된다.
  **SQL이 무거워서가 아니라 왕복을 너무 많이 해서 느린 구조**라서, 쿼리 수를 줄이면 응답시간도 거의 비례해서 줄어든다.
- N+1이 아니어도 쿼리가 많거나 불필요한 데이터를 불러오는 곳(product_detail의 prefetch·집계 쿼리, random_products의 후보 전체 조회)도 함께 개선한다.
- 이전에 #268에서 리팩토링을 시도했지만 main에 머지되지 않았다. 이번에는 현재 main(`3887029`)에서 처음부터 다시 진행한다.

## 2. 범위

**리팩토링 대상 (N+1 의심 7개 + product_detail)**

| 엔드포인트 | before 쿼리 수 | 반복되는 쿼리 |
|---|---:|---|
| product_main | 61 | 소분류마다 중분류·대분류 조회, 제품마다 대표 이미지 조회 |
| product_list | 32 | 제품마다 대표 이미지, 리뷰 COUNT, 리뷰 AVG |
| product_search | 32 | 위와 같음 |
| product_ranking | 32 | 위와 같음 |
| product_category | 12 | 대분류마다 중분류, 중분류마다 소분류 조회 |
| review_rating_stats | 8 | 별점(1\~5)마다 COUNT |
| random_products | 7 | 제품마다 대표 이미지 조회 |
| product_detail | 19 | 반복은 아니지만 필드마다 쿼리가 따로 나감 (아래 참고) |

**product_detail을 포함한 이유:** API 하나에서 쿼리가 19개 나가는 건 N+1이 아니더라도 줄일 가치가 있다.
기능을 추가하면서 N+1을 피하려고 `prefetch_related`를 늘린 것이 오히려 쿼리 수를 늘린 것으로 보인다.
prefetch는 관계 하나마다 쿼리 1개를 쓰는데, 객체 하나만 조회하는 상세 API에서는 이 비용이 그대로 드러난다.
현재 쿼리가 나가는 곳(코드 기준, 정확한 구성은 작업을 시작할 때 쿼리 로그로 확인):

- 조회와 prefetch: 제품, 성분→성분→가이드, 이미지, 리뷰
- 조회수 기록(`record_view`): viewCount UPDATE, daily_view 조회·생성·갱신. **부작용이라 동작은 그대로 유지**해야 한다
- serializer: 리뷰 이미지, 리뷰 평균(`aggregate`는 prefetch를 쓰지 않음), 소분류, 기타원료 수, 랭킹 계산(**소분류마다 1번**), 로그인 시 내 리뷰 여부
- **기타원료 N+1:** 기타원료 목록을 가져온 뒤 원료 이름을 항목마다 따로 조회한다 (테스트 쿼리 로그에서 확인)

**범위 밖:** 데이터를 변경하는 API(POST/PUT/DELETE), 외부 API를 호출하는 쿠팡 리다이렉트.
**조건부:** benchmark에서 제외한 3개(mypage_user_info, user_reviews, review_user_check)는 리팩토링이 그 코드를 건드릴 때만 테스트에 넣는다 (8장).

## 3. 검증 기준

### 3-1. 정합성: 필수 통과

**리팩토링 전후 API 응답 JSON이 완전히 같아야 한다.**

- 운영 DB가 아니라, 테스트할 때마다 Django가 새로 만드는 **빈 테스트 DB에 가상 데이터셋**을 넣는다 (4장).
  데이터가 절대 바뀌지 않아야, 응답이 달라졌을 때 코드 때문이라고 확신할 수 있다.
- **리팩토링 전 코드로 응답을 정답(golden) 파일로 한 번 기록**한다. 기록한 정답은 커밋한다.
- 리팩토링한 뒤에는 같은 데이터로 호출한 응답이 정답과 같은지 비교한다.
- **"같다"의 정의:** 키, 값, 타입(`null`과 `0`, 정수와 실수), 목록 순서까지 모두 같아야 한다.
  응답을 JSON 텍스트로 바꿔 비교해서 `3`과 `3.0` 같은 차이도 잡는다.
  랜덤 결과를 쓰는 부분(random_products, main의 randomGuides)은 후보가 전부 반환되도록 데이터를 맞추고, id 순으로 정렬한 뒤 똑같이 비교한다.
- **부작용 유지:** product_detail은 계속 viewCount를 1 올리고 daily_view를 기록해야 한다.
- 정답은 응답을 일부러 바꿀 때만 다시 기록한다. 리팩토링에서는 그런 일이 없어야 한다.

고정 데이터에는 리팩토링에서 흔히 생기는 버그를 잡을 경우를 일부러 넣는다.

| 경우 | 잡으려는 버그 |
|---|---|
| 리뷰 0개, 이미지 0개인 제품 | 평균 `null`이 `0`이 되거나, 이미지 `null` 처리가 바뀌는 문제 |
| 리뷰 여러 개와 이미지 여러 개를 함께 가진 제품 | `annotate`를 여러 개 붙일 때 JOIN 때문에 COUNT·SUM이 곱해지는 문제 (예: 리뷰 3 × 이미지 2 → 리뷰 수 6). 랭킹은 이미 `Sum("daily_views__views")`를 쓰고 있어서 특히 주의해야 한다 |
| 조회수나 리뷰 수가 같은 제품 | 정렬 순서가 바뀌는 문제 (현재는 `id`로 동점을 정렬) |
| 대분류·중분류·소분류가 여러 개인 구조 | 카테고리 묶음과 순서가 바뀌는 문제 |

### 3-2. 쿼리 수: 필수 통과

엔드포인트의 구조에 따라 판정 방법이 두 가지다.

| 판정 방법 | 대상 | 이유 |
|---|---|---|
| **데이터가 늘어도 쿼리 수가 그대로** | product_list, product_search, product_ranking, product_main, product_category, product_detail | 제품·소분류·카테고리 수만큼 쿼리가 늘어나는 구조다. 데이터를 늘려도 쿼리 수가 같으면 N+1이 해결된 것이다. product_detail은 제품이 속한 소분류 수만큼 랭킹 쿼리가 늘어난다 |
| **before보다 줄었는지** | review_rating_stats, random_products, product_detail | 데이터가 늘어도 쿼리 수가 원래 변하지 않는 구조다. rating_stats는 별점 1\~5마다 1번씩 고정이고, random_products는 최대 3개만 조회한다. 그래서 위 방법으로는 판정이 안 된다 |

- 테스트는 리팩토링 전 코드에서 **실패하도록** 먼저 작성하고 `expectedFailure`로 표시한다. 작업 단위를 끝낼 때마다 표시를 떼서 "이 단위가 끝났다"를 테스트로 확인한다.
  (표시가 남아 있는데 테스트가 통과하면 unittest가 "예상하지 못한 성공"으로 실패 처리한다. 그래서 표시를 떼는 걸 잊을 수 없다.)
- 리팩토링이 끝난 엔드포인트는 정확한 쿼리 수를 `assertNumQueries`로 고정해서, 나중에 다시 늘어나는 걸 막는다 (9장 "쿼리 수 고정").
- 리팩토링 전 코드에서 잰 값 (테스트 DB 기준, `products/tests/test_query_counts.py`):

  | 테스트 | 리팩토링 전 |
  |---|---|
  | list · search · ranking: 제품 2개 → 6개 | 8 → 20 (제품 1개당 3개씩 증가) |
  | main: 제품 2→6개, 소분류 1→3개 | 11 → 27 |
  | category: 대분류·중분류·소분류 추가 | 5 → 8 |
  | detail: 제품의 소분류 1개 → 3개 | 14 → 16 |
  | rating_stats / random_products / detail (가상 데이터셋) | 8 / 6 / 19 (이보다 적어야 통과) |
- 목표치(운영 DB 기준, 대략): main은 한 자릿수, list·search·ranking은 5개 안팎, category는 3개 안팎, rating_stats와 random_products는 3\~4개.
  목표치는 방향을 잡기 위한 참고이고, 합격 기준은 위 표다.

### 3-3. 응답시간: 보고만 함

- 운영 서울 DB에서 benchmark로 **before와 after를 같은 날 연달아** 측정해서 BENCHMARK.md에 기록한다.
- 날마다 최대 26%까지 흔들려서 합격/불합격 기준으로 쓰지 않는다.

### 3-4. 테스트를 쓰는 이유

운영 DB 스냅샷 비교(`perf/snapshots/`)로도 확인할 수는 있지만, 이번 작업의 합격 기준으로 쓰기에는 한계가 있다.

- 조회수와 리뷰가 계속 바뀌어서, 리팩토링과 상관없는 차이가 섞인다.
- 리뷰 0개나 동점 같은 예외 경우가 운영 데이터에 있다는 보장이 없다.
- 매번 운영 DB에 접속해야 한다. 테스트는 로컬에서 몇 초면 끝난다.

그래서 테스트는 **최소한으로** 만든다. 정답 비교와 쿼리 수 증가 여부 확인, 이 두 가지만 넣는다.
운영 스냅샷은 참고용으로만 쓴다.

## 4. 테스트 데이터와 실행 방법

### 4-1. 응답이 흔들리지 않게 막아둔 것

정답 비교는 **코드가 그대로면 응답도 항상 같아야** 의미가 있다. 그런데 코드가 같아도 응답이 달라지는 경우가 세 가지 있어서, 데이터를 만들 때 미리 막아둔다.

| 흔들리는 이유 | 쉽게 말하면 | 막는 방법 |
|---|---|---|
| 자동 번호(id) | DB가 번호를 1, 2, 3… 자동으로 붙이는데, 앞 테스트가 번호를 써버리면 같은 제품이 다른 번호가 된다 | 모든 데이터의 번호를 직접 지정 (제품 1001\~1012 등) |
| "오늘" 기준 계산 | 랭킹·메인은 "오늘", "어제" 조회수로 계산하는데, 정답을 기록한 날과 테스트하는 날이 다르면 결과가 달라진다 | 조회수를 "오늘", "어제", "10일 전"처럼 **실행하는 날 기준**으로 저장 |
| 랜덤 선택 | 메인의 추천 가이드와 random_products는 매번 무작위로 고른다 | 후보 수를 반환 개수 이하로 만들어 항상 전부 나오게 하고, id 순으로 정렬해서 비교한다 |

### 4-2. 가상 데이터셋 (`products/tests/fixtures.py`)

| 데이터 | 구성 | 확인하려는 것 |
|---|---|---|
| 카테고리 | 대분류 3 (중분류 없는 대분류 1 포함) / 중분류 3 / 소분류 6 (`전체`, 연결된 제품 없는 소분류 포함) | 카테고리 트리 묶음·순서, `전체` 제외, 조회수 합계 0 처리 |
| 제품 12개 | 1001: 리뷰 3·이미지 2·리뷰 이미지 7·소분류 2 / 1002: 리뷰·이미지·조회수 모두 0 / 1003: 별점 4·3·3 / 1004·1005: 조회수·리뷰 동점 / 그 외 다양 | JOIN 곱셈 버그, `null` 처리, 반올림, 동점 정렬, 페이지 넘김(10개 초과) |
| 조회수 | 오늘 / 어제 / 2\~29일 전 / 31\~60일 전 / 조회수 없음 | daily·monthly 랭킹, rankDiff(상승·하락·새로 진입), 30일 범위 경계 |
| 성분 | 해시태그가 겹치는 성분, 권장량 없는 성분, 가이드 없는 성분, 기타원료 2 | 해시태그 중복 제거·순서, 적정/미만/초과/unknown, guideId null |
| 사용자 3명 | 리뷰어 2명 + 리뷰 안 쓴 제품이 정확히 3개인 사용자 | 내 리뷰 여부, random_products |

### 4-3. 정답 비교 케이스 (21개 + 부작용 2개)

| 엔드포인트 | 케이스 |
|---|---|
| product_list | 기본, `sort=review_desc`, `smallCategory`, `bigCategory`, `page=2` |
| product_search | 검색어 없음, 띄어쓰기 무시 검색, `tag`, `sort=review_desc` |
| product_ranking | `daily`, `monthly`, `category` |
| product_main | 비로그인 |
| product_category | 트리 전체 |
| product_detail | 데이터 많은 제품, 빈 제품, 로그인한 리뷰 작성자 (`isMyReview`) + **조회수 증가·daily_view 생성 확인** |
| review_rating_stats | 리뷰 많은 제품, 리뷰 없는 제품, 반올림 |
| random_products | 로그인 사용자 |

### 4-4. 실행 방법

```bash
# 정답 기록 (리팩토링 전 코드에서 한 번만)
UPDATE_GOLDEN=1 python manage.py test products review

# 정답 비교 (작업 단위마다)
python manage.py test products review
```

- 테스트 DB는 `.env`의 **로컬 PostgreSQL**에 `test_dasii_db`로 만들어졌다가 지워진다. 운영 DB에는 들어가지 않는다.
- DB 주소가 로컬이 아니면 테스트가 시작 전에 멈춘다 (`products/tests/support.py`). 운영 DB 환경변수를 덮어쓴 상태로 실행하는 실수를 막기 위해서다.
- 로컬 DB 계정(`dasii_user`)에 **DB 생성 권한(CREATEDB)**이 있어야 한다.

## 5. 작업 단위

작업은 API 하나씩이 아니라 **원인이 같은 것끼리** 묶어서 진행한다. 같은 코드를 고치면 함께 해결되기 때문이다.

| 단위 | 대상 | 공통 원인 |
|---|---|---|
| 1 | product_list, product_search, product_ranking | 제품마다 이미지, 리뷰 수, 평균 조회 |
| 2 | product_main | 소분류마다 중분류·대분류 조회, 제품 이미지 |
| 3 | product_category | 카테고리 계층 조회 |
| 4 | review_rating_stats | 별점별 COUNT 5번 |
| 5 | random_products | 제품마다 이미지 조회 |
| 6 | product_detail | 필드마다 따로 나가는 집계·prefetch 쿼리 |

단위 하나를 끝낼 때마다:

1. 테스트를 **전체** 실행한다. 공유 serializer를 고쳐서 다른 API가 깨지지 않았는지도 함께 확인된다.
2. 통과하면 그 단위만 커밋한다 (`refactor: ...(#294)`). 문제가 생기면 그 커밋만 되돌리면 된다.

## 6. 진행 순서와 상태

- [x] 측정 스크립트 작성 (`products/management/commands/benchmark_endpoints.py`)
- [x] rollback 안전 검증 (product_detail 33회 호출, DB 변화 없음)
- [x] before 측정 (2026-12-07, `3887029`) 및 이전 측정값과 대조
- [x] 미결정 사항 결정 (2026-12-07, 8장)
- [x] 테스트 데이터 구성안 확정 (4장)
- [x] 정답 비교 테스트 작성 (`products/tests/test_golden.py`, `review/tests/test_golden.py`)
- [x] 측정 스크립트·before 결과·문서 커밋 (`4653672`)
- [x] 로컬 DB 계정(`dasii_user`)에 CREATEDB 권한 부여
- [x] **리팩토링 전 코드로** 정답 21개 기록 → 정순·역순·무작위 순서로 4번 실행해서 모두 통과 (번호·날짜·랜덤 때문에 흔들리지 않음)
- [x] 정답과 다르면 실패하는지 확인 (값 3→6, 타입 3→3.0 모두 실패)
- [x] 쿼리 수 테스트 9개 작성 → 리팩토링 전 코드에서 9개 모두 **쿼리 수 때문에** 실패 (에러로 실패한 것 없음)
- [x] 테스트·정답 커밋 (`4b4ded8`)
- [x] 단위 1: list / search / ranking (9장 참고)
- [x] 단위 2: main (9장 참고)
- [x] 단위 3: category (9장 참고)
- [x] 단위 4: rating_stats (9장 참고)
- [x] 단위 5: random_products (9장 참고)
- [x] 단위 6: product_detail (9장 참고)
- [x] 엔드포인트별 쿼리 수를 `assertNumQueries`로 고정 (9장 참고)
- [x] 같은 날 before/after benchmark 측정 → BENCHMARK.md에 결과 기록 (2026-12-11, BENCHMARK.md 6장)
- [x] 운영 환경(Sentry) 배포 전 기준값 기록 (2026-12-11, BENCHMARK.md 7장)
- [x] 배포 후 14일 운영 데이터로 비교 → BENCHMARK.md 7장에 after 값 기록 (2026-12-27)

## 7. 작업 규칙

- 브랜치: `refactor/#294_query`
- 커밋 메시지: `type: 설명(#294)`. 작업 단위마다 커밋 1개.
- 리팩토링은 응답을 바꾸지 않는다. 응답을 바꿔야 하는 상황이 생기면 작업을 멈추고 먼저 논의한다.
- 어드민 코드(`products/admin_views.py` 등)는 이번 범위에 포함하지 않는다.
- 코드에는 변경 이유나 이력을 설명하는 주석을 달지 않는다. 원인, 해결 방법, 선택 이유는 9장 작업 기록에 남긴다.

## 8. 결정 사항 (2026-12-07)

| 항목 | 결정 | 이유 |
|---|---|---|
| product_detail 포함 여부 | **포함** (작업 단위 6) | 쿼리 19개는 N+1이 아니어도 많다. 기능을 추가하면서 늘어난 prefetch·집계 쿼리를 함께 정리한다 |
| benchmark에서 제외한 3개 (mypage_user_info, user_reviews, review_user_check) | **리팩토링이 그 코드를 건드릴 때만** 테스트에 추가 | 이번 대상이 아니면 테스트를 늘릴 필요가 없다. 건드리게 되면 테스트 DB에 리뷰가 있는 로그인 사용자를 만들어 검증한다 |
| 테스트와 정답 파일 위치 | 앱별 `tests/` 패키지 + `tests/golden/` | 아래 참고 |

**테스트 파일 위치**

```
products/tests/            ← 기존 products/tests.py(빈 파일)를 패키지로 전환
  __init__.py              ← 로컬 DB 확인 (support 불러오기)
  support.py               ← 로컬 DB 확인, 정답 비교·기록 도구
  fixtures.py              ← 가상 데이터셋
  test_golden.py           ← 정답 비교 + 상세 조회 부작용
  test_query_counts.py     ← 쿼리 수 (expectedFailure로 시작)
  golden/*.json            ← 리팩토링 전 코드로 기록한 정답 응답
review/tests/              ← review_rating_stats, random_products용
  __init__.py
  test_golden.py
  golden/*.json
```

`products/tests.py`와 `products/tests/`는 함께 있을 수 없어서, 빈 파일인 `products/tests.py`는 지운다.

## 9. 작업 기록

### 단위 1: list / search / ranking (2026-12-08)

**원인**

목록 serializer 3개(`ProductsListSerializer`, `ProductSearchSerializer`, `ProductRankingSerializer`)가 제품마다 쿼리를 3개씩 보냈다.

| 필드 | 기존 코드 | 쿼리 |
|---|---|---|
| `image` | `obj.images.order_by("id").first()` | 제품마다 1 |
| `reviewCount` | `obj.reviews.count()` | 제품마다 1 |
| `reviewAvg` | `obj.reviews.aggregate(Avg("rate"))` | 제품마다 1 |

목록 view에는 prefetch가 없었다. 있었더라도 `order_by().first()`와 `aggregate()`는 미리 가져온 데이터를 쓰지 않고 새 쿼리를 보낸다.

**해결**

- `annotate_product_summary(queryset)`: 세 값을 목록 쿼리 안에 **서브쿼리**로 붙인다. 바깥 행의 제품 id(`OuterRef("pk")`)로 이미지, 리뷰 수, 평균을 찾는다.
- `ProductSummarySerializer`: 붙여 둔 값(`summary_image`, `summary_review_count`, `summary_review_avg`)을 읽기만 한다. 내용이 같던 list/search serializer는 이 하나로 합쳤고, ranking은 이를 상속해 `rankDiff`만 더한다.
- 평균은 기존과 같이 DB의 `AVG` 결과를 `round(float(...), 2)`해서 소수점 값도 같게 나온다.

**JOIN이 아니라 서브쿼리인 이유**

목록 쿼리에는 이미 조회수 합계(`Sum("daily_views__views")`)를 위한 JOIN이 있다. 여기에 리뷰까지 JOIN하면 행이 "조회수 줄 수 × 리뷰 줄 수"로 곱해져서 조회수 합계와 리뷰 수가 부풀려진다. 서브쿼리는 행마다 값 하나만 돌려주므로 바깥 행 수가 그대로다. 이 실수는 정답 비교 테스트가 잡는다 (조회수 기록과 리뷰가 여러 개인 제품이 있다).

**결과**

| | 제품 2개 | 제품 6개 |
|---|---|---|
| before | 8 | 20 |
| after | 2 (개수 1 + 목록 1) | 2 |

- 정답 비교 21개 통과 (응답 변화 없음)
- 쿼리 수 테스트 3개 `@expectedFailure` 제거
- Swagger 스키마 이름이 `ProductsList`, `ProductSearch`에서 `ProductSummary` 하나로 바뀌었다 (필드 구성은 같다)

### 단위 2: main (2026-12-09)

**원인**

| 대상 | 기존 코드 | 쿼리 |
|---|---|---|
| 오늘 조회수 상위 10개 제품 (`MainSerializer`) | 단위 1과 같은 방식으로 `image`, `reviewCount`, `reviewAvg`를 제품마다 조회 | 제품마다 3 |
| 인기 소분류 목록 (`topSmallCategories`) | `sc.middle_category.category`, `sc.middle_category.big_category.category` 접근 | 소분류마다 2 |

**해결**

- 제품: `MainSerializer`는 필드와 계산이 `ProductSummarySerializer`와 같아서 지우고, 단위 1의 `annotate_product_summary` + `ProductSummarySerializer`를 그대로 쓴다. 오늘 조회수 `Sum` JOIN과 함께 쓰지만, 단위 1의 랭킹과 같은 이유로 서브쿼리라 행이 곱해지지 않는다.
- 소분류: `select_related("middle_category__big_category")`로 중분류와 대분류를 소분류 쿼리에 JOIN해서 함께 가져온다. 소분류 하나에 중분류·대분류는 하나씩이라(정방향 FK) 행이 곱해지지 않는다.

**결과**

| | 제품 2개, 소분류 1개 | 제품 6개, 소분류 3개 |
|---|---|---|
| before | 11 | 27 |
| after | 3 (소분류 1 + 제품 1 + 가이드 1) | 3 |

- 정답 비교 통과 (응답 변화 없음)
- 쿼리 수 테스트 1개 `@expectedFailure` 제거
- Swagger 스키마 변화 없음 (main 응답에 serializer 스키마가 선언돼 있지 않았다)

### 단위 3: category (2026-12-09)

**원인**

view에는 이미 `prefetch_related("middle_categories__small_categories")`가 있었지만 serializer가 미리 가져온 데이터를 쓰지 않았다.

| 대상 | 기존 코드 | 쿼리 |
|---|---|---|
| 중분류 목록 | `obj.middle_categories.order_by("id")` | 대분류마다 1 |
| 소분류 이름 | `obj.small_categories.order_by("id").values_list(...)` | 중분류마다 1 |

prefetch한 데이터는 `.all()`로 꺼낼 때만 쓰인다. `order_by`, `values_list`, `filter`처럼 쿼리셋을 새로 만들면 DB에 다시 물어본다. 그래서 prefetch 쿼리 2개가 낭비되고 N+1도 그대로 남아 있었다.

**해결**

- 정렬을 serializer에서 prefetch 쪽으로 옮겼다. `Prefetch("middle_categories", queryset=MiddleCategory.objects.order_by("id"))`, 소분류도 같은 방식이다.
- serializer는 `.all()`로 미리 가져온 데이터를 읽기만 한다. 소분류 이름은 `values_list` 대신 객체에서 `category`를 꺼낸다.
- 중분류·소분류는 역방향 관계(대분류 하나에 중분류 여러 개)라 JOIN하면 행이 곱해진다. 그래서 `select_related`가 아니라 `prefetch_related`(단계마다 별도 쿼리 1개)를 쓴다.

**결과**

| | 기본 데이터 | 대분류 1, 중분류 2, 소분류 6개 추가 |
|---|---|---|
| before | 5 | 8 |
| after | 3 (대분류 1 + 중분류 1 + 소분류 1) | 3 |

- 정답 비교 통과 (응답 변화 없음, 순서 포함)
- 쿼리 수 테스트 1개 `@expectedFailure` 제거
- Swagger 스키마 변화 없음

### 단위 4: rating_stats (2026-12-09)

**원인**

별점 분포를 별점(1\~5)마다 따로 셌다. 리뷰 존재 확인과 전체 개수도 각각 쿼리였다.

| 대상 | 기존 코드 | 쿼리 |
|---|---|---|
| 리뷰 존재 확인 | `reviews.exists()` | 1 |
| 별점별 개수 | `reviews.filter(rate=i).count()` | 별점마다 1 (5개) |
| 전체 개수 | `reviews.count()` | 1 |

**해결**

- `aggregate`에 조건부 집계(`Count("id", filter=Q(rate=i))`)를 별점 5개와 전체 개수까지 넣어 쿼리 1개로 계산한다. SQL로는 `COUNT(...) FILTER (WHERE rate = 1)` 같은 열이 한 SELECT에 들어간다.
- 리뷰 존재 확인은 `exists()` 대신 집계한 전체 개수가 0인지로 판단한다.
- 평균은 기존처럼 Python에서 `round(합계 / 개수, 1)`로 계산한다. DB의 `Avg`를 쓰면 반올림 방식과 타입이 달라질 수 있어서 응답이 바뀌지 않도록 그대로 뒀다.
- `values("rate").annotate(Count)`(GROUP BY)도 쿼리 1개지만, 리뷰가 없는 별점을 0으로 채우는 코드가 따로 필요하다. 조건부 집계는 별점 5개가 항상 결과에 들어와서 기존 반복문을 그대로 쓸 수 있다.

**결과**

| | 리뷰 많은 제품 | 리뷰 없는 제품 | 반올림 제품 |
|---|---|---|---|
| before | 8 | 2 | 8 |
| after | 2 (제품 확인 1 + 집계 1) | 2 | 2 |

- 정답 비교 통과 (응답 변화 없음). 별점 매핑을 뒤집으면 정답 비교 2개가 실패하는 것도 확인했다.
- 쿼리 수 테스트 1개 `@expectedFailure` 제거
- Swagger 스키마 변화 없음 (view 로직만 바뀌고 `extend_schema`는 그대로다)

### 단위 5: random_products (2026-12-10)

**원인**

후보 제품(사용자가 리뷰를 안 쓴 제품)을 전부 객체로 불러온 뒤 Python에서 3개를 뽑았다. 그런데 대표 이미지는 뽑힌 제품마다 다시 조회했다.

| 대상 | 기존 코드 | 쿼리 |
|---|---|---|
| 후보 수 | `unreviewed_products.count()` | 1 |
| 후보 전체 | `list(unreviewed_products)` | 1 |
| 후보 전체의 이미지 | `prefetch_related("images")` | 1 |
| 대표 이미지 | `product.images.first()` | 뽑힌 제품마다 1 (최대 3개) |

- `.first()`는 prefetch한 데이터를 쓰지 않고 새 쿼리를 보낸다. 그래서 prefetch는 쿼리 수만 하나 늘리고 쓰이지 않았다.
- 3개만 쓰는데 후보 제품 전부와 그 이미지 전부를 메모리에 올렸다. 운영 DB에서는 쿼리 수보다 이 부분이 더 무겁다.

**해결**

- 후보는 `values_list("id")`로 id만 가져온다. 후보 수는 이 목록의 길이로 계산해서 `count()` 쿼리가 없어졌다.
- 뽑기는 기존처럼 Python `random.sample`로 한다. 대상이 제품 객체에서 id로 바뀌었을 뿐 후보가 같아서 뽑힐 확률도 같다.
- 뽑힌 id만 다시 조회하고, 대표 이미지는 서브쿼리(`ProductImage ... order_by("id").values("url")[:1]`)로 같은 쿼리에 붙인다. 기존 `.first()`는 정렬이 없는 모델에서 pk 순으로 첫 번째를 가져오므로 `order_by("id")`가 같은 결과를 낸다. 단위 1의 `annotate_product_summary`와 같은 방식이다.
- 응답 순서는 `random.sample`이 뽑은 순서대로 유지한다. `filter(id__in=...)` 결과를 dict로 만든 뒤 뽑은 id 순서로 꺼낸다.
- 같은 블록에 있던 디버깅용 `print("DEBUG: ...")` 2줄을 지웠다. 응답과 관계없고, 운영 서버 로그에 요청마다 찍히기만 했다.
- 다른 방법을 쓰지 않은 이유:
  - `order_by("?")[:3]`: DB에서 바로 3개를 뽑는다. 하지만 후보 전체를 무작위로 정렬해야 하고, 뽑는 주체가 Python에서 DB로 바뀐다.
  - `.first()` 대신 prefetch한 `images.all()`에서 첫 번째 쓰기: 쿼리 수는 3개로 줄지만 후보 전체와 그 이미지를 불러오는 문제는 그대로다.

**결과**

| | 리뷰 안 쓴 제품 3개인 사용자 |
|---|---|
| before | 6 |
| after | 2 (후보 id 1 + 뽑힌 제품과 대표 이미지 1) |

- 정답 비교 통과 (응답 변화 없음). 대표 이미지 정렬을 `-id`로 뒤집으면 정답 비교가 실패하는 것도 확인했다. 이미지가 2장인 제품 1010이 있어서 걸러진다.
- 쿼리 수 테스트 1개 `@expectedFailure` 제거
- Swagger 스키마 변화 없음

### 단위 6: product_detail (2026-12-10)

**원인**

쿼리 로그로 확인한 19개(데이터 많은 제품, 비로그인)의 구성이다.

| 대상 | 기존 코드 | 쿼리 |
|---|---|---|
| 제품 | `get_object()` | 1 |
| 성분 → 성분 → 가이드 | `prefetch_related("ingredients__ingredient__guide")` | 3 |
| 이미지 | `prefetch_related("images")` | 1 |
| 리뷰 전체 | `prefetch_related("reviews")` | 1 |
| 조회수 기록 | `record_view` | 3 (오늘 첫 조회면 5) |
| 리뷰 평균 | `obj.reviews.aggregate(Avg)` | 1 |
| 소분류 + 아이콘 | `get_smallCategories` | 1 |
| 랭킹용 소분류 목록 | `get_ranking` | 1 |
| **월간 랭킹** | `get_ranking` 반복문 | **소분류마다 1** |
| 리뷰 이미지 | `get_reviewImages` | 1 |
| 기타원료 수 | `product_other_ingredients.count()` | 1 |
| 기타원료 목록 | `product_other_ingredients` (prefetch 없음) | 1 |
| **기타원료 이름** | `other_ingredient.name` | **원료마다 1** |

- N+1은 랭킹(소분류마다)과 기타원료 이름(원료마다) 두 곳이다.
- 리뷰는 개수를 세려고 전체를 불러왔고, 평균은 `aggregate`가 prefetch를 쓰지 않아 따로 한 번 더 조회했다. 리뷰가 많은 제품일수록 메모리 비용이 크다.

**해결**

- **랭킹: 윈도우 함수로 소분류 전체를 쿼리 1개에.** `ProductDailyView`에서 제품이 속한 소분류들(`category_id__in`)과 기간으로 거른 뒤 (소분류, 제품)별로 조회수를 합친다. `ROW_NUMBER() OVER (PARTITION BY 소분류 ORDER BY 합계 DESC, 제품 id)`로 소분류마다 순위를 매기고 50위까지만 가져온다(`filter(rank__lte=50)`, Django가 바깥 쿼리의 WHERE로 만든다). 그중 이 제품의 행만 골라 순위로 쓴다.
  - 기존과 같은 정렬(`-totalViews`, `id`)과 같은 50위 제한이라 순위가 같다. 50위 안에 없으면 기존처럼 `None`이다.
  - 집계(`Sum`)와 윈도우 함수를 한 `annotate`에 넣으면 윈도우 함수가 GROUP BY에 들어가 PostgreSQL이 거부한다. 그래서 `annotate`를 둘로 나눴다.
  - 바깥 쿼리에서 제품 id로 거르지 않은 이유: 윈도우 함수가 아닌 조건은 Django가 안쪽 WHERE에 넣는다. 그러면 순위를 매기기 전에 다른 제품이 빠져 모든 순위가 1이 된다. 그래서 50위까지 받아 Python에서 고른다. 기존 코드도 소분류마다 50개를 받았다.
- **기타원료: `Prefetch` + `select_related`.** `ProductOtherIngredient`를 원료와 JOIN해서 쿼리 1개로 가져온다. 개수(`count()`)도 prefetch한 데이터로 계산해서 COUNT 쿼리가 없어졌다.
- **성분: `Prefetch` + `select_related("ingredient__guide")`.** 3개였던 prefetch 쿼리가 JOIN 1개가 된다. 가이드는 역방향 OneToOne이라 없으면 `getattr(..., "guide", None)`이 기존처럼 None을 돌려준다.
- **리뷰 개수·평균: 제품 조회에 `annotate`.** `Count("reviews")`, `Avg("reviews__rate")`를 제품 쿼리에 붙이고 리뷰 prefetch는 뺐다. 제품 1개만 조회하고 JOIN하는 다대일 관계가 리뷰 하나뿐이라 개수가 부풀지 않는다. 그래서 단위 1처럼 서브쿼리를 쓰지 않고 JOIN + GROUP BY로 충분하다. 반올림(`round(float(...), 2)`)은 그대로다.
- 그대로 둔 것:
  - `record_view` 3\~5개: 조회수 증가는 부작용이라 유지한다(1장 원칙).
  - 소분류 + 아이콘, 랭킹용 소분류 목록 2개: 하나로 합칠 수 있지만, 랭킹용 목록에는 정렬이 없어서 합치면 `ranking` 순서가 바뀔 수 있다. 쿼리 1개를 줄이려고 응답 순서 위험을 지지 않았다.
  - 이미지, 리뷰 이미지 각 1개, 로그인 시 내 리뷰 여부 1개: 반복이 아니다.

**결과**

| | 데이터 많은 제품 | 빈 제품 (오늘 첫 조회) |
|---|---|---|
| before | 19 | 17 |
| after | 11 | 14 |

- 소분류가 1개 → 3개로 늘어도 쿼리 수가 같다 (쿼리 수 테스트 통과).
- 정답 비교 통과 (응답 변화 없음), 조회수 증가·daily_view 생성 테스트 통과.
- 정답 데이터의 랭킹은 모두 1위라 순위 계산이 틀려도 걸러지지 않을 수 있다. 그래서 임시 테스트로 기존 반복문과 새 쿼리의 결과를 직접 비교했다. 제품 400개, 소분류 3개, 무작위 조회수(동점 포함, 오늘·30일 이전 포함, 같은 소분류 중복 연결 포함)에서 모든 제품의 결과가 같았다. 순위 1\~50위와 조회수는 있지만 50위 밖이라 `None`인 287건을 확인했다. 임시 테스트는 커밋하지 않았다.
- 쿼리 수 테스트 2개 `@expectedFailure` 제거 → 남은 `@expectedFailure` 없음
- Swagger 스키마 변화 없음

### 쿼리 수 고정 (2026-12-10)

**왜 필요한가**

지금까지의 쿼리 수 테스트는 "데이터가 늘어도 같은지"와 "before보다 적은지"만 확인한다. 그래서 반복이 아닌 쿼리가 몇 개 늘어나는 건 막지 못한다. 실제로 상세 API에서 기타원료 prefetch를 일부러 빼 봤더니 쿼리가 11개에서 14개로 늘었는데, 기존 테스트는 모두 통과했다(19보다 적고, 소분류가 늘어도 같아서). prefetch는 실험 후 되돌렸다. benchmark의 product_detail 14개는 이 실험과 숫자만 같고 원인이 다르다 (BENCHMARK.md 6장 "테스트의 쿼리 수와 다른 이유").

**방법**

`QueryCountExactTests`(`products/tests/test_query_counts.py`)에서 정답 비교와 같은 요청을 보내고 `assertNumQueries`로 정확한 수를 확인한다. 다르면 실패하면서 실제로 나간 SQL 목록을 보여준다. 쿼리를 줄였다면 숫자를 낮추고, 늘려야 한다면 이유를 이 문서에 남긴 뒤 숫자를 올린다.

| 엔드포인트 | 확인하는 요청 | 쿼리 수 |
|---|---|---:|
| list | 기본, 리뷰순, 소분류, 대분류, 2페이지 | 2 |
| search | 검색어 없음, 검색어(공백 무시), 태그, 리뷰순 | 2 |
| ranking | daily, monthly, daily + 소분류 | 2 |
| main | 비로그인 | 3 |
| category | 전체 트리 | 3 |
| detail | 데이터 많은 제품 | 11 |
| detail | 오늘 첫 조회 (daily_view 생성: SAVEPOINT · INSERT · RELEASE 추가) | 14 |
| detail | 로그인 (내 리뷰 여부 추가) | 12 |
| rating_stats | 리뷰 많은 제품, 리뷰 없는 제품, 반올림 제품 | 2 |
| random_products | 로그인 사용자 | 2 |

- 같은 요청을 두 번 보내도 쿼리 수가 같은 걸 확인했다. 오늘 첫 조회만 두 번째부터 11개가 된다. Django `TestCase`가 테스트 메서드마다 DB를 되돌리므로 테스트에서는 항상 14개다.
- 기타원료 prefetch를 빼면 detail 테스트 3개가 실패하는 걸 확인했다.
- 기존 쿼리 수 테스트(늘어나지 않는지, before보다 적은지)는 그대로 둔다. 실패했을 때 어떤 종류의 문제인지(N+1이 다시 생겼는지, 고정 쿼리가 늘었는지) 구분하는 데 도움이 된다.

## 10. 범위 밖 후속 과제

이번 리팩토링(#294)을 하다가 발견했지만 쿼리 수와 관계없어서 따로 다룰 일이다.

- **응답 생성 방식 통일 (review 앱)**: 응답을 만드는 방식이 API마다 섞여 있다. 리뷰 작성·수정, 이미지 업로드·삭제, 신고, 차단 6곳은 응답 dict를 ResponseSerializer에 통과시킨다. 별점 통계 등 나머지는 dict를 바로 `Response(...)`로 반환한다. 이쪽도 ResponseSerializer가 정의되어 있지만 Swagger 문서용으로만 쓰인다.
  - 기준을 정해 통일하고, 정한 기준은 CLAUDE.md 코드 작성 규칙에 남긴다.
    - 모든 응답을 serializer로 만들기
    - 모델은 serializer, 계산값은 dict로 만들기
  - serializer를 거치게 하면 타입이나 키 순서가 바뀔 수 있다. 정답 비교 테스트로 응답이 바뀌지 않았는지 확인하면서 진행한다.
- **오류 로그를 logger로 교체 (review 앱)**: `BlockUserReviewsView`는 예외가 나면 `print`로 오류 메시지와 traceback을 출력한다. 표준 출력이라 로그 레벨로 거를 수 없고, 운영에서는 Sentry에도 전달되지 않는다. `logging.getLogger(__name__)`의 `logger.exception(...)`으로 바꾼다. 다른 앱에 남은 `print`도 같은 기준으로 정리한다.
- **CI에서 테스트 자동 실행**: 지금은 CI(`.github/workflows`)도 git hook도 없어서, 누군가 직접 `python manage.py test`를 실행할 때만 테스트가 돈다. 그래서 정답 비교·쿼리 수 테스트가 있어도 회귀를 놓칠 수 있다. GitHub Actions에서 PR·push마다 전체 테스트를 실행한다.
  - PostgreSQL 서비스 컨테이너를 띄운다. 호스트가 `localhost`라서 테스트의 로컬 DB 확인(`products/tests/support.py`)을 그대로 통과한다.
  - 필수 환경변수(DB, AWS 등)는 테스트용 가짜 값으로 채운다. 실제 키는 넣지 않는다.
  - 실패하면 PR에서 머지하지 못하도록 브랜치 보호 규칙에 연결하는 것도 함께 검토한다.
- **DB 연결 재사용 검토**: 운영 트레이스에서 요청마다 DB 연결(`connect`)에 약 30ms가 든다 (BENCHMARK.md 7장). `CONN_MAX_AGE: 0`이라 요청마다 연결을 새로 맺기 때문이다. 쿼리 수를 2\~3개로 줄인 뒤에는 응답시간에서 이 비용의 비중이 커진다.
  - `CONN_MAX_AGE`를 늘리거나 커넥션 풀을 쓰는 방법을 검토한다.
  - Supabase 풀러 방식(session / transaction)과 Cloud Run 인스턴스 수에 따라 연결 수 제한에 걸릴 수 있어서, 적용 전에 따로 검증한다.
- **4초 이상 걸리는 요청 원인 확인**: Cloud Run 요청 로그에서 rating과 reviews는 요청의 약 10%가 배포 전후 모두 4초 이상 걸렸다 (BENCHMARK.md 7장). 쿼리 수와 관계없는 대조군(reviews)에서도 같아서 콜드 스타트로 추정하지만 확인하지 않았다.
  - 느린 요청의 시각과 Cloud Run 인스턴스 시작 로그를 맞춰 보고 원인부터 확인한다.
  - 콜드 스타트가 맞으면 최소 인스턴스 수(`min-instances`)를 1로 두는 방법과 비용을 함께 검토한다.
- **리뷰 상세 응답에서 작성자 이메일 제거 (review 앱)**: 리뷰 상세 API(`/review/detail/{id}/`)는 로그인 없이 호출할 수 있는데(`AllowAny`), 응답의 작성자 정보에 이메일이 들어 있다 (`review/views.py`의 `ReviewDetailView`). 리뷰 id가 순번이라 id를 바꿔가며 호출하면 리뷰 작성자 전원의 이메일을 모을 수 있다. benchmark 스냅샷(`perf/snapshots/*/review_detail.json`)을 보다가 발견했다.
  - 현재 리뷰 작성자는 모두 스태프 계정이라 당장 문제는 없다. 일반 사용자가 리뷰를 쓰기 전에 처리한다.
  - 앱이 이 필드를 쓰는지 먼저 확인한다. 쓰지 않으면 응답과 Swagger 예시에서 `email`을 뺀다. "내 리뷰인지" 판단에 쓰고 있다면 앱이 `id`로 비교하도록 먼저 바꾼다.
  - 응답이 바뀌는 변경이라 리팩토링(#294)과 별도 이슈로 진행한다.
- **Sentry 에러 한도를 쓰는 스캐너 요청 무시 (설정)**: 서버 IP를 Host 헤더로 보내는 스캐너 요청(예: `/admin/config.php`)을 Django가 `DisallowedHost`로 거부하면서 남긴 로그가 Sentry 에러로 수집된다. 30일 동안 약 4.1K건으로 에러 사용량의 대부분을 차지했다 (2026-12-15, 월 한도 80% 알림). #294 운영 비교를 준비하다 발견했다.
  - 요청은 400으로 거부되어 보안 문제는 없다. 이슈를 Archive해도 이벤트는 계속 수집·집계된다.
  - Sentry 초기화 뒤 `ignore_logger("django.security.DisallowedHost")`를 추가해 이 로그만 보내지 않는다. 서버 IP를 `ALLOWED_HOSTS`에 추가하지 않는다.
  - 설정 변경이라 리팩토링(#294)과 별도 이슈로 진행한다.
