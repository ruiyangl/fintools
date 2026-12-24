# The benchmark trackers (archived)

**Archived on 2026-12-23, the day it was written.** The owner decided not to keep scripts or skills for these benchmarks: agents look the figures up at the sources listed in the repository's top `AGENTS.md`. The code is kept here in case a dashboard needs it later. Nothing checks this folder: it is outside `code/`, so lint, the complexity check, the tests and CI do not cover it. Everything below describes the code as it was when it lived in `code/benchmarks/`, with 61 tests passing.

To bring it back: move the Python files and `tests/` to `code/benchmarks/`, add `"benchmarks"` to `paths` in `[tool.complexipy]` and `common`, `per_employee`, `semi_prices` to `known-first-party` in `code/pyproject.toml`, run `make` from `code/`, and compare a live run with the sources again, since pages change. `skills/` here holds the two skills' instructions, renamed so no plugin loads them. Settle the open questions at the end of this file first, above all the sources' terms of use.

Small, single-purpose trackers of market benchmarks the owner watches going into 2027. Each tool is one file, uses the Python standard library only, and prints one JSON envelope:

- `tool`, `schema_version`, `generated_at` (UTC), `data`, `sources` (what was read) and `errors`.
- A source or item that fails goes to `errors` with the reason and is left out of `data`. It is never filled in.
- A figure a company does not report is `null` in its record. That makes no entry in `errors`.

The top of each file explains its method, sources and limits. Read it before changing the file.

## The tools

```
python3 -B per_employee.py [TICKER ...] [--years N] [--skip-10k-check] [--out FILE]
python3 -B semi_prices.py [--sources trendforce,vast,ornn] [--out FILE]
```

- `per_employee.py`: revenue, operating income and net income per employee of US filers. No tickers means a default basket; `--years` defaults to 5.
- `semi_prices.py`: DRAM and NAND spot, contract and street prices, and GPU rental per hour. `--sources` defaults to `trendforce,vast`.

Each needs network access. Exit status is 0 when at least one record was produced, even with entries in `errors`.

## Tests

From `code/`: `make test MODULE=benchmarks`. From this directory: `python3 -B -m pytest tests`, or without pytest installed, `uv run --no-project --with pytest python -B -m pytest tests`. Tests use no network. `make lint` and `make complexity` apply here too.

## Layout

```
benchmarks/
  AGENTS.md                 this file
  common.py                 fetching, the JSON envelope, shared arithmetic
  per_employee.py           revenue and profit per employee
  semi_prices.py            memory and GPU rental prices
  tests/
    conftest.py             makes the module's files importable
    test_per_employee.py
    test_semi_prices.py
    fixtures/               trimmed copies of fetched pages and data
```

## Adding a tool

- One file here, one test file in `tests/`, and a skill in `skills/`.
- Shared helpers go in `common.py`.
- Keep parsing and calculation in pure functions, separate from fetching, so tests need no network.
- Standard library only.
- Before calling it done, compare a live run with an independently published figure.
- Read the source's terms of use before fetching from it, and record what they say.

## Recorded decisions and facts

Do not reopen these without new evidence.

- **Scope** (owner, 2026-12-23): these tools are lightweight and separate from the rest of the codebase, with simple correctness tests, not the depth of verification used in `valuation/`. They still pass the repository's lint, complexity and test checks.

Data-source research, dated 2026-12-23:

- **Revenue and profit**: SEC XBRL company facts (primary, free). `www.sec.gov` refuses a user agent with no e-mail address. The default is a placeholder; set `SEC_USER_AGENT` to a real contact, as the SEC's fair-access policy asks.
- **Employee counts**: in practice there is no XBRL tag (only a handful of filers use `dei:EntityNumberOfEmployees`). Reading the count from 10-K text by pattern failed for 4 of 13 companies tried (AMZN, TSLA, IBM, WMT) and returned a wrong number for one with no warning, so it was rejected as the source. The count comes from stockanalysis.com, and the tool confirms the number appears in the matching SEC filing (`employees.check`). Only the latest count is checked; the counts in `fiscal_years` are not. Also tried: Yahoo Finance's API (HTTP 429) and macrotrends (HTTP 403).
- **Validation run** on the default basket: TTM revenue per employee equalled stockanalysis's published figure for 14 of 16 companies. JPM differs (+6.5%) because stockanalysis subtracts the provision for credit losses from revenue. ADBE differs (−2.5%) because the SEC's XBRL data lagged a newer quarter. Net income per employee differs by up to about 2% for TSLA, ORCL, JPM and ACN because `NetIncomeLoss` is not always net income to common shareholders (Accenture tags it including noncontrolling interests). IBM's headcount check stays `not_found_in_10k` (the filing states it in thousands, in an exhibit).
- **Memory prices**: TrendForce's public price pages. On the day checked, only the DRAM spot block had been refreshed that day; module, GDDR and NAND spot blocks were 9 days old and contract blocks about two months old. Hence `age_days`. Bulk history and downloads are paid.
- **TrendForce terms** (read 2026-12-23): personal, non-commercial use only; no reproducing or distributing content, and no crawlers or similar collection tools, without written consent; authorized reproduction must show the source name and page URL.
- **GPU rental**: Ornn's free index API is the best free daily index based on transactions, but its Terms of Use (section 6A, read 2026-12-23) forbid automated use without a written agreement, so it is opt-in. Do not put it back in the default. vast.ai's marketplace asking prices are the default GPU source: a small sample of listings, not transactions. Silicon Data and Compute Desk publish indices on web pages (not wired in; terms not checked).
- **Not checked**: the terms of vast.ai and stockanalysis.com.
- **Futures**: as of that date there is no free, live, exchange-traded futures price for DRAM or GPUs. CME's GPU rental index futures are reported, not confirmed, as delayed to January 2027; ICE has published specs with no listing date; Ornn's forward curve is paid; crypto "DRAM" perpetuals track a memory-stock ETF. TrendForce contract prices are the nearest free forward-looking figures. Re-check when CME or ICE list compute futures, and update `FUTURES_NOTE`.

## Open questions for the owner

1. Keep fetching TrendForce? Ask Ornn and TrendForce for permission? Their terms restrict what these tools do or could do.
2. Settled (owner, 2026-12-23): the test fixtures, which hold small excerpts of TrendForce pages and stockanalysis markup, are committed to this public repository as they are. The owner was told that TrendForce's terms forbid reproducing its content.
3. Set a real `SEC_USER_AGENT`.
