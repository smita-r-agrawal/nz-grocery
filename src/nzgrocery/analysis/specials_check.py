"""Special reality check: is a lower price really lower than what the product usually costs?

A drop can look bigger than it is when the price went up shortly before it. So each drop is compared
with two prices:
  - the price just before it (what a "was" label would usually show)  → saving vs the price just before
  - the product's USUAL price: what it actually cost over a window of weeks before the drop,
    weighted by how many days it sat at each price                    → real saving

and gets one neutral label:
  - "below its usual price"   real saving more than ABOUT_USUAL_PCT
  - "about its usual price"   real saving within ±ABOUT_USUAL_PCT
  - "above its usual price"   still costs more than usual by more than ABOUT_USUAL_PCT
  - "not enough history"      less than half the window has a recorded price

Plus: was there a price rise in the RISE_LOOKBACK_DAYS before the drop, and where did the price go after?
A "rise" means the price went more than ABOUT_USUAL_PCT ABOVE the usual price. Coming back to normal after
an earlier special isn't a rise (a weekly specials cycle would otherwise flag almost every drop).

Wording rule: this describes what prices did. It never says why, and never calls a price fake or misleading.
A rise before a drop can have ordinary causes (e.g. a supplier price increase).

Settings agreed with Smita on 28 Nov 2026 (change them here, then note it in docs/data_dictionary.md):
  - window by aisle: produce 6 weeks (prices follow the seasons); meat, bakery, dairy & eggs 8 weeks
    (short shelf life, prices move in steps); everything else, and plant-based milk, 13 weeks (long-life goods).
    Every window is longer than the 4-week rise check, so a recent rise can't become the "usual" price.
  - about its usual price: within ±5%.
  - rise check: 4 weeks.
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from ..config import Settings
from .spells import spells_relation

WINDOW_BY_AISLE = {"Produce": 42, "Meat": 56, "Bakery": 56, "Dairy & eggs": 56}
WINDOW_BY_GROUP = {"Plant-based milk": 91}      # overrides the aisle
DEFAULT_WINDOW = 91
ABOUT_USUAL_PCT = 5.0
RISE_LOOKBACK_DAYS = 28
MIN_COVERAGE = 0.5                               # share of the window that needs a recorded price

LABELS = ["below its usual price", "about its usual price", "above its usual price", "not enough history"]


def window_days(aisle, group) -> int:
    if isinstance(group, str) and group in WINDOW_BY_GROUP:
        return WINDOW_BY_GROUP[group]
    if isinstance(aisle, str) and aisle in WINDOW_BY_AISLE:
        return WINDOW_BY_AISLE[aisle]
    return DEFAULT_WINDOW


def windows_table() -> pd.DataFrame:
    """The settings in use, as a table (for notebooks and reports)."""
    rows = [{"applies_to": f"aisle: {a}", "usual_price_window_days": d} for a, d in WINDOW_BY_AISLE.items()]
    rows += [{"applies_to": f"group: {g}", "usual_price_window_days": d} for g, d in WINDOW_BY_GROUP.items()]
    rows += [{"applies_to": "everything else", "usual_price_window_days": DEFAULT_WINDOW}]
    return pd.DataFrame(rows)


def check_specials(s: Settings, name: str, since: str | None = "2024-01-01",
                   kinds=("temporary drop", "drop still on"), vendors=None) -> pd.DataFrame:
    """One row per drop (a spell priced below the one before), with its usual price, savings and label.

    name:  the price changes table, e.g. "staples_v1".
    since: only drops starting on or after this date (the window can reach back before it).
    kinds: which drop_kind values count. Lasting cuts aren't specials, so they're left out by default.
    vendors: only these chains (e.g. the reliable ones from spells.chain_reliability). None = all.
    """
    R = spells_relation(s, name)
    con = duckdb.connect()
    cols = {r[0] for r in con.execute(f"describe select * from {R}").fetchall()}
    aisle = "aisle" if "aisle" in cols else "null::varchar"
    group = "staple_group" if "staple_group" in cols else "null::varchar"
    label_cols = ", ".join(c for c in ["product_name", "brand", "size", "staple_group", "aisle",
                                       "store_name", "vendor", "retailer_group"] if c in cols)

    q = lambda v: "'" + str(v).replace("'", "''") + "'"
    win_sql = ("case " + " ".join(f"when {group} = {q(g)} then {d}" for g, d in WINDOW_BY_GROUP.items())
               + " " + " ".join(f"when {aisle} = {q(a)} then {d}" for a, d in WINDOW_BY_AISLE.items())
               + f" else {DEFAULT_WINDOW} end")
    kinds_sql = ", ".join(f"'{k}'" for k in kinds)
    since_sql = f"and valid_from >= DATE '{since}'" if since else ""
    if vendors is not None:
        since_sql += " and vendor in (" + ", ".join("'" + str(v).replace("'", "''") + "'" for v in vendors) + ")"
    con.execute(f"""
        create temp table drops as
        select product_id, store_id, spell_no, price_cent, valid_from, valid_to, days_long,
               prev_price_cent, next_price_cent, drop_kind, is_current,
               {win_sql} as window_days
               {', ' + label_cols if label_cols else ''}
        from {R}
        where drop_kind in ({kinds_sql}) {since_sql}""").fetchall()

    # usual price = days-weighted median of the prices charged in the window before each drop
    con.execute(f"""
        create temp table usual as
        with w as (
            select d.product_id, d.store_id, d.spell_no, d.window_days, p.price_cent,
                   date_diff('day', greatest(p.valid_from, d.valid_from - d.window_days * interval 1 day)::date,
                                    least(p.valid_to, d.valid_from - interval 1 day)::date) + 1 as w_days
            from drops d join {R} p
              on p.product_id = d.product_id and p.store_id = d.store_id
             and p.valid_from < d.valid_from
             and p.valid_to >= (d.valid_from - d.window_days * interval 1 day)::date
        ), c as (
            select *, sum(w_days) over (partition by product_id, store_id, spell_no order by price_cent
                                        rows unbounded preceding) as cum,
                      sum(w_days) over (partition by product_id, store_id, spell_no) as total
            from w where w_days > 0
        )
        select product_id, store_id, spell_no,
               min(price_cent) filter (where cum * 2 >= total) as usual_price_cent,
               any_value(total) as window_days_with_price
        from c group by 1, 2, 3""").fetchall()

    # the highest price that moved up in the weeks just before the drop (compared with the usual price below)
    con.execute(f"""
        create temp table rises as
        select d.product_id, d.store_id, d.spell_no,
               arg_max(p.price_cent, p.price_cent) as top_up_price_cent, arg_max(p.valid_from, p.price_cent) as rise_before_on
        from drops d join {R} p
          on p.product_id = d.product_id and p.store_id = d.store_id
         and p.move = 'up' and p.valid_from < d.valid_from
         and p.valid_from >= (d.valid_from - {RISE_LOOKBACK_DAYS} * interval 1 day)::date
        group by 1, 2, 3""").fetchall()

    df = con.execute(f"""
        select d.*, u.usual_price_cent, u.window_days_with_price,
               round(100.0 * (d.prev_price_cent - d.price_cent) / d.prev_price_cent, 1) as saving_vs_before_pct,
               round(100.0 * (u.usual_price_cent - d.price_cent) / u.usual_price_cent, 1) as real_saving_pct,
               coalesce(100.0 * (r.top_up_price_cent - u.usual_price_cent) / u.usual_price_cent > {ABOUT_USUAL_PCT}, false)
                   as rise_before,
               case when 100.0 * (r.top_up_price_cent - u.usual_price_cent) / u.usual_price_cent > {ABOUT_USUAL_PCT}
                    then round(100.0 * (r.top_up_price_cent - u.usual_price_cent) / u.usual_price_cent, 1) end
                   as rise_above_usual_pct,
               case when 100.0 * (r.top_up_price_cent - u.usual_price_cent) / u.usual_price_cent > {ABOUT_USUAL_PCT}
                    then r.rise_before_on end as rise_before_on,
               case when coalesce(u.window_days_with_price, 0) < {MIN_COVERAGE} * d.window_days then 'not enough history'
                    when 100.0 * (u.usual_price_cent - d.price_cent) / u.usual_price_cent > {ABOUT_USUAL_PCT}
                         then 'below its usual price'
                    when 100.0 * (u.usual_price_cent - d.price_cent) / u.usual_price_cent < -{ABOUT_USUAL_PCT}
                         then 'above its usual price'
                    else 'about its usual price' end as label,
               case when d.is_current then 'still on'
                    when d.next_price_cent is null then 'not seen after'
                    when d.next_price_cent = d.prev_price_cent then 'back to the price before'
                    when d.next_price_cent > d.prev_price_cent then 'higher than before'
                    else 'lower than before' end as afterwards
        from drops d
        left join usual u using (product_id, store_id, spell_no)
        left join rises r using (product_id, store_id, spell_no)
        order by product_id, store_id, valid_from""").df()
    con.close()
    return df


def _share(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    g = df.groupby(by, dropna=False)
    out = g.size().rename("drops").to_frame()
    for lab in LABELS:
        out[f"{lab} %"] = g.label.apply(lambda x, lab=lab: round(100 * (x == lab).mean(), 1))
    judged = df[df.label != "not enough history"]
    gj = judged.groupby(by, dropna=False)
    out["typical saving vs before %"] = gj.saving_vs_before_pct.median()
    out["typical real saving %"] = gj.real_saving_pct.median()
    out["rise in 4 weeks before %"] = g.rise_before.apply(lambda x: round(100 * x.mean(), 1))
    out["ended higher than before %"] = g.afterwards.apply(lambda x: round(100 * (x == "higher than before").mean(), 1))
    return out.reset_index().sort_values("drops", ascending=False)


def summarise(df: pd.DataFrame, min_stores: int = 3) -> dict[str, pd.DataFrame]:
    """The story tables: by chain, by aisle, and the clearest examples of a gap between the two savings.

    examples: drops that followed a rise, grouped by product and chain, seen in at least `min_stores` stores,
    sorted by the gap between 'saving vs before' and 'real saving' (in percentage points).
    """
    judged = df[df.label != "not enough history"].copy()
    judged["gap_pts"] = (judged.saving_vs_before_pct - judged.real_saving_pct).round(1)
    keys = [c for c in ["vendor", "product_name", "size"] if c in judged.columns] or ["product_id"]
    examples = (judged[judged.rise_before]
                .groupby(keys, dropna=False)
                .agg(stores=("store_id", "nunique"), drops=("spell_no", "size"),
                     typical_usual=("usual_price_cent", "median"), typical_before=("prev_price_cent", "median"),
                     typical_special=("price_cent", "median"),
                     saving_vs_before_pct=("saving_vs_before_pct", "median"),
                     real_saving_pct=("real_saving_pct", "median"), gap_pts=("gap_pts", "median"))
                .reset_index())
    for c in ["typical_usual", "typical_before", "typical_special"]:
        examples[c] = (examples[c] / 100).round(2)
    examples = examples[examples.stores >= min_stores].sort_values(["gap_pts", "stores"], ascending=False).head(25)
    return {
        "by_chain": _share(df, ["vendor"]) if "vendor" in df else _share(df.assign(vendor="all"), ["vendor"]),
        "by_aisle": _share(df, ["aisle"]) if "aisle" in df else pd.DataFrame(),
        "examples": examples,
    }


GLOSSARY = [
    ("drops", "How many price drops were checked (a drop = a stretch of days priced below the stretch before)."),
    ("below its usual price %", f"Drops that were more than {ABOUT_USUAL_PCT:g}% below the product's usual price: a real saving."),
    ("about its usual price %", f"Drops within ±{ABOUT_USUAL_PCT:g}% of the usual price: little or no real saving."),
    ("above its usual price %", f"Drops that still cost more than {ABOUT_USUAL_PCT:g}% above the usual price."),
    ("not enough history %", "Drops with less than half the window recorded, so no verdict."),
    ("typical saving vs before %", "Median saving compared with the price just before the drop (what a 'was' label would show)."),
    ("typical real saving %", "Median saving compared with the usual price."),
    ("rise in 4 weeks before %", f"Drops where the price had gone more than {ABOUT_USUAL_PCT:g}% above usual in the "
                                 f"{RISE_LOOKBACK_DAYS} days before. Coming back to normal after an earlier special doesn't count."),
    ("ended higher than before %", "Drops after which the price settled higher than it was just before the drop."),
    ("usual price", "What the product actually cost over the window before the drop, weighted by days at each price "
                    "(a days-weighted median). Window: produce 6 weeks; meat, bakery, dairy & eggs 8 weeks; "
                    "plant-based milk and everything else 13 weeks."),
    ("gap_pts", "Saving vs before minus real saving, in percentage points: how much bigger the drop looks than it is."),
    ("typical_usual, typical_before, typical_special", "Median prices in dollars across the stores: usual, just before, during the drop."),
]


def report(story: dict[str, pd.DataFrame], name: str, chains_note: str = "") -> str:
    from ..discovery.report import to_markdown
    parts = [f"# Special reality check: {name}\n",
             "Is a lower price really lower than what the product usually costs? Each drop is compared with the "
             "price just before it and with the product's usual price. This describes what prices did, not why. "
             "Source: grocer.nz public data, used with permission.\n",
             "**Prices are the lowest price each day, including loyalty-card (member) prices**: that's what the "
             "grocer.nz history records for the big chains (checked against our own daily snapshots).\n",
             chains_note + "\n" if chains_note else "",
             "## By chain\n", to_markdown(story["by_chain"], n=20),
             "\n## By aisle\n", to_markdown(story["by_aisle"], n=20) if len(story["by_aisle"]) else "(no aisle labels)",
             "\n## Biggest gaps between the two savings (drops that followed a rise, 3+ stores)\n",
             to_markdown(story["examples"], n=25),
             "\n## Glossary\n", to_markdown(pd.DataFrame(GLOSSARY, columns=["column", "meaning"]), n=50)]
    return "\n".join(parts) + "\n"


def save_story(story: dict[str, pd.DataFrame], s: Settings, name: str, chains_note: str = "") -> Path:
    """Save the summary tables and report.md (counts and medians only, no raw data) to send or share."""
    out = s.root / "analysis" / "specials_check" / name
    out.mkdir(parents=True, exist_ok=True)
    for k, df in story.items():
        df.to_csv(out / f"{k}.csv", index=False)
    (out / "report.md").write_text(report(story, name, chains_note), encoding="utf-8")
    return out


def save(df: pd.DataFrame, s: Settings, name: str) -> Path:
    out = s.root / "processed" / "specials_check" / f"{name}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    return out


def load(s: Settings, name: str) -> pd.DataFrame:
    """The saved special check from notebook 06 (every drop checked), for story notebooks."""
    p = s.root / "processed" / "specials_check" / f"{name}.parquet"
    if not p.exists():
        raise FileNotFoundError(f"No saved special check for {name}. Run notebook 06 first.")
    return pd.read_parquet(p)


def settings_used() -> dict:
    """The check's settings, so notebook 06 can tell when they change and the check must re-run."""
    return {"about_usual_pct": ABOUT_USUAL_PCT, "rise_lookback_days": RISE_LOOKBACK_DAYS,
            "windows": windows_table().to_dict("records")}
