# Market Matchup

A Flask web app that searches Trader Joe's and Vons for grocery items, then shows comparable listings side-by-side with pricing, unit pricing, and direct product links.

## Features

- Search both stores with one query
- Compare results side-by-side and highlight the cheaper listing when both stores expose a price
- Gracefully show unmatched products when an item only appears at one store
- Surface request failures and bot-protection issues instead of silently showing empty results
- Use Playwright when available for JavaScript-heavy pages, with a `requests` fallback
- Query Vons through its internal search API first, with a smaller homepage-card fallback if that API returns nothing parsable
- Optionally open Trader Joe's in a real Selenium browser profile to reuse your local cookies/session when their bot wall blocks automation

## Quick start

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
python app.py
```

Then open `http://127.0.0.1:5000`.

## Notes

- Trader Joe's is currently returning bot-protection pages from this environment, so the app reports that clearly and links you to the direct store search page.
- Vons now uses its internal search API for product queries, which restores results for searches like `beef` and `greek yogurt` in this environment.
- If the Vons API returns no usable payload, the app still tries a smaller homepage-card fallback before giving up.
- The scrapers rely on current Trader Joe's and Vons markup, so selectors may need updates if either site changes.
- Live scraping needs outbound network access from your machine.

## Trader Joe's Browser Profile Mode

If Trader Joe's is blocking automated requests, you can tell the app to open a real Chrome or Edge profile with Selenium and reuse the cookies/session from that profile.

Windows PowerShell example:

```powershell
$env:TJ_USE_SELENIUM_PROFILE = "1"
$env:TJ_BROWSER = "chrome"
$env:TJ_USER_DATA_DIR = "$env:LOCALAPPDATA\Google\Chrome\User Data"
$env:TJ_PROFILE_DIR = "Default"
$env:TJ_MANUAL_WAIT_SECONDS = "15"
python app.py
```

Notes:

- `TJ_BROWSER` supports `chrome` or `edge`.
- `TJ_USER_DATA_DIR` should point at the browser's user-data folder, not the profile subfolder itself.
- `TJ_PROFILE_DIR` is typically `Default`, `Profile 1`, or similar.
- `TJ_MANUAL_WAIT_SECONDS` keeps the browser open long enough for you to solve a challenge or accept banners before the scraper reads the page.
- Leave `TJ_HEADLESS` unset for the normal headful flow. Set `TJ_HEADLESS=1` only if you want to experiment with a hidden browser window.

## Tests

```powershell
python -m unittest discover -s tests
```
