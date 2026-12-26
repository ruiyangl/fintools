# The Valuation Framework

This file provides guidance to coding agents when working in this directory. The repository's own `AGENTS.md`, at the top, still applies.

`dcf.py` implements the DCF and reverse DCF of *Expectations Investing* (Rappaport and Mauboussin, revised edition). `history.py` works out returns on capital (ROIC and incremental ROIC) from past financial statements; it values nothing. Both use the Python standard library only.

- The comment at the top of `dcf.py` explains the method and every input.
- **The forecast is in amounts.** Each of the five lines (sales, operating profit, cash taxes, fixed- and working-capital investment) takes yearly amounts, a rate (the book's value driver), or both. `projection()` builds the amounts: a given amount wins for its year; any other year comes from the line's rate by the book's arithmetic. `build_rows()`, the valuation, reads only the amounts. Pass a source's projections as amounts; never convert them into rates (the old `projection_inputs` did, and was removed). A line with amounts and no rate ends the table at its last amount.
- **Two readouts beside the valuation**, which they never change ("WHAT GROWTH ADDS" at the top of `dcf.py`): `existing_business`, the value if the company only stood still on year 0's owner earnings, with what the forecast adds to it and how much of the price pays for growth; and `return_on_new_investment`, the return on incremental capital (ROIIC) the forecast implies. The first needs the optional `starting_` figures and is `null` without them; nothing is guessed from margins. With inflation in the continuing value, a return above the cost of capital is not enough to add value: the comment gives the break-even.
- `history.py` has the same command line as `dcf.py` (`--example`, `inputs.json`, `--json`, `--log-level`; logger `history`). The comment at its top defines its method, inputs and output. It takes its number checks and formatting from `dcf.py`.
- Example inputs: `python3 dcf.py --example`
- Report: `python3 dcf.py inputs.json` (add `--json` for machine-readable output)
- Logging, on stderr: `--log-level DEBUG|INFO|WARNING|ERROR` (default WARNING). DEBUG logs every row, INFO the answers, WARNING a negative value per share or no market-implied forecast period, ERROR an unreadable or rejected inputs file. stdout carries only the report or JSON. Logger name `dcf`, so tests see it through pytest's `--log-cli-level`.
- Tests use pytest, from this directory: `python3 -B -m pytest tests`
- One file: `python3 -B -m pytest tests/test_reverse_dcf.py` (files: `test_book_table_2_1`, `test_continuing_value`, `test_authors_spreadsheet`, `test_reverse_dcf`, `test_inputs`, `test_command_line`, `test_published_models`, `test_real_companies`, `test_real_companies_mid_year`, `test_existing_business`, `test_history`); by name: `-k reverse`
- Where pytest is not installed (many system Pythons refuse pip installs), run it through uv: `uv run --no-project --with pytest python -B -m pytest tests`
- A new test goes in the file for its group; numbers from the book or the spreadsheet go in `tests/figures.py`.
- Test logging (levels in `tests/util.py`): `--log-cli-level=INFO` shows each result against its published figure, `DEBUG` adds the inputs and commands, `WARNING` shows only results close to or outside their tolerance. Use `log` / `log_comparison` from `util.py` rather than `print`, which the tests' output capture swallows or mixes into the program's JSON.

The tests reproduce these sources exactly:
- the book's chapter 2 Summary Illustration (table 2.1);
- the four continuing value examples in the chapter 2 appendix;
- the authors' Domino's Pizza spreadsheet (Online Tutorial 8 on expectationsinvesting.com);
- the authors' first-edition Gateway spreadsheet (every cell, and its market-implied forecast period of 7 years);
- three DCF models published online, to full precision (`test_published_models`): Wall Street Prep's Quick Lesson (year end, with a share count), Wall Street Prep's Terminal Growth Rate template (`mid_year`) and Edward Bodmer's Proof of Timing (`year_end` and `mid_year_including_continuing_value`).

The spreadsheet cases compare against cached cell values with a relative tolerance of 1e-12 (`EXACT` in `util.py`). Only the numbers are copied into `figures.py`, with their URLs; the files themselves are not committed.

`test_real_companies` runs end to end on real companies. Management's projections from two SEC merger filings (NIC 2021, Pre-Paid Legal 2011) go in as amounts through the command line, and the values per share their banks published come out. Both banks discount at year end from a fiscal year end, as the book does. Their continuing value starts from free cash flow where the book's starts from NOPAT, so the tests take that difference off before comparing exactly, and separately check that the book's own value is within 1% of the bank's. Filings with stub periods or exit-multiple terminal values cannot be reproduced and were left out.

**Mid-year discounting** is the one option not from the book, added at the owner's request because most banks use it. The `discounting` input is `year_end` (the book, the default), `mid_year` (free cash flow at mid-year, continuing value at year end) or `mid_year_including_continuing_value`. Every test except `test_real_companies_mid_year` uses the default. That file checks `mid_year_including_continuing_value` end to end on Cornerstone Building Brands 2022: Centerview's own debt, cash and its one printed share count (133.7) for all nine prices of its grid. Eight are within their $0.25 rounding; all nine are within that plus the most the inputs' $1mm rounding can move a price ($0.071, worked out in `figures.py`). $20.50 ($0.154 out) is a strict xfail of the $0.25-only check. The other conventions miss every price by more than both. `mid_year` is checked exactly by Wall Street Prep's template in `test_published_models`.

`test_existing_business` checks the readouts against two papers by Mauboussin and Callahan: the steady-state values and the S&P 500 split of "What Does a Price-Earnings Multiple Mean?" (2014), and the full DCF and 14.4% ROIIC of "Return on Invested Capital" (2022), exhibit 21. `test_history` checks ROIC on Microsoft, Snowflake (both from the 2022 paper) and Home Depot (its 10-Ks), and ROIIC on that paper's illustration. The papers were read from third-party mirrors, because the official copies refused automated fetches.

**The share count is an input, never calculated.** `shares_outstanding` is one number taken from a filing: the diluted weighted average shares from the latest 10-Q or 10-K (the company has already counted its options there), or in a loss year the cover-page count plus restricted stock units. The owner decided against a share calculation module (treasury stock method) in `dcf.py` or the tests. Options must not also go into `debt`, or they count twice.

**Share counts are never fitted in a test.** Every count comes from the source and is entered as a number: disclosed (NIC, Pre-Paid Legal, Quick Lesson, Gateway) or, for Cornerstone, the board book's printed 133.7 for every price. Tests do no share arithmetic. Sources that stop at enterprise value (Wall Street Prep's Terminal Growth Rate, Bodmer) are compared at enterprise value. Ultratech 2017 was dropped: BofA did not disclose its count and a single count from one end of its range misses the other end by more than the rounding.

Every change must keep them passing.

Rules for the script:
- **Keep it small and faithful to the book.** A larger general-purpose engine was rejected as too complex; it was deleted, and survives only in the git history (`archive/dcf-v1-2026-11-11/`). Do not add modes, options or diagnostics nobody asked for, and do not bring the old engine back or build on it. There are two exceptions, both asked for by the owner: the `discounting` option, whose default stays the book's, and the two readouts of what growth adds.
- New behaviour follows the book's formulas and gets a test taken from a worked example in the book or the authors' tutorials.

Owner's decisions of 2026-12-25, with their reasons:
- **The existing-business and return-on-new-investment readouts were asked for by the owner**, as an exception to "no diagnostics nobody asked for". They show whether reinvestment adds value.
- **A separate valuation script that takes ROIC as an input was rejected.** `dcf.py`'s drivers already imply a return on new investment, so it would be a second engine for the same sum.
- **A readout of the ROIC the price implies was rejected as ill-conditioned**: value barely moves between one high ROIC and another, so a small change in price would swing the answer widely.
- **Maintenance capex is an input, never estimated.** Give `starting_maintenance_capex` only where the company discloses it. A coded Greenwald estimate (capex minus average net PP&E / sales x change in sales) was checked against two companies that disclose maintenance capex, and the owner rejected it: for fiscal 2025, in $ millions, it gave about -25 for MPLX against 288 disclosed, and about 807 for Live Nation against 125 disclosed. Depreciation was also far from both (1,351 and 639), so taking maintenance capex to equal depreciation when none is given is an assumption, not an estimate, and the report says so. Do not add an estimate back without new evidence.
- **Buffett's Scott Fetzer example of owner earnings (1986 letter) is not a test**, because the letter prints neither maintenance capex nor the owner earnings total as a number.
