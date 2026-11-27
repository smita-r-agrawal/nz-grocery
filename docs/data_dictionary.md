# Data dictionary

What each table I build means, column by column. If a number in a chart looks odd, start here.
Money is always whole cents (`price_cent` 899 = $8.99). Dates are New Zealand dates.

---

## Price changes table (`price_spells`)

**One row = one stretch of days when one product had one price in one store.**
When the price changes, or the product disappears for more than a week, a new row starts.

Where: `processed/price_spells/<name>/part-*.parquet` (e.g. `staples_v1`).
Built by: `nzgrocery.analysis.spells.build_spells` from the raw history files. Rebuilt from scratch each time.
Read it with: `spells_relation(s, "staples_v1")` in DuckDB, or `daily_prices()` to turn it back into days.

Example:

| store | product | price | valid_from | valid_to | days_long | move | drop_kind |
|---|---|---|---|---|---|---|---|
| New World Albany | Anchor Butter 500g | $8.99 | 2025-02-03 | 2025-02-16 | 14 | first seen | |
| New World Albany | Anchor Butter 500g | $6.49 | 2025-02-17 | 2025-02-23 | 7 | down | temporary drop |
| New World Albany | Anchor Butter 500g | $8.99 | 2025-02-24 | 2026-11-16 | 631 | up | |

| Column | Meaning |
|---|---|
| `product_id`, `store_id` | grocer.nz ids. The same `product_id` means the same product in every chain. |
| `spell_no` | 1, 2, 3… in date order for this store + product. |
| `price_cent` | The price during this spell. |
| `valid_from`, `valid_to` | First and last day this price was recorded (inclusive). |
| `days_long` | Calendar days from `valid_from` to `valid_to`, inclusive. |
| `days_seen` | Days with an actual record (a few days can be missing inside a spell). |
| `prev_price_cent`, `next_price_cent` | Price in the spell before and after (empty at the ends). |
| `change_cents`, `change_pct` | This price minus the previous one, in cents and as % of the previous one. |
| `gap_before_days` | Days since the previous record. Over 7 means the product was missing for a while. |
| `move` | `first seen`, `up`, `down`, or `same after gap` (same price, but after a gap of more than 7 days). |
| `drop_kind` | Only for `down` moves: **temporary drop** (lower than the spells before and after, lasting 42 days or less: the shape of a special), **drop still on** (a recent drop that hasn't ended yet), or **lasting cut** (stayed down longer). |
| `drop_depth_pct` | How far it dropped, as % of the previous price. |
| `is_current` | True if this spell runs to the latest day in the data. |
| `product_name`, `brand`, `size`, `staple_group`, `aisle` | Product labels (from the staples list when built from it). |
| `store_name`, `vendor`, `retailer_group` | Store labels. `vendor` is the chain (e.g. New World); `retailer_group` is the company (Foodstuffs, Woolworths NZ, The Warehouse). |

Things to know:
- **Which price is it?** The history holds one price per day. `check_against_snapshot()` compares it with my
  own snapshots (regular, special, member, shelf) so I know which one it follows. Record the answer here
  once checked.
- **A temporary drop is a price pattern, not a reason.** It looks like a special, but the data doesn't say why.
  Describe it neutrally ("dropped 25% for 7 days"); never call a price fake or misleading.
- **Gaps** can mean out of stock, delisted, or simply not collected that day. Treat them as unknown.
- History records arrive with a lag of about a week; my daily snapshots fill in the most recent days.

---

## Staples list (`reference/staples_<version>.csv`)

**One row = one product chosen as an everyday Kiwi kitchen staple.** About 500 products across ~37 groups.

Built by: `nzgrocery.analysis.staples.build_staples_list`. Groups and their keyword rules: `features/staples.py`.

| Column | Meaning |
|---|---|
| `chosen_from_day` | The saved day whose prices were used to rank products. |
| `aisle`, `staple_group` | Where it sits, e.g. Dairy & eggs › Milk. |
| `rank_in_group` | 1 = most widely stocked product in its group. |
| `product_id`, `name`, `brand`, `size`, `category` | Product details from grocer.nz (`category` is one of its grocer.nz categories). |
| `stores`, `chains`, `chain_list` | How many stores and chains sold it on `chosen_from_day`. My stand-in for popularity: there's no sales data. |
| `is_store_brand` | True for confirmed home brands (Pams, Macro, Woolworths…). |

| `popular` | True if stocked in at least 60% of the stores the group's top product reaches (in practice: sold widely across both big groups). |

Rules: most widely stocked first; a flexible brand limit (popular products always stay; otherwise at most 3 per
brand in a group; unbranded produce isn't limited); group sizes scaled to total 500. Plant-based milks are their
own group, so dairy and plant milks can be compared. A saved version is never overwritten: changes go into a new version.

---

## Daily snapshot (`processed/daily_prices/snapshot_date=YYYY-MM-DD/prices.parquet`)

**One row = one product in one store on one day**, exactly as grocer.nz showed it, plus `snapshot_date` and
`collected_at`. Columns as in grocer.nz's price files: `original_price_cent` (regular), `sale_price_cent`
(special), `club_price_cent` (member), `multibuy_price_cent` + `multibuy_quantity`, and club multibuys.
How each chain uses these differs: see the plan's "What the data actually holds".
