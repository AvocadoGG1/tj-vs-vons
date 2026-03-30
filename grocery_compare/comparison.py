from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import SequenceMatcher
from decimal import Decimal

from grocery_compare.models import ComparisonRow, ProductListing

STOP_WORDS = {
    "a",
    "an",
    "and",
    "for",
    "fresh",
    "joe",
    "s",
    "the",
    "trader",
    "vons",
    "with",
}
UNIT_HINTS = ("fl oz", "oz", "lb", "gal", "qt", "pt", "ml", "l", "ct")
CONFECTIONERY_TOKENS = {
    "bunny",
    "bar",
    "bars",
    "brownie",
    "cake",
    "candy",
    "candies",
    "chocolate",
    "cookie",
    "cookies",
}


def normalize_text(value: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", value.lower())
    filtered = [token for token in tokens if token not in STOP_WORDS]
    return " ".join(filtered)


def token_set(value: str) -> set[str]:
    return set(normalize_text(value).split())


def similarity_score(left: str, right: str) -> float:
    normalized_left = normalize_text(left)
    normalized_right = normalize_text(right)
    if not normalized_left or not normalized_right:
        return 0.0

    left_tokens = token_set(left)
    right_tokens = token_set(right)
    union = left_tokens | right_tokens
    overlap_score = len(left_tokens & right_tokens) / len(union) if union else 0.0
    sequence_score = SequenceMatcher(None, normalized_left, normalized_right).ratio()
    return (overlap_score * 0.7) + (sequence_score * 0.3)


def unit_hint(listing: ProductListing) -> str | None:
    source = (listing.unit_price or "").lower()
    for hint in UNIT_HINTS:
        if hint in source:
            return hint
    return None


def listing_match_score(
    trader_joes: ProductListing,
    vons: ProductListing,
    query: str = "",
) -> float:
    score = similarity_score(trader_joes.name, vons.name)
    query_tokens = token_set(query)
    if query_tokens:
        trader_joes_tokens = token_set(trader_joes.name)
        vons_tokens = token_set(vons.name)
        if query_tokens <= trader_joes_tokens and query_tokens <= vons_tokens:
            score += 0.05

    trader_joes_unit = unit_hint(trader_joes)
    vons_unit = unit_hint(vons)
    if trader_joes_unit and trader_joes_unit == vons_unit:
        score += 0.08
    elif trader_joes_unit and vons_unit:
        score -= 0.08

    trader_joes_tokens = token_set(trader_joes.name)
    vons_tokens = token_set(vons.name)
    trader_joes_confectionery = bool(trader_joes_tokens & CONFECTIONERY_TOKENS)
    vons_confectionery = bool(vons_tokens & CONFECTIONERY_TOKENS)
    if trader_joes_confectionery != vons_confectionery:
        score -= 0.14

    return score


def format_price(value: Decimal | None) -> str:
    if value is None:
        return "Price unavailable"
    return f"${value:.2f}"


def determine_cheaper_store(
    trader_joes: ProductListing | None,
    vons: ProductListing | None,
) -> str | None:
    if not trader_joes or not vons:
        return None
    if trader_joes.price is None or vons.price is None:
        return None
    if trader_joes.price < vons.price:
        return "Trader Joe's"
    if vons.price < trader_joes.price:
        return "Vons"
    return "Tie"


def row_sort_price(row: ComparisonRow) -> Decimal:
    if row.trader_joes and row.vons and row.trader_joes.price is not None and row.vons.price is not None:
        return min(row.trader_joes.price, row.vons.price)
    if row.trader_joes and row.trader_joes.price is not None:
        return row.trader_joes.price
    if row.vons and row.vons.price is not None:
        return row.vons.price
    return Decimal("999999")


def build_comparison_rows(
    trader_joes_results: Iterable[ProductListing],
    vons_results: Iterable[ProductListing],
    query: str = "",
    threshold: float = 0.26,
) -> list[ComparisonRow]:
    trader_joes_items = list(trader_joes_results)
    remaining_vons = list(vons_results)
    rows: list[ComparisonRow] = []

    for trader_joes_item in trader_joes_items:
        best_index = -1
        best_score = 0.0
        for index, vons_item in enumerate(remaining_vons):
            score = listing_match_score(trader_joes_item, vons_item, query=query)
            if score > best_score:
                best_score = score
                best_index = index

        matched_vons = None
        if best_index >= 0 and best_score >= threshold:
            matched_vons = remaining_vons.pop(best_index)

        rows.append(
            ComparisonRow(
                trader_joes=trader_joes_item,
                vons=matched_vons,
                cheaper_store=determine_cheaper_store(trader_joes_item, matched_vons),
            )
        )

    for unmatched_vons in remaining_vons:
        rows.append(
            ComparisonRow(
                trader_joes=None,
                vons=unmatched_vons,
                cheaper_store=None,
            )
        )

    rows.sort(
        key=lambda row: (
            0 if row.trader_joes and row.vons else 1,
            row_sort_price(row),
            (row.trader_joes.name if row.trader_joes else row.vons.name if row.vons else ""),
        )
    )
    return rows
