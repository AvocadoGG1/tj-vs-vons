from decimal import Decimal
import unittest

from grocery_compare.comparison import build_comparison_rows, format_price, similarity_score
from grocery_compare.models import ProductListing
from grocery_compare.scrapers import blocked_response_message, parse_price, parse_unit_price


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


if __name__ == "__main__":
    unittest.main()
