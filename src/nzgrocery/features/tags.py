"""Keyword tags from product text: origin, packaging and claims.

These are first-pass tags. Always check examples before trusting one.
"""
from __future__ import annotations

import re

import pandas as pd

COUNTRIES = ["new zealand", "australia", "usa", "china", "mexico", "peru", "chile", "italy", "spain", "thailand",
             "vietnam", "india", "philippines", "ecuador", "south africa", "fiji", "japan", "korea", "france",
             "netherlands", "canada", "argentina", "indonesia", "malaysia", "brazil", "turkey", "greece", "germany",
             "uk", "ireland"]

TAGS: dict[str, str] = {
    # origin
    "origin_nz": r"\bnz\b|new zealand",
    "origin_imported": r"\bimported\b",
    "origin_statement": r"product of|grown in|made in|produce of|packed in",
    "origin_other_country": r"\b(?:" + "|".join(c for c in COUNTRIES if c != "new zealand") + r")\b",
    # packaging and selling unit
    "loose_per_kg": r"\bloose\b|per ?kg|/ ?kg",
    "sold_each": r"\beach\b|\bea\b",
    "prepacked": r"prepack|pre-pack|\bbag\b|punnet|\btray\b",
    "multipack": r"\d+\s*x\s*\d",
    # claims
    "organic": r"\borganic\b",
    "free_range": r"free ?range",
    "barn_or_cage_free": r"\bbarn\b|cage ?free",
    "gluten_free": r"gluten ?free",
    "vegan_plant_based": r"\bvegan\b|plant ?based",
    "low_fat": r"low ?fat|reduced ?fat|\blite\b|\blight\b",
    "low_sugar": r"sugar ?free|no added sugar|low sugar|zero sugar",
    "frozen": r"\bfrozen\b",
}

DESCRIPTIVE_COLUMN_HINTS = ("name", "desc", "title", "brand", "size", "origin", "country", "label", "variety")


def descriptive_columns(all_text_columns: list[str]) -> list[str]:
    """Pick columns that hold descriptive text, not codes (e.g. 'name' yes, 'unit' no)."""
    cols = [c for c in all_text_columns if any(k in c.lower() for k in DESCRIPTIVE_COLUMN_HINTS)]
    return cols or all_text_columns


def tag_frame(text: pd.Series) -> pd.DataFrame:
    """One True/False column per tag, for a Series of product text."""
    t = text.fillna("").astype(str).str.lower()
    return pd.DataFrame({tag: t.str.contains(pat, regex=True) for tag, pat in TAGS.items()}, index=text.index)


def country_mentioned(text: pd.Series) -> pd.Series:
    t = text.fillna("").astype(str).str.lower()
    return t.str.extract(r"\b(" + "|".join(map(re.escape, COUNTRIES)) + r")\b")[0]
