from decimal import Decimal
import os
import tempfile
import unittest
from unittest.mock import patch

from grocery_compare.comparison import build_comparison_rows, format_price, similarity_score
from grocery_compare.models import ProductListing
from grocery_compare.scrapers import (
    BaseStoreScraper,
    TraderJoesScraper,
    VonsScraper,
    blocked_response_message,
    normalize_display_unit,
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

    def test_build_comparison_rows_sorts_matched_rows_by_cheapest_price(self):
        trader_joes = [
            ProductListing(
                store="Trader Joe's",
                name="Whole Milk",
                price=Decimal("4.49"),
                unit_price="$0.07 / fl oz",
                url="https://example.com/tj-whole",
            ),
            ProductListing(
                store="Trader Joe's",
                name="Reduced Fat Milk",
                price=Decimal("3.19"),
                unit_price="$0.05 / fl oz",
                url="https://example.com/tj-reduced",
            ),
        ]
        vons = [
            ProductListing(
                store="Vons",
                name="Reduced Fat Milk Half Gallon",
                price=Decimal("3.29"),
                unit_price="$0.05 / fl oz",
                url="https://example.com/vons-reduced",
            ),
            ProductListing(
                store="Vons",
                name="Whole Milk Gallon",
                price=Decimal("4.79"),
                unit_price="$0.04 / fl oz",
                url="https://example.com/vons-whole",
            ),
        ]

        rows = build_comparison_rows(trader_joes, vons, query="milk")

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].trader_joes.name, "Reduced Fat Milk")
        self.assertEqual(rows[0].vons.name, "Reduced Fat Milk Half Gallon")
        self.assertEqual(rows[1].trader_joes.name, "Whole Milk")

    def test_build_comparison_rows_does_not_match_candy_to_dairy_milk(self):
        trader_joes = [
            ProductListing(
                store="Trader Joe's",
                name="Milk Chocolate Bunny Bar",
                price=Decimal("4.49"),
                unit_price="$4.49 /3 Oz",
                url="https://example.com/tj-bunny",
            )
        ]
        vons = [
            ProductListing(
                store="Vons",
                name="Lucerne Milk - Half Gallon",
                price=Decimal("3.19"),
                unit_price="$0.05 / fl oz",
                url="https://example.com/vons-milk",
            )
        ]

        rows = build_comparison_rows(trader_joes, vons, query="milk")

        self.assertEqual(len(rows), 2)
        self.assertFalse(any(row.trader_joes and row.vons for row in rows))

    def test_format_price_and_parsers_handle_missing_values(self):
        self.assertEqual(format_price(None), "Price unavailable")
        self.assertEqual(parse_price("$3.49"), Decimal("3.49"))
        self.assertEqual(parse_unit_price("Now only $0.29 / oz"), "$0.29 / oz")
        self.assertEqual(normalize_display_unit("FL.OZ", "HG"), "fl oz")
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

    def test_vons_api_prefers_unit_quantity_over_internal_unit_code(self):
        scraper = VonsScraper()

        listing = scraper.build_listing_from_api_doc(
            {
                "name": "Lucerne Fat Free Milk - Half Gallon",
                "pid": "136010014",
                "price": "3.19",
                "pricePer": "0.05",
                "unitOfMeasure": "HG",
                "unitQuantity": "FL.OZ",
            }
        )

        self.assertIsNotNone(listing)
        self.assertEqual(listing.unit_price, "$0.05 / fl oz")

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

    def test_trader_joes_auto_retries_blocked_fetch_with_selenium_profile(self):
        scraper = TraderJoesScraper()
        blocked_html = "<html><title>Access Denied</title></html>"

        with patch.dict(os.environ, {}, clear=True):
            with patch.object(BaseStoreScraper, "fetch_html", return_value=blocked_html) as base_fetch:
                with patch.object(
                    TraderJoesScraper,
                    "should_auto_retry_with_profile",
                    return_value=True,
                ):
                    with patch.object(
                        TraderJoesScraper,
                        "fetch_html_with_selenium_profile",
                        return_value="<html>selenium</html>",
                    ) as selenium_fetch:
                        html = scraper.fetch_html("https://www.traderjoes.com/home/search?q=beef")

        self.assertEqual(html, "<html>selenium</html>")
        base_fetch.assert_called_once()
        selenium_fetch.assert_called_once()

    def test_trader_joes_auto_retry_is_off_unless_enabled(self):
        scraper = TraderJoesScraper()
        with (
            patch("grocery_compare.scrapers.webdriver", object()),
            patch.object(scraper, "resolve_browser_profile", return_value=("chrome", "profile-dir")),
        ):
            with patch.dict("os.environ"):
                os.environ.pop("TJ_AUTO_SELENIUM_PROFILE", None)
                self.assertFalse(scraper.should_auto_retry_with_profile())
            with patch.dict("os.environ", {"TJ_AUTO_SELENIUM_PROFILE": "1"}):
                self.assertTrue(scraper.should_auto_retry_with_profile())

    def test_trader_joes_search_reports_auto_retry_failure(self):
        scraper = TraderJoesScraper()
        blocked_html = "<html><title>Access Denied</title></html>"

        with patch.dict(os.environ, {}, clear=True):
            with patch.object(BaseStoreScraper, "fetch_html", return_value=blocked_html):
                with patch.object(
                    TraderJoesScraper,
                    "should_auto_retry_with_profile",
                    return_value=True,
                ):
                    with patch.object(
                        TraderJoesScraper,
                        "fetch_html_with_selenium_profile",
                        side_effect=RuntimeError("profile in use"),
                    ):
                        result = scraper.search("beef")

        self.assertEqual(result.store, "Trader Joe's")
        self.assertEqual(result.listings, [])
        self.assertIsNotNone(result.error)
        self.assertIn("automatic browser-profile retry was attempted but failed", result.error)
        self.assertIn("profile in use", result.error)

    def test_trader_joes_prefers_installed_edge_when_chrome_binary_missing(self):
        scraper = TraderJoesScraper()

        with patch.dict(os.environ, {}, clear=True):
            with patch("os.path.isdir", return_value=True):
                with patch.object(
                    TraderJoesScraper,
                    "browser_binary_path",
                    side_effect=lambda browser: None if browser == "chrome" else "C:\\Edge\\msedge.exe",
                ):
                    browser_name, user_data_dir = scraper.resolve_browser_profile()

        self.assertEqual(browser_name, "edge")
        self.assertIn("Edge", user_data_dir)

    def test_trader_joes_extracts_only_product_detail_links(self):
        scraper = TraderJoesScraper()
        html = """
        <html>
          <body>
            <a href="/home/products/category/dairy-and-eggs-44">Category</a>
            <a href="/home/products/pdp/organic-milk-a2a2-080971">
              <h3>Organic Milk A2A2</h3>
              <span>$4.99</span>
            </a>
          </body>
        </html>
        """

        from bs4 import BeautifulSoup

        listings = scraper.extract_from_cards(BeautifulSoup(html, "html.parser"))

        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0].name, "Organic Milk A2A2")
        self.assertEqual(listings[0].url, "https://www.traderjoes.com/home/products/pdp/organic-milk-a2a2-080971")

    def test_trader_joes_formats_locked_profile_errors_cleanly(self):
        scraper = TraderJoesScraper()

        message = scraper.format_auto_retry_error(
            RuntimeError(
                "[('source', 'dest', '[Errno 13] Permission denied')]"
            )
        )

        self.assertIn("could not read some locked browser files", message)

    def test_prepare_selenium_profile_uses_temp_copy_when_browser_running(self):
        scraper = TraderJoesScraper()

        with patch.object(TraderJoesScraper, "browser_process_running", return_value=True):
            with patch.object(
                TraderJoesScraper,
                "create_temp_browser_profile",
                return_value="C:\\temp-profile",
            ) as temp_copy:
                active_user_data_dir, active_profile_dir, temp_root = scraper.prepare_selenium_profile(
                    "edge",
                    "C:\\Users\\andre\\AppData\\Local\\Microsoft\\Edge\\User Data",
                    "Default",
                )

        self.assertEqual(active_user_data_dir, "C:\\temp-profile")
        self.assertEqual(active_profile_dir, "Default")
        self.assertEqual(temp_root, "C:\\temp-profile")
        temp_copy.assert_called_once()

    def test_create_temp_browser_profile_copies_profile_and_local_state(self):
        scraper = TraderJoesScraper()

        with tempfile.TemporaryDirectory() as user_data_dir:
            profile_dir = os.path.join(user_data_dir, "Default")
            os.makedirs(profile_dir)
            with open(os.path.join(user_data_dir, "Local State"), "w", encoding="utf-8") as handle:
                handle.write("state")
            with open(os.path.join(profile_dir, "Cookies"), "w", encoding="utf-8") as handle:
                handle.write("cookie-data")

            temp_root = scraper.create_temp_browser_profile(user_data_dir, "Default")
            try:
                self.assertTrue(os.path.isfile(os.path.join(temp_root, "Local State")))
                self.assertTrue(os.path.isfile(os.path.join(temp_root, "Default", "Cookies")))
            finally:
                scraper.cleanup_temp_browser_profile(temp_root)

    def test_copy_browser_profile_tree_skips_locked_files(self):
        scraper = TraderJoesScraper()

        with tempfile.TemporaryDirectory() as source_root:
            with tempfile.TemporaryDirectory() as destination_root:
                os.makedirs(os.path.join(source_root, "Default", "Network"), exist_ok=True)
                os.makedirs(os.path.join(source_root, "Default", "Sessions"), exist_ok=True)

                cookies_path = os.path.join(source_root, "Default", "Network", "Cookies")
                with open(cookies_path, "w", encoding="utf-8") as handle:
                    handle.write("cookie-data")

                copied_path = os.path.join(source_root, "Default", "Preferences")
                with open(copied_path, "w", encoding="utf-8") as handle:
                    handle.write("prefs")

                original_copy2 = __import__("shutil").copy2

                def flaky_copy2(source, destination, *args, **kwargs):
                    if source == cookies_path:
                        raise PermissionError("locked")
                    return original_copy2(source, destination, *args, **kwargs)

                with patch("shutil.copy2", side_effect=flaky_copy2):
                    scraper.copy_browser_profile_tree(
                        os.path.join(source_root, "Default"),
                        os.path.join(destination_root, "Default"),
                    )

                self.assertTrue(
                    os.path.isfile(os.path.join(destination_root, "Default", "Preferences"))
                )
                self.assertFalse(
                    os.path.exists(os.path.join(destination_root, "Default", "Network", "Cookies"))
                )
                self.assertFalse(
                    os.path.exists(os.path.join(destination_root, "Default", "Sessions"))
                )


if __name__ == "__main__":
    unittest.main()
