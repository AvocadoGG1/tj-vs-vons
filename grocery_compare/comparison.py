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


def build_comparison_rows(
    trader_joes_results: Iterable[ProductListing],
    vons_results: Iterable[ProductListing],
    threshold: float = 0.34,
) -> list[ComparisonRow]:
    trader_joes_items = list(trader_joes_results)
    remaining_vons = list(vons_results)
    rows: list[ComparisonRow] = []

    for trader_joes_item in trader_joes_items:
        best_index = -1
        best_score = 0.0
        for index, vons_item in enumerate(remaining_vons):
            score = similarity_score(trader_joes_item.name, vons_item.name)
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

    return rows
