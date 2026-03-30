from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Flask, render_template, request

from grocery_compare.comparison import build_comparison_rows, format_price
from grocery_compare.scrapers import TraderJoesScraper, VonsScraper

BASE_DIR = Path(__file__).resolve().parent.parent

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
    static_url_path="/static",
)


@app.template_filter("money")
def money_filter(value):
    return format_price(value)


def run_store_searches(query: str):
    scrapers = [TraderJoesScraper(), VonsScraper()]
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda scraper: scraper.search(query), scrapers))
    return {result.store: result for result in results}


@app.route("/", methods=["GET"])
def index():
    query = request.args.get("q", "").strip()
    store_results = {}
    comparison_rows = []
    matched_rows = []
    store_only_rows = []
    validation_error = None

    if query:
        if len(query) < 2:
            validation_error = "Enter at least 2 characters so the store searches stay useful."
        else:
            store_results = run_store_searches(query)
            comparison_rows = build_comparison_rows(
                store_results["Trader Joe's"].listings,
                store_results["Vons"].listings,
                query=query,
            )
            matched_rows = [row for row in comparison_rows if row.trader_joes and row.vons]
            store_only_rows = [row for row in comparison_rows if not (row.trader_joes and row.vons)]

    return render_template(
        "index.html",
        query=query,
        store_results=store_results,
        comparison_rows=comparison_rows,
        matched_rows=matched_rows,
        store_only_rows=store_only_rows,
        validation_error=validation_error,
    )
