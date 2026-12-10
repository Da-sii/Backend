"""쿼리 수 테스트 (perf/PLAN.md 3-2).

리팩토링 전 코드에서는 실패하는 게 정상이라 @expectedFailure로 시작한다.
작업 단위를 끝내면 해당 테스트가 통과하면서 "예상하지 못한 성공"으로 전체 테스트가 실패한다.
그때 그 테스트의 @expectedFailure를 떼면, 이후로는 다시 늘어나는 것을 막는 일반 테스트가 된다.
모든 작업 단위를 끝낸 뒤의 정확한 쿼리 수는 QueryCountExactTests에서 고정한다.
"""

from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from products.models import (
    BigCategory,
    CategoryProduct,
    MiddleCategory,
    Product,
    ProductDailyView,
    ProductImage,
    SmallCategory,
)
from products.tests import fixtures as fx
from products.tests.test_golden import GoldenTestCase
from review.models import Review
from users.models import User


def count_queries(testcase, path, params=None, user=None):
    if user is not None:
        testcase.client.force_authenticate(user=user)
    with CaptureQueriesContext(connection) as ctx:
        response = testcase.client.get(path, params or {})
    testcase.client.force_authenticate(user=None)
    testcase.assertEqual(response.status_code, 200, path)
    return len(ctx.captured_queries)


class QueryCountDoesNotGrowTests(APITestCase):
    """데이터가 늘어도 쿼리 수가 그대로인지 (N+1이 해결됐다는 정의)."""

    SMALL = "스케일소분류"
    WORD = "스케일제품"

    def setUp(self):
        self.users = [
            User.objects.create(email=f"scale{i}@test.local", nickname=f"스케일{i}")
            for i in range(2)
        ]
        big = BigCategory.objects.create(category="스케일대분류")
        self.middle = MiddleCategory.objects.create(
            category="스케일중분류", big_category=big
        )
        self.small = SmallCategory.objects.create(
            category=self.SMALL, middle_category=self.middle
        )
        self.products = []

    def add_products(self, n):
        """이미지 2장, 리뷰 2개, 조회수(오늘·어제·5일 전)를 가진 제품 n개를 같은 소분류에 추가한다."""
        today = timezone.now().date()
        for _ in range(n):
            k = len(self.products)
            product = Product.objects.create(
                name=f"{self.WORD}{k}", company="스케일", productType="건강기능식품"
            )
            ProductImage.objects.bulk_create(
                [
                    ProductImage(product=product, url=f"https://cdn.test/s/{k}-{i}.jpg")
                    for i in range(2)
                ]
            )
            Review.objects.bulk_create(
                [
                    Review(user=user, product=product, rate=3 + i, review="스케일")
                    for i, user in enumerate(self.users)
                ]
            )
            ProductDailyView.objects.bulk_create(
                [
                    ProductDailyView(
                        product=product, date=today - timedelta(days=d), views=k + d + 1
                    )
                    for d in (0, 1, 5)
                ]
            )
            CategoryProduct.objects.create(product=product, category=self.small)
            self.products.append(product)

    def add_small_categories(self, n):
        for i in range(n):
            SmallCategory.objects.create(
                category=f"추가소분류{len(self.products)}-{i}",
                middle_category=self.middle,
            )

    def assert_same_count(self, path, params=None, grow=None):
        self.add_products(2)
        before = count_queries(self, path, params)
        (grow or (lambda: self.add_products(4)))()
        after = count_queries(self, path, params)
        self.assertEqual(before, after, f"데이터가 늘자 쿼리 수가 {before} → {after}")

    # --- 작업 단위 1 ---
    def test_product_list(self):
        self.assert_same_count("/products/list/", {"smallCategory": self.SMALL})

    def test_product_search(self):
        self.assert_same_count("/products/search/", {"word": self.WORD})

    def test_product_ranking(self):
        self.assert_same_count(
            "/products/ranking/", {"period": "daily", "category": self.SMALL}
        )

    # --- 작업 단위 2 ---
    def test_product_main(self):
        def grow():
            self.add_products(4)
            self.add_small_categories(2)

        self.assert_same_count("/products/main/", grow=grow)

    # --- 작업 단위 3 ---
    def test_product_category(self):
        def grow():
            big = BigCategory.objects.create(category="추가대분류")
            for i in range(2):
                middle = MiddleCategory.objects.create(
                    category=f"추가중분류{i}", big_category=big
                )
                for j in range(3):
                    SmallCategory.objects.create(
                        category=f"추가소분류{i}-{j}", middle_category=middle
                    )

        self.assert_same_count("/products/category/", grow=grow)

    # --- 작업 단위 6 ---
    def test_product_detail(self):
        """제품이 속한 소분류가 늘어도 그대로인지 (소분류마다 랭킹 쿼리가 나가던 구조)."""
        self.add_products(2)
        target = self.products[0]
        path = f"/products/{target.id}/"
        before = count_queries(self, path)
        for i in range(2):
            small = SmallCategory.objects.create(
                category=f"상세추가소분류{i}", middle_category=self.middle
            )
            CategoryProduct.objects.create(product=target, category=small)
        after = count_queries(self, path)
        self.assertEqual(before, after, f"소분류가 늘자 쿼리 수가 {before} → {after}")


# 리팩토링 전 코드에서 가상 데이터셋(fixtures.py)으로 잰 쿼리 수 (2026-12-07, 3887029)
BEFORE_QUERY_COUNTS = {
    "review_rating_stats": 8,
    "random_products": 6,
    "product_detail": 19,
}


class QueryCountReducedTests(GoldenTestCase):
    """데이터가 늘어도 원래 쿼리 수가 변하지 않는 엔드포인트는 before보다 줄었는지로 판정한다."""

    def assert_reduced(self, name, path, user=None):
        count = count_queries(self, path, user=user)
        self.assertLess(
            count,
            BEFORE_QUERY_COUNTS[name],
            f"{name}: {count}개 (before {BEFORE_QUERY_COUNTS[name]}개)",
        )

    # --- 작업 단위 4 ---
    def test_review_rating_stats(self):
        self.assert_reduced(
            "review_rating_stats", f"/review/product/{fx.P_RICH}/rating/"
        )

    # --- 작업 단위 5 ---
    def test_random_products(self):
        self.assert_reduced(
            "random_products",
            "/review/random-products/",
            user=User.objects.get(id=fx.RANDOM_USER),
        )

    # --- 작업 단위 6 ---
    def test_product_detail(self):
        self.assert_reduced("product_detail", f"/products/{fx.P_RICH}/")


class QueryCountExactTests(GoldenTestCase):
    """리팩토링을 끝낸 엔드포인트의 정확한 쿼리 수를 가상 데이터셋(fixtures.py)에서 고정한다.

    쿼리 수가 바뀌면 실패하고, 실제로 나간 SQL 목록을 보여준다.
    쿼리를 줄였다면 숫자를 낮추고, 늘려야 한다면 이유를 perf/PLAN.md에 남긴 뒤 숫자를 올린다.
    """

    def assert_num_queries(self, expected, path, params=None, user=None):
        if user is not None:
            self.client.force_authenticate(user=user)
        with self.assertNumQueries(expected):
            response = self.client.get(path, params or {})
        self.client.force_authenticate(user=None)
        self.assertEqual(response.status_code, 200, path)

    def test_product_list(self):
        for params in (
            None,
            {"sort": "review_desc"},
            {"smallCategory": fx.SMALL_FAT},
            {"bigCategory": fx.BIG_DIET},
            {"page": 2},
        ):
            with self.subTest(params=params):
                self.assert_num_queries(2, "/products/list/", params)

    def test_product_search(self):
        for params in (
            None,
            {"word": "가르시니아캄보지아"},
            {"tag": fx.TAG},
            {"sort": "review_desc"},
        ):
            with self.subTest(params=params):
                self.assert_num_queries(2, "/products/search/", params)

    def test_product_ranking(self):
        for params in (
            {"period": "daily"},
            {"period": "monthly"},
            {"period": "daily", "category": fx.SMALL_FAT},
        ):
            with self.subTest(params=params):
                self.assert_num_queries(2, "/products/ranking/", params)

    def test_product_main(self):
        self.assert_num_queries(3, "/products/main/")

    def test_product_category(self):
        self.assert_num_queries(3, "/products/category/")

    def test_product_detail(self):
        self.assert_num_queries(11, f"/products/{fx.P_RICH}/")

    def test_product_detail_first_view_today(self):
        # 오늘 조회 기록이 없으면 daily_view를 새로 만든다 (SAVEPOINT · INSERT · RELEASE 3개 추가)
        self.assert_num_queries(14, f"/products/{fx.P_EMPTY}/")

    def test_product_detail_logged_in(self):
        # 로그인하면 내 리뷰 여부 조회 1개 추가
        self.assert_num_queries(
            12, f"/products/{fx.P_RICH}/", user=User.objects.get(id=fx.REVIEWER_A)
        )

    def test_review_rating_stats(self):
        for product_id in (fx.P_RICH, fx.P_EMPTY, fx.P_ROUND):
            with self.subTest(product_id=product_id):
                self.assert_num_queries(2, f"/review/product/{product_id}/rating/")

    def test_random_products(self):
        self.assert_num_queries(
            2, "/review/random-products/", user=User.objects.get(id=fx.RANDOM_USER)
        )
