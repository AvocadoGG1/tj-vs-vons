from decimal import Decimal
import os
import unittest
from unittest.mock import patch

from grocery_compare.comparison import build_comparison_rows, format_price, similarity_score
from grocery_compare.models import ProductListing
from grocery_compare.scrapers import (
    BaseStoreScraper,
    TraderJoesScraper,
    VonsScraper,
    blocked_response_message,
    parse_price,
    parse_unit_price,
)


class ComparisonTests(unittest.TestCase):
    def test_similarity_score_prefers_related_names(self):
        close_match = similarity_score("Organic Greek Yogurt", "Greek Yogurt Organic")
        distant_match = similarity_score("Organic Greek Yogurt", "Sparkling Water")
        self.assertGreater(close_match, distant_match)
        self.assertGreater(close_match, 0.45)

    def test_build_comparison_rows_keeps_unmatched_items(self):
        trader_joes = [
            ProductListing(
                store="Trader Joe's",
                name="Organic Greek Yogurt",
                price=Decimal("4.99"),
                unit_price="$0.31 / oz",
                url="https://example.com/tj-yogurt",
            )
        ]
        vons = [
            ProductListing(
                store="Vons",
                name="Greek Yogurt",
                price=Decimal("5.49"),
                unit_price="$0.34 / oz",
                url="https://example.com/vons-yogurt",
            ),
            ProductListing(
                store="Vons",
                name="Sparkling Water",
                price=Decimal("3.99"),
                unit_price="$0.17 / oz",
                url="https://example.com/vons-water",
            ),
        ]

        rows = build_comparison_rows(trader_joes, vons)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].cheaper_store, "Trader Joe's")
        self.assertIsNotNone(rows[0].trader_joes)
        self.assertIsNotNone(rows[0].vons)
        self.assertIsNone(rows[1].trader_joes)
        self.assertEqual(rows[1].vons.name, "Sparkling Water")

    def test_format_price_and_parsers_handle_missing_values(self):
        self.assertEqual(format_price(None), "Price unavailable")
        self.assertEqual(parse_price("$3.49"), Decimal("3.49"))
        self.assertEqual(parse_unit_price("Now only $0.29 / oz"), "$0.29 / oz")
        self.assertIsNone(parse_price(""))

    def test_blocked_response_message_detects_bot_walls(self):
        error = blocked_response_message("Trader Joe's", "<title>Access Denied</title>")
        self.assertIsNotNone(error)
        self.assertIn("blocked the automated request", error)

    def test_vons_api_docs_map_to_product_listing(self):
        scraper = VonsScraper()

        listing = scraper.build_listing_from_api_doc(
            {
                "name": "Chobani Non-Fat Plain Greek Yogurt - 32 Oz",
                "pid": "960038589",
                "price": "6.99",
                "pricePer": "0.22",
                "unitOfMeasure": "Oz",
            }
        )

        self.assertIsNotNone(listing)
        self.assertEqual(listing.name, "Chobani Non-Fat Plain Greek Yogurt - 32 Oz")
        self.assertEqual(listing.price, Decimal("6.99"))
        self.assertEqual(listing.unit_price, "$0.22 / oz")
        self.assertEqual(
            listing.url,
            "https://www.vons.com/shop/product-details.960038589.html",
        )

    def test_trader_joes_uses_selenium_when_profile_mode_enabled(self):
        scraper = TraderJoesScraper()

        with patch.dict(os.environ, {"TJ_USE_SELENIUM_PROFILE": "1"}, clear=False):
            with patch.object(
                TraderJoesScraper,
                "fetch_html_with_selenium_profile",
                return_value="<html>selenium</html>",
            ) as selenium_fetch:
                with patch.object(BaseStoreScraper, "fetch_html") as base_fetch:
                    html = scraper.fetch_html("https://www.traderjoes.com/home/search?q=beef")

        self.assertEqual(html, "<html>selenium</html>")
        selenium_fetch.assert_called_once()
        base_fetch.assert_not_called()

    def test_trader_joes_uses_default_fetch_without_profile_mode(self):
        scraper = TraderJoesScraper()

        with patch.dict(os.environ, {}, clear=True):
            with patch.object(BaseStoreScraper, "fetch_html", return_value="<html>default</html>") as base_fetch:
                with patch.object(
                    TraderJoesScraper,
                    "fetch_html_with_selenium_profile",
                    return_value="<html>selenium</html>",
                ) as selenium_fetch:
                    html = scraper.fetch_html("https://www.traderjoes.com/home/search?q=beef")

        self.assertEqual(html, "<html>default</html>")
        base_fetch.assert_called_once()
        selenium_fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
