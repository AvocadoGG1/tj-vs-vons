from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from json import JSONDecodeError
from typing import Any
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup, Tag

from grocery_compare.models import ProductListing, StoreSearchResult

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - exercised in real runtime only
    PlaywrightTimeoutError = RuntimeError
    sync_playwright = None

MONEY_PATTERN = re.compile(r"\$\s*(\d+(?:\.\d{1,2})?)")
UNIT_PRICE_PATTERN = re.compile(
    r"(\$\s*\d+(?:\.\d{1,2})?\s*(?:/|per)\s*[a-z0-9.\s]+)",
    re.IGNORECASE,
)
BLOCKED_MARKERS = (
    "Access Denied",
    "Request unsuccessful. Incapsula",
    "_Incapsula_Resource",
    "Please solve the challenge below to continue",
)
IGNORED_CARD_LINES = {
    "Sign in to add",
    "Your Price",
    "Original Price",
    "Earn 4X Points*",
    "Earn 4X Points",
}
STEALTH_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
"""


def parse_price(value: str | int | float | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(value))

    match = MONEY_PATTERN.search(value)
    if not match:
        stripped = str(value).strip()
        if not stripped:
            return None
        candidate = stripped
    else:
        candidate = match.group(1)

    try:
        return Decimal(candidate)
    except (InvalidOperation, ValueError):
        return None


def parse_unit_price(value: str | None) -> str | None:
    if not value:
        return None
    match = UNIT_PRICE_PATTERN.search(value)
    if match:
        return " ".join(match.group(1).split())
    return None


def first_text(tag: Tag | None, selectors: list[str]) -> str:
    if tag is None:
        return ""
    for selector in selectors:
        match = tag.select_one(selector)
        if match:
            text = match.get_text(" ", strip=True)
            if text:
                return text
    return tag.get_text(" ", strip=True)


def walk_json(value: Any):
    if isinstance(value, dict):
        yield value
        for nested_value in value.values():
            yield from walk_json(nested_value)
    elif isinstance(value, list):
        for item in value:
            yield from walk_json(item)


def blocked_response_message(store_name: str, html: str) -> str | None:
    for marker in BLOCKED_MARKERS:
        if marker in html:
            return (
                f"{store_name} blocked the automated request from this environment. "
                "Try opening the store search page directly from the link below."
            )
    return None


class BaseStoreScraper:
    store_name = ""
    base_url = ""
    search_url_template = ""
    product_href_fragment = ""
    max_results = 8

    def search(self, query: str) -> StoreSearchResult:
        search_url = self.search_url_template.format(query=quote_plus(query))
        try:
            html = self.fetch_html(search_url)
            blocked_error = blocked_response_message(self.store_name, html)
            if blocked_error:
                return StoreSearchResult(
                    store=self.store_name,
                    query=query,
                    listings=[],
                    search_url=search_url,
                    error=blocked_error,
                )

            soup = BeautifulSoup(html, "html.parser")
            listings = self.extract_listings(soup)
            if listings:
                return StoreSearchResult(
                    store=self.store_name,
                    query=query,
                    listings=listings[: self.max_results],
                    search_url=search_url,
                )

            fallback_listings = self.search_fallback(query)
            fallback_error = None
            if not fallback_listings:
                fallback_error = (
                    f"{self.store_name} loaded but did not expose parsable product results. "
                    "The site may have changed or may be suppressing automated search results."
                )

            return StoreSearchResult(
                store=self.store_name,
                query=query,
                listings=fallback_listings[: self.max_results],
                search_url=search_url,
                error=fallback_error,
            )
        except Exception as exc:  # pragma: no cover - depends on network/runtime
            return StoreSearchResult(
                store=self.store_name,
                query=query,
                listings=[],
                search_url=search_url,
                error=str(exc),
            )

    def search_fallback(self, query: str) -> list[ProductListing]:
        return []

    def fetch_html(self, url: str) -> str:
        if sync_playwright is not None:
            try:
                return self.fetch_html_with_playwright(url)
            except PlaywrightTimeoutError:
                pass
            except Exception:
                pass
        return self.fetch_html_with_requests(url)

    def fetch_html_with_requests(self, url: str) -> str:
        response = requests.get(
            url,
            timeout=20,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/134.0 Safari/537.36"
                )
            },
        )
        response.raise_for_status()
        return response.text

    def fetch_html_with_playwright(self, url: str) -> str:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
                ),
                locale="en-US",
                viewport={"width": 1366, "height": 768},
            )
            context.add_init_script(STEALTH_SCRIPT)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=25_000)
            page.wait_for_timeout(3000)
            self.dismiss_common_banners(page)
            page.wait_for_timeout(2000)
            self.dismiss_common_banners(page)
            try:
                page.wait_for_load_state("networkidle", timeout=5_000)
            except PlaywrightTimeoutError:
                pass
            html = page.content()
            context.close()
            browser.close()
            return html

    def dismiss_common_banners(self, page) -> None:
        for label in ("Necessary Only", "Continue", "Accept", "Allow all", "I agree", "Got it"):
            try:
                button = page.get_by_role("button", name=re.compile(label, re.IGNORECASE))
                if button.count():
                    button.first.click(timeout=1500)
                    page.wait_for_timeout(600)
                    continue
            except Exception:
                pass

            try:
                button = page.locator(f"button:has-text('{label}')")
                if button.count():
                    button.first.click(timeout=1500)
                    page.wait_for_timeout(600)
            except Exception:
                continue

    def extract_listings(self, soup: BeautifulSoup) -> list[ProductListing]:
        by_url: dict[str, ProductListing] = {}

        for listing in self.extract_from_ld_json(soup):
            by_url.setdefault(listing.url, listing)

        for listing in self.extract_from_cards(soup):
            by_url.setdefault(listing.url, listing)

        return list(by_url.values())

    def extract_from_ld_json(self, soup: BeautifulSoup) -> list[ProductListing]:
        listings: list[ProductListing] = []
        for script in soup.select('script[type="application/ld+json"]'):
            raw_text = script.string or script.get_text(strip=True)
            if not raw_text:
                continue
            try:
                parsed = json.loads(raw_text)
            except JSONDecodeError:
                continue

            for item in walk_json(parsed):
                if item.get("@type") != "Product":
                    continue
                listing = self.build_listing_from_json(item)
                if listing:
                    listings.append(listing)
        return listings

    def build_listing_from_json(self, item: dict[str, Any]) -> ProductListing | None:
        name = str(item.get("name") or "").strip()
        url = str(item.get("url") or "").strip()
        offers = item.get("offers")
        if isinstance(offers, list):
            offers = offers[0] if offers else {}
        offers = offers if isinstance(offers, dict) else {}

        price = parse_price(offers.get("price") or offers.get("lowPrice"))
        unit_price = parse_unit_price(json.dumps(offers))
        if not name or not url:
            return None

        return ProductListing(
            store=self.store_name,
            name=name,
            price=price,
            unit_price=unit_price,
            url=urljoin(self.base_url, url),
        )

    def extract_from_cards(self, soup: BeautifulSoup) -> list[ProductListing]:
        listings: list[ProductListing] = []
        seen_urls: set[str] = set()

        for anchor in soup.select(f'a[href*="{self.product_href_fragment}"]'):
            href = anchor.get("href")
            if not href:
                continue
            url = urljoin(self.base_url, href)
            if url in seen_urls:
                continue

            card = self.find_card(anchor)
            raw_text = card.get_text(" ", strip=True)
            name = self.extract_name(anchor, card)
            if not name:
                continue

            listing = ProductListing(
                store=self.store_name,
                name=name,
                price=parse_price(raw_text),
                unit_price=parse_unit_price(raw_text),
                url=url,
            )
            listings.append(listing)
            seen_urls.add(url)

        return listings

    def find_card(self, anchor: Tag) -> Tag:
        card = anchor
        for _ in range(4):
            parent = card.parent
            if not isinstance(parent, Tag):
                break
            parent_text = parent.get_text(" ", strip=True)
            if "$" in parent_text and len(parent_text) > len(anchor.get_text(" ", strip=True)):
                return parent
            card = parent
        return card

    def extract_name(self, anchor: Tag, card: Tag) -> str:
        selectors = [
            "[data-testid*='name']",
            "[class*='name']",
            "[class*='title']",
            "h1",
            "h2",
            "h3",
            "h4",
        ]
        aria_label = anchor.get("aria-label")
        if aria_label:
            return aria_label.strip()
        text = first_text(card, selectors)
        return text.strip()


class TraderJoesScraper(BaseStoreScraper):
    store_name = "Trader Joe's"
    base_url = "https://www.traderjoes.com"
    search_url_template = "https://www.traderjoes.com/home/search?q={query}"
    product_href_fragment = "/home/products/"


class VonsScraper(BaseStoreScraper):
    store_name = "Vons"
    base_url = "https://www.vons.com"
    search_url_template = "https://www.vons.com/shop/search-results.html?q={query}"
    product_href_fragment = "/shop/product-details."

    def search_fallback(self, query: str) -> list[ProductListing]:
        if sync_playwright is None:
            return []

        query_tokens = {token for token in re.findall(r"[a-z0-9]+", query.lower()) if len(token) > 1}
        if not query_tokens:
            return []

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
                ),
                locale="en-US",
                viewport={"width": 1366, "height": 768},
            )
            context.add_init_script(STEALTH_SCRIPT)
            page = context.new_page()
            page.goto(self.base_url, wait_until="domcontentloaded", timeout=25_000)
            page.wait_for_timeout(3000)
            self.dismiss_common_banners(page)
            page.wait_for_timeout(2500)
            self.dismiss_common_banners(page)
            cards = page.eval_on_selector_all(
                'a[href*="/shop/product-details."]',
                """
                (elements) => elements.map((element) => {
                  const card = element.closest('article, li, div');
                  const text = (card?.innerText || element.innerText || '').trim();
                  return { href: element.href, text };
                })
                """,
            )
            browser.close()

        seen_urls: set[str] = set()
        listings: list[ProductListing] = []
        for card in cards:
            url = card.get("href") or ""
            text = card.get("text") or ""
            if not url or url in seen_urls:
                continue

            listing = self._listing_from_homepage_card(text, url)
            if not listing:
                continue

            name_tokens = set(re.findall(r"[a-z0-9]+", listing.name.lower()))
            overlap = len(query_tokens & name_tokens)
            if overlap == 0:
                continue

            listings.append(listing)
            seen_urls.add(url)

        listings.sort(
            key=lambda item: (
                -len(query_tokens & set(re.findall(r"[a-z0-9]+", item.name.lower()))),
                item.price is None,
                item.name,
            )
        )
        return listings

    def _listing_from_homepage_card(self, raw_text: str, url: str) -> ProductListing | None:
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
        if not lines:
            return None

        name = ""
        for line in reversed(lines):
            if line in IGNORED_CARD_LINES:
                continue
            if line.lower() == "approx.":
                continue
            if MONEY_PATTERN.search(line):
                continue
            name = line
            break

        if not name:
            return None

        unit_price = None
        for line in lines:
            if "/" in line and MONEY_PATTERN.search(line):
                unit_price = line
                break

        return ProductListing(
            store=self.store_name,
            name=name,
            price=parse_price(raw_text),
            unit_price=unit_price,
            url=url,
        )
