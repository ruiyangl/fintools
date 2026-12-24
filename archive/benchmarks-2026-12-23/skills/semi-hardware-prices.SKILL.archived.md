---
name: semi-hardware-prices
description: "Current memory (DRAM and NAND) spot, contract and SSD street prices, and GPU rental prices per hour. Use when the user asks about DRAM or NAND prices, spot or contract prices, the memory price trend or cycle, GPU rental or compute prices, or wants a daily semiconductor price update."
---

# Semiconductor hardware prices

## Run the tool

The code is in the plugin's `code/benchmarks/` folder: `${CLAUDE_PLUGIN_ROOT}/code/benchmarks/semi_prices.py` when that variable is set, otherwise `../../code/benchmarks/semi_prices.py` relative to this skill's folder. It needs network access.

```
python3 -B <path>/semi_prices.py [--sources trendforce,vast,ornn] [--out FILE]
```

- The default is `trendforce,vast`.
- `ornn` is not run by default: Ornn's terms forbid automated use without a written agreement. Add it only if the owner says they have permission. Without that, never add it to a scheduled or automated run.
- TrendForce's terms also restrict automated collection and reproduction. Whether to use it is the owner's open decision: say so before setting up a scheduled run.

## Output

One JSON object: `tool`, `schema_version`, `generated_at`, `data`, `sources`, `errors`. `data.prices` is one flat list. `data.futures` has `available` and `note`.

- Every record: `source`, `kind`, `item`, `unit`, `as_of`, `price`, `age_days`.
- `trendforce` (`kind` "spot", "contract" or "street"): also `section`, `section_id`, `change_pct` (may be `null`), `values` (every numeric column).
- `vast.ai` (`kind` "marketplace_asks"): `price` is the median ask, with `low`, `high`, `offers`.
- `ornn` (`kind` "rental_index"): also `change_1d_pct`, `change_7d_pct`, `change_30d_pct`, `low_90d`, `high_90d`, `history_days`.

## Rules for reporting

- Every number comes from the JSON of this run. Never from memory, and never recalculated by hand. Rounding for display is fine.
- Check `errors` first and name what is missing. Never fill a gap.
- Give each figure's date (`as_of`) and source. Credit each source with its name and page URL: the TrendForce page (`https://www.trendforce.com/price` or `/price/flash`), vast.ai (`https://vast.ai`), Ornn (`https://data.ornn.com`).
- Flag stale records by `age_days`. Some spot tables are more than a week old and contract tables months old. Never present them as today's price.
- `change_pct` is the change TrendForce prints for its own table, over that table's update period. Do not call it a daily change. The tool keeps no history.
- Lead with the conclusion in plain words. Explain terms:
  - Spot price: a one-off purchase for immediate delivery. Contract price: agreed between chip makers and large buyers for a period.
  - Rental index: an average built from actual rentals. Asking price: what a seller wants, which nobody may pay.
- Say what the numbers do and do not show:
  - Spot is a thin market. It tends to lead contract prices, and it overshoots them.
  - vast.ai prices are asks from a few listings. `offers` is not a count of independent sellers.
  - No futures price is available. Say so; do not imply one.
- These are indicators for context, not buy or sell signals on their own.

## Daily update format

A compact table of the key rows, then one or two sentences on what changed. Key rows: DDR5 and DDR4 spot, the DRAM contract rows, NAND wafer spot, and each GPU type.

| Item | Kind | Price (unit) | Change | As of (age) | Source |
|---|---|---|---|---|---|

For a change the JSON does not give, such as a vast.ai price against yesterday, show both runs' figures and dates if an earlier saved file exists; do not work out a percentage. For a dashboard, save the JSON with `--out`, keeping the terms above in mind.
