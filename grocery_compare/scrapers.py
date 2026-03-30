from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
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

try:
    from selenium import webdriver
    from selenium.common.exceptions import SessionNotCreatedException
    from selenium.common.exceptions import TimeoutException as SeleniumTimeoutException
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
except ImportError:  # pragma: no cover - exercised in real runtime only
    webdriver = None
    SessionNotCreatedException = RuntimeError
    SeleniumTimeoutException = RuntimeError
    By = None
    WebDriverWait = None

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


VONS_API_HEADERS = {
    "ocp-apim-subscription-key": "e914eec9448c4d5eb672debf5011cf8f",
    "accept": "application/json",
}


def parse_price(value: str | int | float | Decimal | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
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


def format_unit_price_value(price_per: Any, unit: str | None) -> str | None:
    amount = parse_price(price_per)
    if amount is None:
        return None
    if not unit:
        return f"${amount:.2f}"
    normalized_unit = unit.lower()
    return f"${amount:.2f} / {normalized_unit}"


def normalize_display_unit(*units: Any) -> str | None:
    unit_aliases = {
        "fl.oz": "fl oz",
        "floz": "fl oz",
        "oz": "oz",
        "lb": "lb",
        "ct": "ct",
        "ea": "ea",
        "gal": "gal",
        "ga": "gal",
        "qt": "qt",
        "pt": "pt",
        "l": "l",
        "ml": "ml",
        "g": "g",
        "kg": "kg",
        "hg": "hg",
    }

    for raw_unit in units:
        if raw_unit is None:
            continue
        text = str(raw_unit).strip()
        if not text:
            continue
        collapsed = text.lower().replace(" ", "").replace(".", "")
        if collapsed == "floz":
            return "fl oz"
        alias = unit_aliases.get(collapsed)
        if alias:
            return alias
        return text.lower().replace(".", " ")
    return None


def env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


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
    product_href_fragment = "/home/products/pdp/"

    def search(self, query: str) -> StoreSearchResult:
        self.last_auto_retry_error = None
        result = super().search(query)
        if result.error and self.last_auto_retry_error:
            result.error = (
                "Trader Joe's blocked the automated request from this environment. "
                "An automatic browser-profile retry was attempted but failed. "
                f"{self.last_auto_retry_error} "
                "Close Chrome or Edge and try again, or open the store search directly from the link below."
            )
        return result

    def fetch_html(self, url: str) -> str:
        if self.should_use_selenium_profile():
            return self.fetch_html_with_selenium_profile(url)

        html = super().fetch_html(url)
        if blocked_response_message(self.store_name, html) and self.should_auto_retry_with_profile():
            try:
                return self.fetch_html_with_selenium_profile(url)
            except Exception as exc:
                self.last_auto_retry_error = self.format_auto_retry_error(exc)
        return html

    def should_use_selenium_profile(self) -> bool:
        if env_flag("TJ_USE_SELENIUM_PROFILE"):
            return True
        return bool(os.getenv("TJ_USER_DATA_DIR"))

    def should_auto_retry_with_profile(self) -> bool:
        if not env_flag("TJ_AUTO_SELENIUM_PROFILE", default=True):
            return False
        if webdriver is None:
            return False
        browser_name, user_data_dir = self.resolve_browser_profile()
        return bool(browser_name and user_data_dir)

    def browser_binary_path(self, browser_name: str) -> str | None:
        configured_binary = os.getenv("TJ_BROWSER_BINARY")
        if configured_binary:
            return configured_binary if os.path.exists(configured_binary) else None

        if browser_name == "edge":
            candidates = [
                os.path.join("C:\\", "Program Files (x86)", "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join("C:\\", "Program Files", "Microsoft", "Edge", "Application", "msedge.exe"),
            ]
        else:
            candidates = [
                os.path.join("C:\\", "Program Files", "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join("C:\\", "Program Files (x86)", "Google", "Chrome", "Application", "chrome.exe"),
            ]

        for candidate in candidates:
            if os.path.exists(candidate):
                return candidate
        return None

    def resolve_browser_profile(self) -> tuple[str, str | None]:
        browser_name = os.getenv("TJ_BROWSER", "").strip().lower()
        user_data_dir = os.getenv("TJ_USER_DATA_DIR")
        local_appdata = os.getenv("LOCALAPPDATA", "")

        if user_data_dir and not browser_name:
            browser_name = "edge" if "Edge" in user_data_dir else "chrome"

        candidates: list[tuple[str, str | None]]
        if browser_name == "edge":
            candidates = [("edge", user_data_dir or os.path.join(local_appdata, "Microsoft", "Edge", "User Data"))]
        elif browser_name == "chrome":
            candidates = [("chrome", user_data_dir or os.path.join(local_appdata, "Google", "Chrome", "User Data"))]
        else:
            candidates = [
                ("chrome", user_data_dir or os.path.join(local_appdata, "Google", "Chrome", "User Data")),
                ("edge", user_data_dir or os.path.join(local_appdata, "Microsoft", "Edge", "User Data")),
            ]

        for candidate_browser, candidate_dir in candidates:
            if (
                candidate_dir
                and os.path.isdir(candidate_dir)
                and self.browser_binary_path(candidate_browser)
            ):
                return candidate_browser, candidate_dir
        return browser_name or "", user_data_dir

    def format_auto_retry_error(self, exc: Exception) -> str:
        message = str(exc).strip()
        if not message:
            return "The browser-profile retry did not complete."
        if "Permission denied" in message or message.startswith("[("):
            return (
                "The automatic browser-profile retry could not read some locked browser files "
                "from your live profile."
            )
        first_line = message.splitlines()[0].strip()
        first_line = first_line.split("Stacktrace:")[0].strip()
        if not first_line:
            return "The browser-profile retry did not complete."
        return first_line

    def browser_process_running(self, browser_name: str) -> bool:
        process_name = "msedge.exe" if browser_name == "edge" else "chrome.exe"
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {process_name}"],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
        except Exception:
            return False

        return process_name.lower() in (result.stdout or "").lower()

    def prepare_selenium_profile(
        self,
        browser_name: str,
        user_data_dir: str,
        profile_dir: str,
    ) -> tuple[str, str, str | None]:
        if not env_flag("TJ_COPY_BROWSER_PROFILE", default=True):
            return user_data_dir, profile_dir, None
        if not self.browser_process_running(browser_name):
            return user_data_dir, profile_dir, None

        temp_profile_root = self.create_temp_browser_profile(user_data_dir, profile_dir)
        return temp_profile_root, profile_dir, temp_profile_root

    def create_temp_browser_profile(self, user_data_dir: str, profile_dir: str) -> str:
        source_profile_dir = os.path.join(user_data_dir, profile_dir)
        if not os.path.isdir(source_profile_dir):
            raise RuntimeError(
                f"The configured browser profile folder was not found: {source_profile_dir}"
            )

        temp_root = tempfile.mkdtemp(prefix="tj-browser-profile-")
        local_state = os.path.join(user_data_dir, "Local State")
        if os.path.isfile(local_state):
            try:
                shutil.copy2(local_state, os.path.join(temp_root, "Local State"))
            except (PermissionError, OSError):
                pass

        self.copy_browser_profile_tree(
            source_profile_dir,
            os.path.join(temp_root, profile_dir),
        )
        return temp_root

    def copy_browser_profile_tree(self, source_profile_dir: str, destination_profile_dir: str) -> None:
        ignored_dir_names = {
            "Cache",
            "Code Cache",
            "GPUCache",
            "DawnCache",
            "DawnGraphiteCache",
            "DawnWebGPUCache",
            "GrShaderCache",
            "ShaderCache",
            "Service Worker",
            "blob_storage",
            "Crashpad",
            "Sessions",
        }
        ignored_file_names = {
            "LOCK",
            "LOCKFILE",
        }

        for current_root, dir_names, file_names in os.walk(source_profile_dir):
            dir_names[:] = [name for name in dir_names if name not in ignored_dir_names]
            relative_root = os.path.relpath(current_root, source_profile_dir)
            destination_root = (
                destination_profile_dir
                if relative_root == "."
                else os.path.join(destination_profile_dir, relative_root)
            )
            os.makedirs(destination_root, exist_ok=True)

            for file_name in file_names:
                if file_name in ignored_file_names or file_name.endswith("-journal"):
                    continue

                source_file = os.path.join(current_root, file_name)
                destination_file = os.path.join(destination_root, file_name)
                try:
                    shutil.copy2(source_file, destination_file)
                except (PermissionError, OSError):
                    continue

    def cleanup_temp_browser_profile(self, temp_profile_root: str | None) -> None:
        if not temp_profile_root:
            return
        shutil.rmtree(temp_profile_root, ignore_errors=True)

    def fetch_html_with_selenium_profile(self, url: str) -> str:
        if webdriver is None:
            raise RuntimeError(
                "Trader Joe's Selenium mode is enabled, but selenium is not installed. "
                "Run `pip install -r requirements.txt` first."
            )

        driver, temp_profile_root = self.build_selenium_driver()
        try:
            driver.get(url)
            time.sleep(self.selenium_initial_wait_seconds())
            self.dismiss_common_banners_selenium(driver)

            manual_wait_seconds = self.selenium_manual_wait_seconds()
            if manual_wait_seconds > 0:
                time.sleep(manual_wait_seconds)

            self.dismiss_common_banners_selenium(driver)
            self.wait_for_tj_page(driver)
            return driver.page_source
        finally:
            if not env_flag("TJ_KEEP_BROWSER_OPEN"):
                driver.quit()
                self.cleanup_temp_browser_profile(temp_profile_root)

    def build_selenium_driver(self):
        browser_name, user_data_dir = self.resolve_browser_profile()
        if not browser_name:
            browser_name = "chrome"
        headless = env_flag("TJ_HEADLESS")
        profile_dir = os.getenv("TJ_PROFILE_DIR", "Default")
        binary = self.browser_binary_path(browser_name)
        temp_profile_root = None

        if not user_data_dir:
            raise RuntimeError(
                "No usable Chrome or Edge user-data directory was found for Trader Joe's automatic browser retry."
            )
        if not binary:
            raise RuntimeError(
                f"No installed {browser_name.title()} browser binary was found for Trader Joe's automatic browser retry."
            )

        user_data_dir, profile_dir, temp_profile_root = self.prepare_selenium_profile(
            browser_name,
            user_data_dir,
            profile_dir,
        )

        if browser_name == "edge":
            options = webdriver.EdgeOptions()
        else:
            options = webdriver.ChromeOptions()

        if binary:
            options.binary_location = binary
        if user_data_dir:
            options.add_argument(f"--user-data-dir={user_data_dir}")
        if profile_dir:
            options.add_argument(f"--profile-directory={profile_dir}")
        if headless:
            options.add_argument("--headless=new")

        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--start-maximized")
        options.add_argument("--lang=en-US")

        if browser_name == "edge":
            driver = webdriver.Edge(options=options)
        elif browser_name == "chrome":
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option("useAutomationExtension", False)
            driver = webdriver.Chrome(options=options)
        else:
            raise RuntimeError(
                "Unsupported TJ_BROWSER value. Use `chrome` or `edge` for Trader Joe's Selenium mode."
            )

        driver.set_page_load_timeout(int(os.getenv("TJ_PAGE_LOAD_TIMEOUT", "45")))
        return driver, temp_profile_root

    def dismiss_common_banners_selenium(self, driver) -> None:
        if By is None:
            return

        for label in ("Necessary Only", "Continue", "Accept", "Allow all", "I agree", "Got it"):
            try:
                buttons = driver.find_elements(
                    By.XPATH,
                    (
                        "//button[contains("
                        "translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), "
                        f"'{label.lower()}')]"
                    ),
                )
                if not buttons:
                    continue
                driver.execute_script("arguments[0].click();", buttons[0])
                time.sleep(0.5)
            except Exception:
                continue

    def wait_for_tj_page(self, driver) -> None:
        if WebDriverWait is None:
            return

        wait_seconds = int(os.getenv("TJ_READY_TIMEOUT", "20"))

        def page_ready(current_driver) -> bool:
            html = current_driver.page_source
            if self.product_href_fragment in html:
                return True
            return any(marker in html for marker in BLOCKED_MARKERS)

        try:
            WebDriverWait(driver, wait_seconds).until(page_ready)
        except SeleniumTimeoutException:
            pass

    def selenium_initial_wait_seconds(self) -> float:
        return float(os.getenv("TJ_INITIAL_WAIT_SECONDS", "3"))

    def selenium_manual_wait_seconds(self) -> float:
        return float(os.getenv("TJ_MANUAL_WAIT_SECONDS", "15"))


class VonsScraper(BaseStoreScraper):
    store_name = "Vons"
    base_url = "https://www.vons.com"
    search_url_template = "https://www.vons.com/shop/search-results.html?q={query}"
    product_href_fragment = "/shop/product-details."

    def search(self, query: str) -> StoreSearchResult:
        search_url = self.search_url_template.format(query=quote_plus(query))
        try:
            listings = self.search_with_internal_api(query)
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
                    "Vons internal search returned no parsable products for this query. "
                    "The site may be suppressing automation or no matching items were returned."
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

    def search_with_internal_api(self, query: str) -> list[ProductListing]:
        if sync_playwright is None:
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
            page.goto(self.base_url, wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_timeout(3000)
            self.dismiss_common_banners(page)
            page.wait_for_timeout(1000)

            store_id = page.evaluate(
                """
                () => {
                  const match = document.cookie.match(/(?:^|; )SWY_SYND_USER_INFO=([^;]+)/);
                  if (!match) return '2053';
                  try {
                    const parsed = JSON.parse(decodeURIComponent(match[1]));
                    return parsed.storeId || '2053';
                  } catch {
                    return '2053';
                  }
                }
                """
            )

            request_url = (
                "/abs/pub/xapi/search/substitute?request-id=1234567890123"
                f"&url={quote_plus(self.base_url)}"
                f"&pageurl={quote_plus(self.base_url)}"
                "&pagename=search"
                "&rows=8"
                "&start=0"
                "&search-type=keyword"
                f"&storeid={quote_plus(str(store_id))}"
                "&featured=true"
                f"&q={quote_plus(query)}"
                "&channel=instore"
                "&banner=vons"
            )

            payload = page.evaluate(
                """
                async ({ requestUrl, headers }) => {
                  const controller = new AbortController();
                  const timer = setTimeout(() => controller.abort(), 12000);
                  try {
                    const response = await fetch(requestUrl, {
                      headers,
                      credentials: 'include',
                      signal: controller.signal,
                    });
                    const text = await response.text();
                    return {
                      ok: response.ok,
                      status: response.status,
                      text,
                    };
                  } catch (error) {
                    return {
                      ok: false,
                      status: -1,
                      text: String(error),
                    };
                  } finally {
                    clearTimeout(timer);
                  }
                }
                """,
                {"requestUrl": request_url, "headers": VONS_API_HEADERS},
            )
            browser.close()

        if not payload.get("ok"):
            return []

        try:
            parsed = json.loads(payload["text"])
        except JSONDecodeError:
            return []

        docs = parsed.get("response", {}).get("docs", [])
        listings: list[ProductListing] = []
        for doc in docs:
            listing = self.build_listing_from_api_doc(doc)
            if listing:
                listings.append(listing)
        return listings

    def build_listing_from_api_doc(self, doc: dict[str, Any]) -> ProductListing | None:
        name = str(doc.get("name") or "").strip()
        pid = str(doc.get("pid") or doc.get("id") or "").strip()
        if not name or not pid:
            return None

        unit = normalize_display_unit(doc.get("unitQuantity"), doc.get("unitOfMeasure"))
        unit_price = format_unit_price_value(doc.get("pricePer"), unit)

        return ProductListing(
            store=self.store_name,
            name=name,
            price=parse_price(doc.get("price")),
            unit_price=unit_price,
            url=f"{self.base_url}/shop/product-details.{pid}.html",
        )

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
