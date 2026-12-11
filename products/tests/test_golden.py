"""리팩토링 전후 응답이 같은지 확인하는 정답 비교 테스트 (perf/PLAN.md 3-1).

정답 기록: UPDATE_GOLDEN=1 python manage.py test products review
정답 비교: python manage.py test products review
"""

from datetime import timedelta
from pathlib import Path

from django.utils import timezone
from rest_framework.test import APITestCase

from products.models import Product, ProductDailyView
from products.tests import fixtures as fx
from products.tests.support import assert_golden
from users.models import User

GOLDEN_DIR = Path(__file__).parent / "golden"


class GoldenTestCase(APITestCase):
    golden_dir = GOLDEN_DIR

    @classmethod
    def setUpTestData(cls):
        fx.build_dataset()

    def check(self, name, path, params=None, user=None, normalize=None):
        if user is not None:
            self.client.force_authenticate(user=user)
        response = self.client.get(path, params or {})
        self.client.force_authenticate(user=None)
        assert_golden(self, self.golden_dir, name, response, normalize)
        return response


def sort_by_id(key):
    """랜덤 순서로 나오는 목록을 id 순으로 정렬한다."""

    def normalize(body):
        body[key] = sorted(body[key], key=lambda item: item["id"])
        return body

    return normalize


class ProductListGoldenTests(GoldenTestCase):
    def test_default(self):
        self.check("product_list__default", "/products/list/")

    def test_review_desc(self):
        self.check(
            "product_list__review_desc", "/products/list/", {"sort": "review_desc"}
        )

    def test_small_category(self):
        self.check(
            "product_list__small_category",
            "/products/list/",
            {"smallCategory": fx.SMALL_FAT},
        )

    def test_big_category(self):
        self.check(
            "product_list__big_category",
            "/products/list/",
            {"bigCategory": fx.BIG_DIET},
        )

    def test_page_2(self):
        self.check("product_list__page_2", "/products/list/", {"page": 2})


class ProductSearchGoldenTests(GoldenTestCase):
    def test_no_word(self):
        self.check("product_search__no_word", "/products/search/")

    def test_word_ignores_spaces(self):
        self.check(
            "product_search__word_ignores_spaces",
            "/products/search/",
            {"word": "가르시니아캄보지아"},
        )

    def test_tag(self):
        self.check("product_search__tag", "/products/search/", {"tag": fx.TAG})

    def test_review_desc(self):
        self.check(
            "product_search__review_desc", "/products/search/", {"sort": "review_desc"}
        )


class ProductRankingGoldenTests(GoldenTestCase):
    def test_daily(self):
        self.check("product_ranking__daily", "/products/ranking/", {"period": "daily"})

    def test_monthly(self):
        self.check(
            "product_ranking__monthly", "/products/ranking/", {"period": "monthly"}
        )

    def test_category(self):
        self.check(
            "product_ranking__category",
            "/products/ranking/",
            {"period": "daily", "category": fx.SMALL_FAT},
        )


class ProductMainGoldenTests(GoldenTestCase):
    def test_anonymous(self):
        self.check(
            "product_main__anonymous",
            "/products/main/",
            normalize=sort_by_id("randomGuides"),
        )


class ProductCategoryGoldenTests(GoldenTestCase):
    def test_tree(self):
        self.check("product_category__tree", "/products/category/")


class ProductDetailGoldenTests(GoldenTestCase):
    def test_rich(self):
        self.check("product_detail__rich", f"/products/{fx.P_RICH}/")

    def test_empty(self):
        self.check("product_detail__empty", f"/products/{fx.P_EMPTY}/")

    def test_my_review(self):
        self.check(
            "product_detail__my_review",
            f"/products/{fx.P_RICH}/",
            user=User.objects.get(id=fx.REVIEWER_A),
        )


class ProductDetailSideEffectTests(GoldenTestCase):
    """상세 조회는 조회수를 1 올리고 오늘 daily_view를 기록해야 한다."""

    def today_views(self, product_id):
        row = ProductDailyView.objects.filter(
            product_id=product_id, date=timezone.now().date()
        ).first()
        return row.views if row else None

    def test_existing_daily_row_is_incremented(self):
        before = Product.objects.get(id=fx.P_RICH).viewCount
        self.client.get(f"/products/{fx.P_RICH}/")
        self.assertEqual(Product.objects.get(id=fx.P_RICH).viewCount, before + 1)
        self.assertEqual(self.today_views(fx.P_RICH), 6)  # 기존 5 + 1

    def test_missing_daily_row_is_created(self):
        self.assertIsNone(self.today_views(fx.P_EMPTY))
        self.client.get(f"/products/{fx.P_EMPTY}/")
        self.assertEqual(Product.objects.get(id=fx.P_EMPTY).viewCount, 1)
        self.assertEqual(self.today_views(fx.P_EMPTY), 1)
        # 다른 날짜 행은 건드리지 않는다
        yesterday = timezone.now().date() - timedelta(days=1)
        self.assertEqual(
            ProductDailyView.objects.get(product_id=fx.P_RICH, date=yesterday).views, 10
        )
