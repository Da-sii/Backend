# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 커밋 메시지 규칙

```
type: 설명(#이슈번호)
```

| type | 사용 시점 |
|---|---|
| `feat` | 새 기능 추가 |
| `fix` | 버그 수정 |
| `chore` | 빌드, 설정, 패키지 등 기능 무관 변경 |
| `refactor` | 기능 변경 없는 코드 개선 |
| `docs` | 문서 수정 |

이슈 번호가 없을 때는 `(#이슈번호)` 생략.

## 코드 작성 규칙

- 코드에는 변경 이유, 이력, 작업 과정을 설명하는 주석이나 docstring을 달지 않는다 (예: "쿼리 3개 → 1개", "JOIN 대신 서브쿼리를 쓴 이유"). 이런 내용은 커밋 메시지나 문서(예: `perf/PLAN.md` 작업 기록)에 남긴다.
- 코드만 봐서는 알 수 없는 비즈니스 규칙(예: 월간 랭킹에서 오늘 제외, 검색 시 공백 무시)은 주석으로 남겨도 된다.
- 기존 클래스와 내용이 같은 빈 하위 클래스(`pass`만 있는 클래스)를 이름 유지용으로 만들지 않는다. 기존 클래스를 그대로 쓴다.

## 리팩토링 규칙

리팩토링은 응답을 바꾸지 않는다. 예시: `perf/` (#294 조회 API 쿼리 개선)

1. **계획 문서 먼저**: 배경, 범위, 검증 기준, 작업 단위, 진행 체크리스트를 문서(예: `perf/PLAN.md`)에 정리하고 시작한다.
2. **기준 테스트 먼저**: 리팩토링 전 코드로 기록한 응답과 비교하는 정답(스냅샷) 테스트, 목표를 확인하는 테스트(예: 데이터가 늘어도 쿼리 수가 같은지)를 먼저 만든다. 목표 테스트는 리팩토링 전 코드에서 실패해야 하므로 `@expectedFailure`로 시작하고, 해당 단위를 끝내면 뗀다.
3. **성능 개선이면 before 측정**: 같은 조건에서 다시 잴 수 있는 스크립트로 측정하고 결과를 커밋한다 (예: `perf/BENCHMARK.md`).
4. **작업 단위별 진행**: 단위마다 전체 테스트 통과 → 커밋 1개. 응답을 바꿔야 하는 상황이 생기면 멈추고 먼저 논의한다.
5. **단위마다 기록**: 원인, 해결 방법, 다른 방법 대신 그것을 고른 이유, 전후 수치를 계획 문서의 작업 기록에 남긴다. 코드 주석에는 남기지 않는다.
6. **리뷰는 전략 중심으로**: 변경을 보고할 때 diff 나열보다 택한 전략(서브쿼리, prefetch, select_related 등)과 그 이유를 요약한다.
7. **after 측정**: 모든 단위를 끝내면 before와 같은 조건(가능하면 같은 날)으로 다시 측정해 비교한다.

## Commands

```bash
# 서버 실행
python manage.py runserver

# 마이그레이션 생성 및 적용
python manage.py makemigrations
python manage.py migrate

# Lint (ruff)
ruff check .
ruff format .

# 테스트 전체
python manage.py test

# 특정 앱 테스트
python manage.py test users
python manage.py test products

# 슈퍼유저 생성
python manage.py createsuperuser
```

## 기술 스택

- **Framework**: Django 5.2.5 + Django REST Framework
- **인증**: `rest_framework_simplejwt` — Access token(15분) / Refresh token(14일, HttpOnly 쿠키)
- **DB**: PostgreSQL (`psycopg2-binary`)
- **스토리지**: AWS S3 + CloudFront (이미지 URL)
- **API 문서**: `drf-spectacular` (`/api/docs/` Swagger UI, `/api/redoc/` ReDoc)
- **모니터링**: Sentry (프로덕션에서만 활성화, `DEBUG=False` 조건)
- **Lint**: `ruff` (쌍따옴표 강제, line-length 88)
- **SMS**: CoolSMS (`git+https://github.com/coolsms/python-sdk.git`)
- **환경변수**: `python-decouple` + `python-dotenv`

## 아키텍처

### 앱 구조

| 앱 | 역할 |
|---|---|
| `users` | 커스텀 User 모델, 이메일/카카오/애플 로그인, 계정 관리 |
| `socials` | Apple Sign-In, 광고 문의, 소셜 pre-login 약관 확인 |
| `auth` | 전화번호 인증(SMS/Octomo), 인증 토큰 발급 |
| `products` | 제품·성분·카테고리 CRUD, 데이터 임포트 |
| `review` | 리뷰 작성/신고/차단 |
| `common` | 배너(Banner/BannerDetail), 유틸 뷰 |
| `dasii_backend` | 설정, 루트 URL, 고객 지원 페이지 |

### URL 구조

```
/auth/         → auth 앱 (전화번호 인증) + users 앱 (로그인/회원가입) + socials 앱 (소셜 로그인)
/products/     → products.urls.product_urls
/ingredients/  → products.urls.ingredient_urls
/review/       → review 앱
/banners/      → common 앱
/admin/        → products.admin_urls (커스텀 관리자, JWT 인증)
/django-admin/ → Django 기본 admin
/api/docs/     → Swagger UI
```

### 인증 흐름

모든 소셜 로그인(카카오·애플)과 이메일 로그인은 `generate_jwt_tokens_with_metadata(user, token_type)` (`users/utils.py`)를 통해 JWT를 발급한다. JWT payload에 `tokenType` (`email`/`kakao`/`apple`) 클레임이 포함되며, 카카오 토큰도 JWT에 embed된다. Refresh token은 HttpOnly 쿠키(`refresh_token`)로 전달되고, Access token은 응답 body에 포함된다.

비밀번호 변경 같은 기능은 `tokenType == "email"` 여부를 토큰에서 확인해 소셜 로그인 사용자를 거부한다.

전화번호 인증 완료 시 5분 유효 JWT 인증 토큰을 발급(`auth/token_utils.py`)하고, 비밀번호 재설정 API에서 이 토큰을 검증한다.

### DB 스키마 핵심 관계

```
User (users)
  └── Review (review) — FK user
  └── ReviewReport (review) — FK reporter
  └── BlockedReview / BlockedUser (review)
  └── ProductRequest (products)

Product (products)
  ├── ProductImage — FK product
  ├── ProductDailyView — FK product (날짜별 조회수)
  ├── ProductIngredient — FK product + ingredient (M:N 중간 테이블)
  ├── ProductOtherIngredient — FK product + other_ingredient
  └── CategoryProduct — FK product + SmallCategory (M:N 중간 테이블)

Ingredient (products)
  └── IngredientGuide — OneToOne ingredient

BigCategory → MiddleCategory → SmallCategory (3단계 계층)

Banner (common)
  └── BannerDetail — FK banner
```

### 환경변수 관리

`.env`와 `.env.kakao` 두 파일을 사용한다. `decouple.config()`는 필수 값(DB, AWS 등)에, `os.getenv()`는 선택 값에 사용된다.

필수 환경변수:
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
- `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_REGION_NAME`, `AWS_S3_BASE_URL`, `CLOUDFRONT_DOMAIN`

선택 환경변수 (`.env.kakao`):
- `KAKAO_REST_API_KEY`, `KAKAO_REDIRECT_URI`, `KAKAO_CLIENT_SECRET`

선택 환경변수 (`.env`):
- `SMS_API_KEY`, `SMS_API_URL`, `SMS_SENDER_NUMBER`
- `FOOD_API_KEY`, `OCTOMO_API_KEY`
- `SENTRY_DSN` (프로덕션)
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`

### 주요 패턴

- **모델 분리**: `products/models/` 하위에 `product.py`, `ingredient.py`, `category.py`로 분리되고 `__init__.py`에서 re-export
- **Serializer/View 분리**: `products/serializers/`, `products/views/`도 동일하게 파일별 분리
- **커스텀 예외 핸들러**: `users/exceptions.py`의 `custom_exception_handler`가 `REST_FRAMEWORK`에 등록
- **관리자 페이지**: `/admin/`은 Django admin이 아닌 `products/admin_views.py` 기반 커스텀 페이지
- **데이터 임포트**: `products/api/import_ingredients.py` — 외부 식품 API에서 성분 데이터 임포트, `ImportJob` 모델로 진행 상태 추적

## 외부 API

### 쿠팡 파트너스
- 인증: HMAC (CEA 방식) — Access Key / Secret Key
- Endpoint: GET https://api-gateway.coupang.com/v2/providers/affiliate_open_api/apis/openapi/v1/products/search
- 제한: 분당 50회
- 주요 파라미터: keyword (required), limit (최대 10)
- 주요 응답 필드: productId, productName, productPrice, productUrl, rank
- 환경변수: COUPANG_ACCESS_KEY, COUPANG_SECRET_KEY (.env)