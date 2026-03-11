import unittest
from unittest.mock import patch

from grocery_compare.app import app
from grocery_compare.models import StoreSearchResult


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_homepage_renders(self):
        response = self.client.get("/")
        body = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Search once. See both carts.", body)

    def test_short_queries_show_validation_error(self):
        response = self.client.get("/?q=a")
        body = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Enter at least 2 characters", body)

    def test_results_page_renders_store_counts(self):
        fake_results = {
            "Trader Joe's": StoreSearchResult(
                store="Trader Joe's",
                query="milk",
                listings=[],
                search_url="https://www.traderjoes.com/home/search?q=milk",
            ),
            "Vons": StoreSearchResult(
                store="Vons",
                query="milk",
                listings=[],
                search_url="https://www.vons.com/shop/search-results.html?q=milk",
            ),
        }
        with patch("grocery_compare.app.run_store_searches", return_value=fake_results):
            response = self.client.get("/?q=milk")

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("0 matches", body)
        self.assertIn("Open Trader Joe&#39;s search", body)
        self.assertIn("No results yet for", body)


if __name__ == "__main__":
    unittest.main()
