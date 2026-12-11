"""정답 비교용 가상 데이터셋 (perf/PLAN.md 3-1).

응답이 실행할 때마다 흔들리지 않도록:
- 모든 행의 id를 직접 지정한다 (DB 자동 번호는 테스트 순서에 따라 달라질 수 있다).
- 조회수 날짜는 고정 날짜가 아니라 "오늘 기준 N일 전"으로 넣는다 (언제 실행해도 같은 상황).
- 랜덤으로 고르는 API는 후보 수를 반환 개수 이하로 맞춘다
  (가이드 2개 ≤ 메인 최대 10개, RANDOM_USER가 리뷰 안 쓴 제품 3개 = random_products 3개).
"""

from datetime import timedelta

from django.utils import timezone

from products.models import (
    BigCategory,
    CategoryProduct,
    Ingredient,
    IngredientGuide,
    MiddleCategory,
    OtherIngredient,
    Product,
    ProductDailyView,
    ProductImage,
    ProductIngredient,
    ProductOtherIngredient,
    SmallCategory,
)
from review.models import Review, ReviewImage
from users.models import User

# --- 자주 참조하는 id -----------------------------------------------------------
P_RICH = 1001  # 리뷰 3 · 이미지 2 · 리뷰 이미지 7 · 소분류 2 · 성분 2 · 기타원료 2
P_EMPTY = 1002  # 리뷰 0 · 이미지 0 · 조회수 0 · 성분 0
P_ROUND = 1003  # 별점 4,3,3 → 평균 3.33 (반올림 확인)
REVIEWER_A = 9001
REVIEWER_B = 9002
RANDOM_USER = 9003  # 리뷰 안 쓴 제품이 정확히 3개 (1002, 1010, 1012)
SMALL_FAT = "체지방감소"
BIG_DIET = "다이어트"
TAG = "탄수중독"

# --- 카테고리 ------------------------------------------------------------------
BIG_CATEGORIES = [
    (201, "다이어트"),
    (202, "건강"),
    (203, "빈대분류"),  # 중분류 없음
]
MIDDLE_CATEGORIES = [
    (301, "체지방", 201),
    (302, "탄수화물", 201),
    (303, "장건강", 202),
]
SMALL_CATEGORIES = [
    (401, "체지방감소", 301),
    (402, "식욕억제", 301),
    (403, "전체", 301),  # main·ranking_category에서 제외되는지
    (404, "탄수차단", 302),
    (405, "유산균", 303),
    (406, "빈소분류", 303),  # 연결된 제품 없음 → 조회수 합계 0
]

# --- 제품 (id, 이름, 회사, 소분류 id 목록) ---------------------------------------------
PRODUCTS = [
    (1001, "다이어트 컷 프로", "가나제약", [401, 404]),
    (1002, "빈 제품", "다라바이오", [401]),
    (1003, "가르시니아 캄보지아 플러스", "마바헬스", [402]),  # 띄어쓰기 무시 검색
    (1004, "유산균 데일리 A", "사아랩", [405]),  # 1005와 조회수·리뷰 동점
    (1005, "유산균 데일리 B", "사아랩", [405]),
    (1006, "체지방 신상품", "자차제약", [401]),  # 어제 조회수 없음 → rankDiff null
    (1007, "식욕 케어", "카타헬스", [402]),
    (1008, "탄수 블록", "파하바이오", [404]),
    (1009, "장건강 프로", "가나제약", [405]),
    (1010, "전체 카테고리 제품", "다라바이오", [403]),
    (1011, "체지방 라이트", "마바헬스", [401]),
    (1012, "카테고리 없는 제품", "사아랩", []),
]

# 대표 이미지 (id, 제품). 대표 이미지 = 제품의 id가 가장 작은 이미지 (저장 순서와 무관)
PRODUCT_IMAGES = [
    (1101, 1001),
    (1102, 1001),
    (1103, 1003),
    (1104, 1004),
    (1105, 1005),
    (1106, 1006),
    (1107, 1008),
    (1108, 1009),
    (1109, 1011),
    (1111, 1010),  # 일부러 번호 역순으로 저장 → 대표는 1110이어야 해요
    (1110, 1010),  # 1010은 random_products 후보라 이미지 조회 경로를 검증해요
]

# 조회수 (제품, 오늘 기준 며칠 전, 조회수)
# daily 랭킹: 어제~오늘 / daily 이전 순위: 어제 / monthly: 30일 전~어제 / 이전 월간: 60~31일 전
DAILY_VIEWS = [
    (1001, 0, 5), (1001, 1, 10), (1001, 5, 20), (1001, 40, 3),
    (1003, 0, 8), (1003, 1, 2), (1003, 10, 15), (1003, 45, 30),
    (1004, 0, 3), (1004, 1, 3), (1004, 3, 7),
    (1005, 0, 3), (1005, 1, 3), (1005, 3, 7),
    (1006, 0, 12),
    (1007, 1, 9), (1007, 20, 1),
    (1008, 0, 1), (1008, 2, 4), (1008, 31, 50),
    (1009, 0, 1), (1009, 29, 6),
    (1010, 0, 1), (1010, 60, 10),
    (1011, 0, 2), (1011, 1, 1),
    (1012, 0, 4), (1012, 1, 4),
]  # fmt: skip

# --- 사용자·리뷰 -----------------------------------------------------------------
USERS = [
    (REVIEWER_A, "reviewer.a@test.local", "리뷰어A"),
    (REVIEWER_B, "reviewer.b@test.local", "리뷰어B"),
    (RANDOM_USER, "random.user@test.local", "랜덤유저"),
]

# (리뷰 id, 작성자, 제품, 별점)
REVIEWS = [
    (1301, REVIEWER_A, 1001, 5),
    (1302, REVIEWER_B, 1001, 4),
    (1303, RANDOM_USER, 1001, 3),
    (1304, REVIEWER_A, 1003, 4),
    (1305, REVIEWER_B, 1003, 3),
    (1306, RANDOM_USER, 1003, 3),
    (1307, RANDOM_USER, 1004, 4),
    (1308, RANDOM_USER, 1005, 4),
    (1309, RANDOM_USER, 1006, 5),
    (1310, RANDOM_USER, 1007, 2),
    (1311, REVIEWER_A, 1007, 1),
    (1312, RANDOM_USER, 1008, 5),
    (1313, RANDOM_USER, 1009, 3),
    (1314, REVIEWER_B, 1009, 5),
    (1315, RANDOM_USER, 1011, 4),
]

# 리뷰 이미지 (id, 리뷰). 제품 1001에 7장 → 상세에서 최신 6장만 나오는지
REVIEW_IMAGES = [
    (1201, 1301), (1202, 1301), (1203, 1301),
    (1204, 1302), (1205, 1302), (1206, 1302), (1207, 1302),
]  # fmt: skip

# --- 성분 ---------------------------------------------------------------------
# (id, 이름, 최소, 최대, 해시태그)
INGREDIENTS = [
    (601, "가르시니아 캄보지아 추출물", "500mg", "1000mg", [TAG, "체지방"]),
    (602, "녹차 추출물", None, None, ["체지방", "카테킨"]),  # 권장량 없음 → unknown
    (603, "프로바이오틱스", "100mg", "200mg", []),
]
GUIDES = [(701, 601), (702, 603)]  # 602는 가이드 없음 → guideId null
# (id, 제품, 성분, 함량)
PRODUCT_INGREDIENTS = [
    (801, 1001, 601, "750mg"),  # 적정
    (802, 1001, 602, "300mg"),  # unknown, 해시태그 "체지방" 중복
    (803, 1003, 601, "1500mg"),  # 초과
    (804, 1004, 603, "50mg"),  # 미만
]
OTHER_INGREDIENTS = [(901, "결정셀룰로스"), (902, "스테아린산 마그네슘")]
PRODUCT_OTHER_INGREDIENTS = [(951, 1001, 901), (952, 1001, 902), (953, 1007, 901)]


def build_dataset():
    today = timezone.now().date()

    BigCategory.objects.bulk_create(
        [BigCategory(id=i, category=name) for i, name in BIG_CATEGORIES]
    )
    MiddleCategory.objects.bulk_create(
        [
            MiddleCategory(id=i, category=name, big_category_id=big)
            for i, name, big in MIDDLE_CATEGORIES
        ]
    )
    SmallCategory.objects.bulk_create(
        [
            SmallCategory(
                id=i,
                category=name,
                middle_category_id=mid,
                icon_url=f"https://cdn.test/icons/{i}.png" if i % 2 else "",
            )
            for i, name, mid in SMALL_CATEGORIES
        ]
    )

    Product.objects.bulk_create(
        [
            Product(
                id=pid,
                name=name,
                company=company,
                productType="건강기능식품",
                coupang=f"https://link.test/{pid}" if pid % 2 else None,
            )
            for pid, name, company, _ in PRODUCTS
        ]
    )
    CategoryProduct.objects.bulk_create(
        [
            CategoryProduct(id=pid * 10 + n, product_id=pid, category_id=sid)
            for pid, _, _, smalls in PRODUCTS
            for n, sid in enumerate(smalls)
        ]
    )
    ProductImage.objects.bulk_create(
        [
            ProductImage(id=i, product_id=pid, url=f"https://cdn.test/products/{i}.jpg")
            for i, pid in PRODUCT_IMAGES
        ]
    )
    ProductDailyView.objects.bulk_create(
        [
            ProductDailyView(
                id=pid * 100 + days, product_id=pid, date=today - timedelta(days=days),
                views=views,
            )
            for pid, days, views in DAILY_VIEWS
        ]
    )  # fmt: skip

    User.objects.bulk_create(
        [
            User(id=uid, email=email, nickname=nickname, is_terms_agreed=True)
            for uid, email, nickname in USERS
        ]
    )
    Review.objects.bulk_create(
        [
            Review(id=rid, user_id=uid, product_id=pid, rate=rate, review=f"리뷰 {rid}")
            for rid, uid, pid, rate in REVIEWS
        ]
    )
    ReviewImage.objects.bulk_create(
        [
            ReviewImage(id=i, review_id=rid, url=f"https://cdn.test/reviews/{i}.jpg")
            for i, rid in REVIEW_IMAGES
        ]
    )

    Ingredient.objects.bulk_create(
        [
            Ingredient(
                id=i,
                name=name,
                mainIngredient=f"{name} 주성분",
                minRecommended=lo,
                maxRecommended=hi,
                effect=[f"{name} 효과"],
                sideEffect=[],
                hashtags=tags,
            )
            for i, name, lo, hi, tags in INGREDIENTS
        ]
    )
    IngredientGuide.objects.bulk_create(
        [
            IngredientGuide(id=i, ingredient_id=ing, keyPoints=["포인트"], sources=[])
            for i, ing in GUIDES
        ]
    )
    ProductIngredient.objects.bulk_create(
        [
            ProductIngredient(id=i, product_id=pid, ingredient_id=ing, amount=amount)
            for i, pid, ing, amount in PRODUCT_INGREDIENTS
        ]
    )
    OtherIngredient.objects.bulk_create(
        [OtherIngredient(id=i, name=name) for i, name in OTHER_INGREDIENTS]
    )
    ProductOtherIngredient.objects.bulk_create(
        [
            ProductOtherIngredient(id=i, product_id=pid, other_ingredient_id=oid)
            for i, pid, oid in PRODUCT_OTHER_INGREDIENTS
        ]
    )
