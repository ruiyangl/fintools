"""Tests of per_employee.py. No network: facts are built by hand or read from fixtures/nvda.json.

fixtures/nvda.json is a trimmed copy, values unchanged, of
https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json and the employees table of
https://stockanalysis.com/stocks/nvda/employees/, both fetched 2026-12-23.
"""

import json
from datetime import date
from pathlib import Path

import pytest

import common
import per_employee as pe

FIXTURE = Path(__file__).parent / "fixtures" / "nvda.json"


def fact(start, end, val, filed="2026-01-01", form="10-K"):
    return {"start": start, "end": end, "val": val, "filed": filed, "form": form}


def gaap(**tags):
    return {tag: {"units": {"USD": facts}} for tag, facts in tags.items()}


def periods(*rows):
    return {(date.fromisoformat(start), date.fromisoformat(end)): value for start, end, value in rows}


# ---- facts ----------------------------------------------------------------------------------------------------


def test_tag_periods_keeps_the_latest_filing_of_a_restated_period():
    facts = [
        fact("2024-01-01", "2024-12-31", 110, filed="2026-02-01"),  # restated, listed first
        fact("2024-01-01", "2024-12-31", 100, filed="2025-02-01"),
        {"end": "2024-12-31", "val": 5, "filed": "2025-02-01"},  # a balance, not a period
    ]
    assert pe.tag_periods(gaap(Revenues=facts), "Revenues") == periods(("2024-01-01", "2024-12-31", 110))
    assert pe.tag_periods(gaap(), "Revenues") == {}


def test_tag_periods_leaves_out_rolling_years_filed_in_a_10q():
    facts = [
        fact("2025-01-01", "2025-12-31", 40),
        fact("2025-10-01", "2026-09-30", 55, form="10-Q"),  # twelve months in a 10-Q: not a fiscal year
        fact("2026-01-01", "2026-09-30", 45, form="10-Q"),  # year to date: kept
    ]
    assert pe.tag_periods(gaap(NetIncomeLoss=facts), "NetIncomeLoss") == periods(
        ("2025-01-01", "2025-12-31", 40), ("2026-01-01", "2026-09-30", 45)
    )


def test_merged_periods_follows_a_tag_change():
    us_gaap = gaap(
        SalesRevenueNet=[fact("2017-01-01", "2017-12-31", 70), fact("2018-01-01", "2018-12-31", 80)],
        RevenueFromContractWithCustomerExcludingAssessedTax=[fact("2019-01-01", "2019-12-31", 90)],
    )
    assert pe.merged_periods(us_gaap, pe.REVENUE_TAGS) == periods(
        ("2017-01-01", "2017-12-31", 70), ("2018-01-01", "2018-12-31", 80), ("2019-01-01", "2019-12-31", 90)
    )


def test_merged_periods_takes_total_revenue_over_a_part_of_it():
    # Walmart, fiscal 2026: contract revenue 706,413 + membership and other income 6,750 = total 713,163.
    us_gaap = gaap(
        RevenueFromContractWithCustomerExcludingAssessedTax=[fact("2025-02-01", "2026-01-31", 706_413)],
        Revenues=[fact("2025-02-01", "2026-01-31", 713_163)],
    )
    assert pe.merged_periods(us_gaap, pe.REVENUE_TAGS) == periods(("2025-02-01", "2026-01-31", 713_163))


def test_annual_periods_takes_52_and_53_week_years_oldest_first():
    found = pe.annual_periods(periods(
        ("2023-01-30", "2024-01-28", 2),  # 363 days
        ("2022-01-30", "2023-02-04", 1),  # 370 days: a 53-week year
        ("2024-01-29", "2024-10-27", 9),  # nine months
    ))  # fmt: skip
    assert [value for _, _, value in found] == [1, 2]


def test_ttm_with_year_to_date():
    # 100 (year) + 60 (nine months) - 45 (the same nine months a year before) = 115.
    # The quarters are ignored: only periods starting with the fiscal year are year to date.
    data = periods(
        ("2025-01-01", "2025-12-31", 100),
        ("2025-01-01", "2025-09-30", 45),
        ("2026-01-01", "2026-03-31", 15),
        ("2026-01-01", "2026-09-30", 60),
        ("2026-07-01", "2026-09-30", 25),
    )
    assert pe.trailing_twelve_months(data) == (115, date(2026, 9, 30))


def test_ttm_without_year_to_date_is_the_fiscal_year():
    data = periods(("2025-01-01", "2025-12-31", 100), ("2025-10-01", "2025-12-31", 30))
    assert pe.trailing_twelve_months(data) == (100, date(2025, 12, 31))


def test_ttm_is_none_when_it_cannot_be_built():
    data = periods(("2025-01-01", "2025-12-31", 100), ("2026-01-01", "2026-06-30", 60))  # no prior half year
    assert pe.trailing_twelve_months(data) is None
    assert pe.trailing_twelve_months(periods(("2026-01-01", "2026-06-30", 60))) is None


def test_ttm_across_52_and_53_week_years():
    # A 53-week year ending 2024-02-03, then 26 weeks of the next: 530 + 280 - 250 = 560.
    data = periods(
        ("2023-01-29", "2024-02-03", 530),
        ("2023-01-29", "2023-07-29", 250),
        ("2024-02-04", "2024-08-03", 280),
    )
    assert pe.trailing_twelve_months(data) == (560, date(2024, 8, 3))


# ---- employees ------------------------------------------------------------------------------------------------


def test_parse_employee_history():
    page = (
        "<tr><!--[--><td class='a'>Dec 31, 2024</td><!--]--><td>1,200</td></tr>"
        "<tr><td>Dec 31, 2025</td><td class='b'>1,500</td></tr>"
    )
    assert pe.parse_employee_history(page) == [(date(2025, 12, 31), 1500), (date(2024, 12, 31), 1200)]
    assert pe.parse_employee_history("<p>no table</p>") == []


def test_count_spellings():
    assert pe.count_spellings(42_000) == ["42,000", "42000"]
    assert pe.count_spellings(2_100_000) == ["2,100,000", "2100000", "2.1 million"]
    assert pe.count_spellings(1_576_000) == ["1,576,000", "1576000"]  # not a round number of millions


@pytest.mark.parametrize("text", [
    "we had approximately 42,000 employees in 36 countries",
    "Our headcount was 42000.",
    "Employees 42,000, of whom half are engineers",
    "we employ 42,000, up from 36,000",
    "approximately 42,000+ people",
])  # fmt: skip
def test_count_in_text_finds_a_stated_count(text):
    assert pe.count_in_text(text, 42_000)


@pytest.mark.parametrize("text", [
    "we had 142,000 employees",
    "we had 42,000,000 shares held by employees",
    "employees received $1,042,000",
    "employee costs of 42,000.5",
    "42,000 square feet. " + "x" * 100 + " Our employees",
    "we had 36,000 employees",
])  # fmt: skip
def test_count_in_text_rejects_other_numbers(text):
    assert not pe.count_in_text(text, 42_000)


def test_count_in_text_reads_millions():
    assert pe.count_in_text("we employed approximately 2.1 million associates", 2_100_000)


def test_employees_as_of_takes_the_nearest_count_within_45_days():
    history = [(date(2026, 1, 31), 30), (date(2025, 12, 31), 20), (date(2024, 12, 31), 10)]
    assert pe.employees_as_of(history, date(2025, 12, 28)) == 20
    assert pe.employees_as_of(history, date(2025, 2, 10)) == 10  # 41 days
    assert pe.employees_as_of(history, date(2025, 6, 30)) is None


def test_filing_for_count():
    recent = {
        "form": ["8-K", "10-Q", "10-Q", "10-K"],
        "reportDate": ["2026-10-30", "2026-09-30", "2026-06-30", "2025-12-31"],
        "accessionNumber": ["a", "b", "c", "d"],
        "primaryDocument": ["a.htm", "b.htm", "c.htm", "d.htm"],
    }
    assert pe.filing_for_count(recent, date(2026, 9, 30)) == ("10-Q", "b", "b.htm")
    assert pe.filing_for_count(recent, date(2025, 12, 31)) == ("10-K", "d", "d.htm")
    assert pe.filing_for_count(recent, date(2026, 12, 15)) == ("10-K", "d", "d.htm")  # no filing for that date
    assert pe.filing_for_count({column: [] for column in recent}, date(2026, 9, 30)) is None


# ---- one company ----------------------------------------------------------------------------------------------


def test_percent_change_and_ratio():
    assert common.percent_change(150, 100) == pytest.approx(50)
    assert common.percent_change(1, 0) is None
    assert common.percent_change(None, 1) is None
    assert common.ratio(10, 4) == 2.5
    assert common.ratio(10, 0) is None
    assert common.ratio(None, 4) is None


def company_facts():
    # Revenue: 2024 1000, 2025 1800. First half: 2025 800, 2026 1100. TTM = 1800 + 1100 - 800 = 2100.
    # Net income has no first half of 2025, so its TTM cannot be built. No operating income at all.
    revenue = [
        fact("2024-01-01", "2024-12-31", 1000),
        fact("2025-01-01", "2025-12-31", 1800),
        fact("2025-01-01", "2025-06-30", 800, form="10-Q"),
        fact("2026-01-01", "2026-06-30", 1100, form="10-Q"),
    ]
    income = [fact("2025-01-01", "2025-12-31", 180), fact("2026-01-01", "2026-06-30", 110, form="10-Q")]
    return {"entityName": "Example Inc.", "facts": {"us-gaap": gaap(Revenues=revenue, NetIncomeLoss=income)}}


def test_company_result_end_to_end():
    history = [(date(2025, 12, 31), 12), (date(2024, 12, 31), 10)]
    result = pe.company_result("EX", 7, company_facts(), history, "found_in_10k")
    assert result["employees"]["count"] == 12
    first, second = result["fiscal_years"]
    assert first["revenue_per_employee"] == 100  # 1000 / 10
    assert first["revenue_per_employee_growth_pct"] is None
    assert second["revenue_per_employee"] == 150  # 1800 / 12
    assert second["revenue_per_employee_growth_pct"] == pytest.approx(50)
    assert second["net_income_per_employee"] == 15
    assert second["operating_income"] is None and second["operating_income_per_employee"] is None
    ttm = result["ttm"]
    assert (ttm["period_end"], ttm["revenue"], ttm["revenue_per_employee"]) == ("2026-06-30", 2100, 175)
    assert ttm["net_income"] is None and ttm["net_income_per_employee"] is None
    assert ttm["headcount_lag_days"] == 181


@pytest.mark.parametrize(("facts", "history"), [
    ({"facts": {"ifrs-full": {}}}, [(date(2025, 12, 31), 1)]),
    (company_facts(), []),
])  # fmt: skip
def test_company_result_refuses_missing_data(facts, history):
    with pytest.raises(ValueError):
        pe.company_result("EX", 7, facts, history, "not_checked")


def test_nvda_real_data():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    history = pe.parse_employee_history(fixture["employees_page"])
    assert history[0] == (date(2026, 1, 25), 42_000)
    ttm = pe.company_result("NVDA", 1045810, fixture["facts"], history, "not_checked")["ttm"]
    # FY2026 revenue 215,938M + nine months of FY2027 293,681M - nine months of FY2026 147,811M = 361,808M.
    assert ttm["period_end"] == "2026-10-25"
    assert ttm["revenue"] == 361_808_000_000
    # 120,067M + 183,297M - 77,107M
    assert ttm["net_income"] == 226_257_000_000
    # stockanalysis.com published $8,614,476 revenue per employee on 2026-12-23.
    assert ttm["revenue_per_employee"] == pytest.approx(8_614_476, rel=0.005)


# ---- command line ---------------------------------------------------------------------------------------------


def test_command_line_envelope_and_errors(monkeypatch, capsys, tmp_path):
    def fetch_json(url, **_):
        if url == pe.TICKERS_URL:
            return {"0": {"ticker": "EX", "cik_str": 7}, "1": {"ticker": "BAD", "cik_str": 8}}
        if url == pe.FACTS_URL.format(cik=8):
            raise OSError("boom")
        if url == pe.SUBMISSIONS_URL.format(cik=7):
            recent = {"form": ["10-K"], "reportDate": ["2025-12-31"],
                      "accessionNumber": ["0-1"], "primaryDocument": ["k.htm"]}  # fmt: skip
            return {"filings": {"recent": recent}}
        return company_facts()

    def fetch(url, **_):
        if url.startswith("https://stockanalysis.com"):
            return "<td>Dec 31, 2025</td><td>12,000</td>"
        return "<p>We had 12,000 employees.</p>"

    monkeypatch.setattr(pe, "fetch_json", fetch_json)
    monkeypatch.setattr(pe, "fetch", fetch)
    out = tmp_path / "out.json"
    assert pe.main(["ex", "bad", "nope", "--out", str(out)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == json.loads(out.read_text(encoding="utf-8"))
    assert set(result) == {"tool", "schema_version", "generated_at", "data", "sources", "errors"}
    assert result["tool"] == "per_employee"
    assert [entry["ticker"] for entry in result["data"]] == ["EX"]
    assert result["data"][0]["employees"]["check"] == "found_in_10k"
    assert [error["item"] for error in result["errors"]] == ["BAD", "NOPE"]


def test_command_line_fails_when_nothing_can_be_fetched(monkeypatch, capsys):
    def fail(url, **_):
        raise OSError("no network")

    monkeypatch.setattr(pe, "fetch_json", fail)
    assert pe.main(["EX"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["data"] == [] and result["errors"][0]["item"] == "SEC ticker list"
