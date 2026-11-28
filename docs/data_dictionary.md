# Data dictionary

What each table I build means, column by column. If a number in a chart looks odd, start here.
Money is always whole cents (`price_cent` 899 = $8.99). Dates are New Zealand dates.

---

## Price changes table (`price_spells`)

**One row = one stretch of days when one product had one price in one store.**
When the price changes, or the product disappears for more than a week, a new row starts.

Where: `processed/price_spells/<name>/part-*.parquet` (e.g. `staples_v1`).
Built by: `nzgrocery.analysis.spells.build_spells` from the raw history files. Rebuilt from scratch each time.
Read it with: `spells_relation(s, "staples_v5")` in DuckDB, `daily_prices()` to turn it back into days, or
`monthly_chain_prices()` for a clean chart (typical price and usual range per chain and month).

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
| | Stores in the history that aren't in today's store list (most likely closed) have `vendor` = "closed or unlisted store". They're left out of per-chain results. |

Things to know:
- **Which price is it?** For Woolworths, New World and PAK'nSAVE the history is **the lowest price each day,
  including loyalty-card (member) prices** (check on 23 Nov 2026: 97–98% match). For Fresh Choice and Super Value
  it matched no shelf price about a third of the time.
- **Which chains are used?** The data decides each run: a chain's history is used if it matches one shelf price at
  least 90% of the time and none at most 10%, over at least 500 comparisons (`chain_reliability`). Every run is logged in
  `analysis/history_reliability_log.csv`. See `docs/decision_log.md`.
- **A temporary drop is a price pattern, not a reason.** It looks like a special, but the data doesn't say why.
  Describe it neutrally ("dropped 25% for 7 days"); never call a price fake or misleading.
- **Gaps** can mean out of stock, delisted, or simply not collected that day. Treat them as unknown.
- History records arrive with a lag of about a week; my daily snapshots fill in the most recent days.

---

## Staples list (`reference/staples_<version>.csv`)

**One row = one product chosen as an everyday Kiwi kitchen staple.** 500 products across 39 groups.

Versions: **v1** (23 Nov) matched product names only and let in look-alikes sold everywhere (body wash, chips,
deodorant), so it isn't used. **v2** (28 Nov) needs the name AND one of the group's grocer.nz categories.
**v3** (28 Nov) also leaves out processed and snack versions of fresh foods (nuggets, biltong, kumara dip,
canned fruit), sweeteners and cake mixes, and moves passata and tinned tomatoes to the tinned group.
**v4** (28 Nov, Smita's calls): plain versions only where a plain one exists (butter not garlic butter, natural and
Greek yoghurt, instant coffee not sachets, plain rice, tuna in water or oil, plain tinned tomatoes, fresh meat cuts
not marinated or crumbed); pasta and noodles are separate groups (instant noodles stay, as most are flavoured);
one Chesdale in cheese. 39 groups.
**v5** (28 Nov): last clean-up from the v4 review (marinated, cooked or crumbed chicken and meat, ready meals,
Nuttelex, flavoured and base yoghurts, mixed rice pouches, fruit snacks), and a fix that made whole-word rules
like "can" and "dip" actually work. **v5 is the one in use.**

Built by: `nzgrocery.analysis.staples.build_staples_list`. Groups and their keyword rules: `features/staples.py`.

| Column | Meaning |
|---|---|
| `chosen_from_day` | The saved day whose prices were used to rank products. |
| `aisle`, `staple_group` | Where it sits, e.g. Dairy & eggs › Milk. |
| `rank_in_group` | 1 = most widely stocked product in its group. |
| `product_id`, `name`, `brand`, `size` | Product details from grocer.nz. |
| `category` | One of its grocer.nz categories (the first alphabetically, for display only). |
| `categories` | All its grocer.nz categories, joined with " \| ". This is what the category rule checks. |
| `stores`, `chains`, `chain_list` | How many stores and chains sold it on `chosen_from_day`. My stand-in for popularity: there's no sales data. |
| `is_store_brand` | True for confirmed home brands (Pams, Macro, Woolworths…). |

| `popular` | True if stocked in at least 95% of the stores the group's top product reaches. |

Rules: name AND category must fit the group; most widely stocked first; a flexible brand limit (at most 3 per brand
in a group, or up to 6 for popular products; unbranded produce isn't limited); group sizes scaled to total 500.
Plant-based milks are their own group, so dairy and plant milks can be compared. A saved version is never overwritten: changes go into a new version.

---

## Day-to-day comparison (notebook 05)

**Compares two saved days, matching the same product in the same store.** Day A is the earlier day, day B the later.
A **listing** is one product in one store.

Where: `analysis/day_compare/<day A>_vs_<day B>/` holds `report.md`, one CSV per table and `glossary.csv`.
Built by: `nzgrocery.analysis.daily_changes.compare_days`. In a notebook, `glossary("moves")` shows one table's meanings.

Price words used in every table:
- **Regular**: the everyday price (`original_price_cent`).
- **Special**: a sale price below the regular price (`sale_price_cent`).
- **Member**: a loyalty card price (`club_price_cent`, e.g. Clubcard or Everyday Rewards style prices).
- **Shelf**: the special if there is one, otherwise the regular price: what someone without a card pays.
- Prices of $0 or less, or over $1,000, count as missing.


### Coverage each day (`coverage`)

| Column | Meaning |
|---|---|
| `vendor` | The chain, e.g. New World. 'unknown store' = a store id missing from the store list. |
| `stores <day>` | How many stores had at least one price that day. |
| `listings <day>` | How many product-in-a-store prices that day. |
| `products <day B>` | How many different products were on sale anywhere in the chain on day B. |

### Listings that appeared or disappeared (`listings`)

| Column | Meaning |
|---|---|
| `vendor` | The chain. |
| `in_both` | Listings found on both days: the ones whose prices can be compared. |
| `new_on_day_b` | Listings on day B that weren't there on day A: new products, back in stock, or not collected on day A. |
| `gone_by_day_b` | Listings on day A missing by day B: out of stock, delisted, or not collected on day B. |
| `new_pct` | new_on_day_b as a % of all day B listings. |
| `gone_pct` | gone_by_day_b as a % of all day A listings. |

### What moved, by chain (`moves`)

| Column | Meaning |
|---|---|
| `vendor` | The chain. |
| `listings_compared` | Listings on both days, so their prices can be compared. |
| `regular_up` | Listings whose regular (everyday) price went up. |
| `regular_down` | Listings whose regular price went down. |
| `median_change_pct` | Typical size of a regular-price change, among listings that changed: the middle one, as a % of day A's price. Negative = most changes were cuts. |
| `shelf_up` | Listings whose shelf price went up. Shelf price = the special if there is one, otherwise the regular price: what someone without a loyalty card pays. |
| `shelf_down` | Listings whose shelf price went down. Includes new specials, so it can be much bigger than regular_down. |
| `specials_started` | Listings with no special on day A and a special on day B. |
| `specials_ended` | Listings with a special on day A and none on day B. |
| `member_prices_started` | Listings with no member (loyalty card) price on day A and one on day B. |
| `member_prices_ended` | Listings with a member price on day A and none on day B. |
| `refreshed_pct` | % of listings that grocer.nz updated between the two days. Low = much of day B is carried over, so changes may be undercounted. |

### Most widespread rises (`widest_rises`)

| Column | Meaning |
|---|---|
| `vendor` | The chain. |
| `name, size` | The product. |
| `stores_changed` | In how many of the chain's stores its regular price went up. Sorted by this: the most widespread rises first. |
| `was, now` | The typical (median) regular price across those stores, in dollars, on day A and day B. |
| `change_pct` | Typical change, as a % of day A's price. |

### Most widespread drops (`widest_drops`)

| Column | Meaning |
|---|---|
| `vendor, name, size` | As for widest_rises. |
| `stores_changed` | In how many of the chain's stores its regular price went down. |
| `was, now, change_pct` | As for widest_rises. |

Reading tips:
- Check **coverage** first. A big difference between days is usually a collection gap, not a price story.
- **Timing matters.** The robot doesn't always run at the same time of day, so a little of the change between
  two days can just be timing.
- Describe changes neutrally ("regular price up 8% in 40 stores"). Never call a special fake.

---

## Special reality check (`specials_check`)

**One row = one price drop**: a stretch of days priced below the stretch before it, for one product in one store.
Each drop is compared with the price just before it and with the product's **usual price**.

Where: detail in `processed/specials_check/<name>.parquet`; summary tables and `report.md` in
`analysis/specials_check/<name>/`. Built by: `nzgrocery.analysis.specials_check` (notebook 06, step 5).

Settings (agreed 28 Nov 2026; change in `specials_check.py` and note it here):

| Setting | Value | Why |
|---|---|---|
| Usual-price window: produce | 6 weeks | Prices follow the seasons |
| Usual-price window: meat, bakery, dairy & eggs | 8 weeks | Short shelf life, but prices move in steps |
| Usual-price window: plant-based milk and everything else | 13 weeks | Long-life goods, slow-moving prices |
| "About its usual price" | within ±5% | A change under 5% doesn't really hurt (Smita's call) |
| "A rise before" | in the 4 weeks before, more than 5% above usual | Every window is longer than 4 weeks, so a recent rise can't become "usual" |
| Enough history | at least half the window recorded | Otherwise: "not enough history" |

| Column | Meaning |
|---|---|
| `price_cent`, `valid_from`, `valid_to`, `days_long` | The drop: its price and when it ran (from the price changes table). |
| `prev_price_cent`, `next_price_cent` | The price just before and just after the drop. |
| `window_days` | The usual-price window used for this product (from its aisle or group). |
| `usual_price_cent` | Days-weighted median of the prices charged during the window before the drop. |
| `window_days_with_price` | How many days of that window had a recorded price. |
| `saving_vs_before_pct` | Saving compared with the price just before (what a "was" label would usually show). |
| `real_saving_pct` | Saving compared with the usual price. |
| `label` | below its usual price / about its usual price / above its usual price / not enough history. |
| `rise_before`, `rise_above_usual_pct`, `rise_before_on` | Whether, by how much, and when the price went more than 5% above usual in the 4 weeks before. Returning to normal after an earlier special doesn't count. |
| `afterwards` | back to the price before / higher than before / lower than before / still on / not seen after. |
| plus product and store labels | As in the price changes table. |

Reading it:
- **Which price is in the history matters.** If the history follows the regular price only, specials don't show up as
  drops, and this check only sees regular-price cuts. Notebook 06 step 4a tells us; record the answer here.
- **Describe, don't accuse.** "Dropped 17% from the week before, about the same as its usual price" is a fact.
  Why it happened isn't in the data, and a rise before a drop can have ordinary causes (e.g. a supplier increase).

---

## My basket (notebook 07, `analysis/basket/<name>_<day>/`)

Prices are the robot's snapshot for that day, specials and member prices included. Amounts are in dollars.

### Per store (`summary.csv`)

| Column | Meaning |
|---|---|
| store_name, vendor | The store and its chain |
| items_found | How many list items this store has a valid price for |
| items_missing | List items it doesn't have (or has no valid price for) |
| total_with_cards / total_without_cards | Cost of everything it has, with my loyalty cards / at the normal price |
| comparable_with_cards / comparable_without_cards | Cost of only the items **every** store has: the fair comparison |
| cards_save | How much my cards save on the fair comparison |
| comparable_at_till | The fair-comparison items at till prices: whole packs (loose food by weight), with my cards |
| rank | 1 = cheapest on the fair comparison |
| items_compared | How many items the fair comparison covers |

### Per item and store (`lines.csv`)

| Column | Meaning |
|---|---|
| item, mode | My list line; exact (one product) or flexible (cheapest that fits) |
| product, size | The product chosen at that store |
| rule | Which price was used (shelf, special or member) |
| shelf_price | Price of one pack as sold |
| unit_price, unit | Price per kg or per item, for flexible items compared that way |
| amount | How many units I want (e.g. 3 avocados) |
| cost / cost_without_cards | What this line costs me per unit (e.g. 3 of a 5-pack), with / without my cards |
| pack_contents | What one pack holds, as used for the price: a count (from the name, which wins over the size field), grams, or "sold by weight" |
| packs_to_buy | Whole packs to buy: counts round up; weights take the nearest pack, at least one (blank when sold loose by weight) |
| till_cost | What I'd pay at the till for this line: whole packs, or the weight I need |
| choices_here | How many products at this store fit the rule |

### Where the savings come from (`savings_breakdown.csv`, `savings_story.txt`)

| Column | Meaning |
|---|---|
| item, store_name, cost | An item every store stocks, and its cost at this store |
| cheapest_store, cost_at_cheapest | The cheapest store overall, and the item's cost there |
| extra_vs_cheapest | How much more the item costs here. Negative = this store is cheaper for it |

`savings_story.txt` says the same in plain words, store by store.

### Cheapest place for each item (`best_per_item.csv`)

One row per item: the store, product and cost where it's cheapest. Adding these up gives the "split shop" total.

## Build record (`processed/builds/<table>.json`, written by notebook 06)

A small note of what was built and from what, so slow steps can be skipped and notebook 08 knows what to read.
Names, counts, dates and chain decisions only, no prices.

| Entry | Meaning |
|---|---|
| version, list_size | Staples list version and how many products |
| history_folder | Which download day's history files were used |
| spells.from | Fingerprint of those files: count, total bytes, newest change. Different next time = rebuild |
| spells.summary | The price changes table's size and date range |
| check_day, check, reliability | Step 4a/4b results: which price the history follows, and each chain's verdict |
| use_chains, left_out | Chains used in the stories, and why others were left out |
| specials.from, drops, since | What the special check used (table, chains, start date, rules) and how many drops it checked |
| updated_at | When the record last changed (UTC) |

## Daily snapshot (`processed/daily_prices/snapshot_date=YYYY-MM-DD/prices.parquet`)

**One row = one product in one store on one day**, exactly as grocer.nz showed it, plus `snapshot_date` and
`collected_at`. Columns as in grocer.nz's price files: `original_price_cent` (regular), `sale_price_cent`
(special), `club_price_cent` (member), `multibuy_price_cent` + `multibuy_quantity`, and club multibuys.
How each chain uses these differs: see the plan's "What the data actually holds".
