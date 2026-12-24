---
name: revenue-per-employee
description: "Revenue, operating income and net income per employee of US-listed companies, from SEC filings and reported headcounts. Use when the user asks about revenue or profit per employee, headcount or workforce productivity, how headcount compares with growth, which companies earn more per person, or whether AI is showing up in output per worker."
---

# Revenue per employee

## Run the tool

The code is in the plugin's `code/benchmarks/` folder: `${CLAUDE_PLUGIN_ROOT}/code/benchmarks/per_employee.py` when that variable is set, otherwise `../../code/benchmarks/per_employee.py` relative to this skill's folder. It needs network access.

```
python3 -B <path>/per_employee.py [TICKER ...] [--years N] [--skip-10k-check] [--out FILE]
```

- No tickers: a default basket of large companies. `--years`: fiscal years of history (default 5).
- Do not use `--skip-10k-check` unless the user asks. It leaves the headcount unchecked.
- US filers reporting under US GAAP only. A 20-F filer such as TSM or ASML ends up in `errors`.

## Output

One JSON object: `tool`, `schema_version`, `generated_at`, `data`, `sources`, `errors`. `data` has one record per company:

- `ticker`, `cik`, `name`, `currency` (USD), `source` (SEC data URL).
- `employees`: `count`, `as_of`, `check`, `source`.
- `ttm`: `period_end`, `revenue`, `operating_income`, `net_income`, `employees`, `employees_as_of`, `headcount_lag_days`, and `revenue_per_employee`, `operating_income_per_employee`, `net_income_per_employee`. It can be `null`.
- `fiscal_years` (oldest first): `fiscal_year_end`, the three amounts, `employees`, the three per-employee figures, `revenue_per_employee_growth_pct`.

## Rules for reporting

- Every number comes from the JSON of this run. Never from memory, and never recalculated by hand. Rounding for display is fine.
- Check `errors` first and name what is missing. A `null` field is missing too, with or without an entry in `errors`. Never fill a gap.
- Give each figure's date (`period_end`, `employees_as_of`, `fiscal_year_end`) and source (SEC for money, stockanalysis.com for headcount).
- Flag `headcount_lag_days` when it is above zero: the headcount is that much older than the revenue period's end. A negative value means the count is newer.
- Flag any `employees.check` that does not start with `found_`. "Found" means the number appears near a word about staff in the filing, not that it was read and understood. Only the latest count is checked: say that the headcounts in `fiscal_years` are unchecked.
- Lead with the conclusion in plain words. Explain terms: TTM (trailing twelve months) is the latest four quarters added together.
- Say what the number does and does not show:
  - Companies define "employee" differently (full-time only, contractors left out). Compare a company with its own history first.
  - A ratio that rises because of layoffs differs from one that rises because of growth. Say which the headcounts show.
  - TTM over an older headcount flatters a company that is hiring, and understates one that is cutting.
  - A rising ratio alone does not show that AI caused it. Prices, demand, acquisitions and outsourcing move it too.
  - A bank's and a retailer's figures do not compare with a software company's.
- This is an indicator for context, not a buy or sell signal on its own.

## Update format

A compact table, then one or two sentences on what changed and what it may mean.

| Ticker | TTM revenue per employee | TTM to | Headcount (date) | Check | Last fiscal year growth |
|---|---|---|---|---|---|

Figures move only when a company files, a few times a year. For a dashboard, save the JSON with `--out`.
