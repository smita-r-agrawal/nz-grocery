"""Keyword tags from product text: origin, packaging and claims.

These are first-pass tags. Always check examples before trusting one.
Fixes after the first real run (2026-11-23 discovery report):
  - "turkey" the meat and "India Pale Ale" were counted as countries
  - "Made Instore" was counted as an origin statement: it's now its own tag (made_instore)
  - "Loose Leaf Tea" was counted as sold loose by weight
  - "Low Alcohol" and "Light" wines and beers were counted as low fat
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
    "origin_statement": r"product of|grown in|made in\b|produce of|packed in\b",
    "origin_other_country": r"\b(?:" + "|".join(c for c in COUNTRIES if c not in ("new zealand", "turkey", "india"))
                            + r")\b|\bindia\b(?! pale)|(?:product|produce|grown in|made in|from) (?:of )?turkey\b",
    # made or packed by the shop itself (bakery, deli, butchery, repacked bulk goods)
    "made_instore": r"made ?in ?store|\binstore\b|in-store|packed in ?store|store ?packed|repack|re-pack",
    # packaging and selling unit
    "loose_per_kg": r"\bloose\b(?! ?leaf)|per ?kg|/ ?kg",
    "sold_each": r"\beach\b|\bea\b",
    "prepacked": r"prepack|pre-pack|\bbag\b|punnet|\btray\b",
    "multipack": r"\d+\s*x\s*\d",
    # claims
    "organic": r"\borganic\b",
    "free_range": r"free ?range",
    "barn_or_cage_free": r"\bbarn\b|cage ?free",
    "gluten_free": r"gluten ?free",
    "vegan_plant_based": r"\bvegan\b|plant ?based",
    "low_fat": r"low ?fat|reduced ?fat|fat ?free|\blite\b|\blight\b",   # minus anything tagged low_alcohol
    "low_alcohol": r"low ?alcohol|non[- ]?alcoholic|alcohol ?free|\b0(?:\.0)? ?%",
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
    out = pd.DataFrame({tag: t.str.contains(pat, regex=True) for tag, pat in TAGS.items()}, index=text.index)
    out["low_fat"] &= ~out["low_alcohol"]        # "Early Light Sauvignon Blanc Low Alcohol" isn't low fat
    out["origin_statement"] &= ~(out["made_instore"] & ~t.str.contains(r"product of|grown in|produce of", regex=True))
    return out


def country_mentioned(text: pd.Series) -> pd.Series:
    """First country named in the text. 'Turkey' counts only as 'product of / from Turkey', not the meat,
    and 'India Pale Ale' isn't India."""
    t = text.fillna("").astype(str).str.lower()
    t = t.str.replace(r"\bindia pale", "ipa", regex=True)
    t = t.str.replace(r"(?:product|produce|grown in|made in|from) (?:of )?turkey\b", " _turkey_country_ ", regex=True)
    t = t.str.replace(r"\bturkey\b", "", regex=True).str.replace("_turkey_country_", "turkey")
    return t.str.extract(r"\b(" + "|".join(map(re.escape, COUNTRIES)) + r")\b")[0]
