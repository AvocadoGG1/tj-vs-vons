# Market Matchup

A Flask web app that searches Trader Joe's and Vons for grocery items, then shows comparable listings side-by-side with pricing, unit pricing, and direct product links.

## Features

- Search both stores with one query
- Compare results side-by-side and highlight the cheaper listing when both stores expose a price
- Gracefully show unmatched products when an item only appears at one store
- Surface request failures and bot-protection issues instead of silently showing empty results
- Use Playwright when available for JavaScript-heavy pages, with a `requests` fallback
- Fall back to Vons homepage featured products for some queries when the live search page will not render parsable results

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

- Trader Joe's is currently returning bot-protection pages from this environment, so the app now reports that clearly and links you to the direct store search page.
- Vons search can also suppress automated results. When that happens, the app tries a smaller featured-products fallback, which works better for broad terms like `beef` than for narrow ones like `greek yogurt`.
- The scrapers rely on current Trader Joe's and Vons markup, so selectors may need updates if either site changes.
- Live scraping needs outbound network access from your machine.

## Tests

```powershell
python -m unittest discover -s tests
```
