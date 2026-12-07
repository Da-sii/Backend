"""리팩토링 전후 응답이 같은지 확인하는 정답 비교 테스트 (perf/PLAN.md 3-1)."""

from pathlib import Path

from products.tests import fixtures as fx
from products.tests.test_golden import GoldenTestCase, sort_by_id
from users.models import User

GOLDEN_DIR = Path(__file__).parent / "golden"


class ReviewRatingStatsGoldenTests(GoldenTestCase):
    golden_dir = GOLDEN_DIR

    def test_rich(self):
        self.check("review_rating_stats__rich", f"/review/product/{fx.P_RICH}/rating/")

    def test_no_reviews(self):
        self.check(
            "review_rating_stats__no_reviews", f"/review/product/{fx.P_EMPTY}/rating/"
        )

    def test_rounding(self):
        self.check(
            "review_rating_stats__rounding", f"/review/product/{fx.P_ROUND}/rating/"
        )


class RandomProductsGoldenTests(GoldenTestCase):
    golden_dir = GOLDEN_DIR

    def test_unreviewed_products(self):
        # 리뷰 안 쓴 제품이 정확히 3개라 항상 3개 전부 반환된다 (순서만 랜덤)
        self.check(
            "random_products__unreviewed",
            "/review/random-products/",
            user=User.objects.get(id=fx.RANDOM_USER),
            normalize=sort_by_id("products"),
        )
