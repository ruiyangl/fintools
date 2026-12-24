"""Revenue and profit per employee of US-listed companies, from primary filings.

WHAT IT MEASURES
    revenue, operating income and net income, each divided by the number of employees. A rising figure means a
    company earns more with each person it employs.

    Two versions are reported, because they answer different questions:

    fiscal_years   A full fiscal year's revenue or profit over the headcount at that year's end. Numerator and
                   denominator are from the same annual report, so years compare cleanly. Updates once a year.
    ttm            The trailing twelve months (latest fiscal year + the year to date - the same year-to-date
                   period a year earlier) over the LATEST REPORTED headcount. More current, but the headcount
                   is older than the revenue (`headcount_lag_days` says by how much), so a company that is
                   hiring looks more productive than it is, and one that is cutting looks less.

WHERE THE NUMBERS COME FROM
    Revenue and profit: the SEC's XBRL "company facts" API (data.sec.gov), the numbers each company tagged in
    its own 10-K and 10-Q filings. Free, no key, updated as filings arrive. Where a company tags both total
    revenue and a part of it for the same period (Walmart: total revenues and revenue from contracts, which
    leaves out membership and other income), the total is used. Net income is the NetIncomeLoss tag, normally
    the parent company's share before preferred dividends, so it is above "net income to common shareholders"
    for a company with preferred stock; some companies (Accenture) tag it including noncontrolling interests.
    A bank's revenue is total net revenue, before the provision for credit losses.

    Employees: companies state headcount once a year, in the text of the 10-K, with no XBRL tag. The count is
    read from stockanalysis.com's employees page (a secondary source; its terms of use have not been checked),
    then checked against the primary one: the tool looks for that exact number beside a word such as
    "employees" in the 10-K or 10-Q for the period the count is dated at (some companies report it quarterly),
    or else in the latest 10-K. `employees.check` is "found_in_10k", "found_in_10q", "not_found_in_10k",
    "not_found_in_10q" (some companies put the count in an exhibit or round it differently: read the filing
    before relying on it) or "not_checked".

LIMITS
    US filers that report under US GAAP only (no 20-F filers such as TSM or ASML). Headcount is annual, so the
    figures move only when a company files: running this daily shows a change a few times a year per company.
    Definitions of "employee" differ between companies (full-time only, contractors left out, and so on):
    compare a company with its own past before comparing companies.

USAGE
    python3 -B per_employee.py                      the default basket
    python3 -B per_employee.py NVDA MSFT            chosen tickers
    python3 -B per_employee.py --years 8 --out per_employee.json
"""

import argparse
import html
import re
from datetime import date, datetime, timedelta
from http.client import HTTPException

from common import SEC_AGENT, emit, envelope, fetch, fetch_json, percent_change, ratio

DEFAULT_TICKERS = [
    "NVDA", "MSFT", "GOOGL", "META", "AMZN", "AAPL", "TSLA",  # the largest technology companies
    "ORCL", "CRM", "ADBE", "NOW", "PLTR",  # software
    "IBM", "ACN",  # services, where revenue follows headcount most closely
    "JPM", "WMT",  # a bank and a retailer, for contrast
]  # fmt: skip

# XBRL tags, preferred first: totals before parts. A company may change tag over the years; see merged_periods().
REVENUE_TAGS = [
    "RevenuesNetOfInterestExpense",
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
]
NET_INCOME_TAGS = ["NetIncomeLoss", "ProfitLoss"]
OPERATING_INCOME_TAGS = ["OperatingIncomeLoss"]
MEASURES = {"revenue": REVENUE_TAGS, "operating_income": OPERATING_INCOME_TAGS, "net_income": NET_INCOME_TAGS}

SEC_PAUSE = 0.15  # seconds between SEC requests; the SEC allows 10 a second
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
EMPLOYEES_URL = "https://stockanalysis.com/stocks/{ticker}/employees/"

# What a fetch and the reading of its answer can raise: network and HTTP faults, and unexpected content.
FETCH_ERRORS = (OSError, HTTPException, ValueError, KeyError)
ONE_DAY = timedelta(days=1)
EMPLOYEE_WORDS = r"(?:employ|people|associates|team members|workforce|colleagues|headcount|staff|personnel)"


# ---- revenue and profit from XBRL facts -------------------------------------------------------------------


def tag_periods(us_gaap, tag):
    """{(start, end): value} for one tag's USD facts. A period filed more than once keeps its latest filing.

    Twelve-month figures from a 10-Q are left out: they are rolling years (Amazon files them), not fiscal years.
    """
    latest = {}
    for fact in us_gaap.get(tag, {}).get("units", {}).get("USD", []):
        if "start" not in fact:
            continue
        key = (date.fromisoformat(fact["start"]), date.fromisoformat(fact["end"]))
        if is_full_year(*key) and fact.get("form", "").startswith("10-Q"):
            continue
        if key not in latest or fact["filed"] >= latest[key][0]:
            latest[key] = (fact["filed"], fact["val"])
    return {key: value for key, (_, value) in latest.items()}


def merged_periods(us_gaap, tags):
    """One {(start, end): value} from several tags that name the same measure.

    Period by period, the first tag in `tags` that has it wins; later tags fill the periods it lacks. So a
    company that changed tag still has a full history, and a total is preferred to a part of it.
    """
    merged = {}
    for tag in tags:
        for key, value in tag_periods(us_gaap, tag).items():
            merged.setdefault(key, value)
    return merged


def is_full_year(start, end):
    """Whether the period is a year long: 350 to 380 days, which admits 52- and 53-week years."""
    return 350 <= (end - start).days <= 380


def annual_periods(periods):
    """The full fiscal years in `periods`, oldest first."""
    years = [(start, end, value) for (start, end), value in periods.items() if is_full_year(start, end)]
    return sorted(years, key=lambda year: year[1])


def trailing_twelve_months(periods):
    """(value, period_end) for the twelve months to the latest reported date, or None if it cannot be built.

    latest fiscal year + year to date - the same year-to-date period one year earlier. With nothing filed
    since the latest fiscal year, that year is the answer.
    """
    years = annual_periods(periods)
    if not years:
        return None
    year_start, year_end, year_value = years[-1]
    to_date = [
        (end, value)
        for (start, end), value in periods.items()
        if end > year_end and abs((start - (year_end + ONE_DAY)).days) <= 7
    ]
    if not to_date:
        return year_value, year_end
    end, value = max(to_date)
    a_year_before = end - timedelta(days=365)
    earlier = [
        prior_value
        for (start, prior_end), prior_value in periods.items()
        if abs((start - year_start).days) <= 7 and abs((prior_end - a_year_before).days) <= 10
    ]
    if not earlier:
        return None
    return year_value + value - earlier[0], end


# ---- employees ---------------------------------------------------------------------------------------------


def parse_employee_history(page):
    """[(date, count)] newest first, from stockanalysis.com's employees page."""
    page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    rows = re.findall(r"<td[^>]*>\s*([A-Z][a-z]{2} \d{1,2}, \d{4})\s*</td>\s*<td[^>]*>\s*([\d,]+)\s*</td>", page)
    history = [(datetime.strptime(day, "%b %d, %Y").date(), int(count.replace(",", ""))) for day, count in rows]
    return sorted(set(history), reverse=True)


def count_spellings(count):
    """The ways a filing may write the count: 42,000 or 42000, and 2.1 million for a round number of millions."""
    spellings = [f"{count:,}", str(count)]
    if count >= 1_000_000 and count % 100_000 == 0:
        spellings.append(f"{count / 1_000_000:g} million")
    return spellings


def count_in_text(text, count):
    """Whether `text` states `count` within 80 characters of a word about staff."""
    number = "|".join(re.escape(spelling) for spelling in count_spellings(count))
    number = rf"(?<!\d)(?<!\d[,.])(?:{number})(?!\d|[,.]\d)"
    pattern = rf"{EMPLOYEE_WORDS}.{{0,80}}?{number}|{number}.{{0,80}}?{EMPLOYEE_WORDS}"
    return re.search(pattern, text, flags=re.I | re.S) is not None


def filing_text(page):
    """A filing's HTML as plain text with single spaces."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def employees_as_of(history, day, within=45):
    """The count dated nearest to `day` and within `within` days of it, or None."""
    near = [(abs((counted_on - day).days), count) for counted_on, count in history]
    near = [entry for entry in near if entry[0] <= within]
    return min(near, key=lambda entry: entry[0])[1] if near else None


# ---- one company -------------------------------------------------------------------------------------------


def per_employee(amounts, employees):
    return {f"{name}_per_employee": ratio(amount, employees) for name, amount in amounts.items()}


def fiscal_year_rows(measures, history, years):
    """One row per fiscal year, oldest first: the amounts, the headcount at year end, and the ratios."""
    by_end = {}
    for name, periods in measures.items():
        for _, end, value in annual_periods(periods):
            by_end.setdefault(end, dict.fromkeys(measures))[name] = value
    rows = []
    for end in sorted(by_end)[-years:]:
        employees = employees_as_of(history, end)
        rows.append({"fiscal_year_end": end.isoformat(), **by_end[end], "employees": employees,
                     **per_employee(by_end[end], employees)})  # fmt: skip
    for previous, row in zip([{}, *rows], rows):
        row["revenue_per_employee_growth_pct"] = percent_change(
            row["revenue_per_employee"], previous.get("revenue_per_employee")
        )
    return rows


def ttm_row(measures, history):
    """The trailing-twelve-month amounts over the latest reported headcount, or None without revenue or headcount."""
    revenue = trailing_twelve_months(measures["revenue"])
    if revenue is None or not history:
        return None
    period_end = revenue[1]
    amounts = {}
    for name, periods in measures.items():
        result = trailing_twelve_months(periods)
        amounts[name] = result[0] if result and result[1] == period_end else None
    counted_on, employees = history[0]
    return {"period_end": period_end.isoformat(), **amounts, "employees": employees,
            "employees_as_of": counted_on.isoformat(), "headcount_lag_days": (period_end - counted_on).days,
            **per_employee(amounts, employees)}  # fmt: skip


def company_result(ticker, cik, facts, history, check, years=5):
    """The JSON entry for one company, from its SEC facts and its employee history. Fetches nothing."""
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    measures = {name: merged_periods(us_gaap, tags) for name, tags in MEASURES.items()}
    if not measures["revenue"]:
        raise ValueError("no US GAAP revenue in USD in the SEC's XBRL facts (a 20-F or non-USD filer?)")
    if not history:
        raise ValueError("no employee history found")
    counted_on, employees = history[0]
    return {
        "ticker": ticker,
        "cik": cik,
        "name": facts.get("entityName"),
        "currency": "USD",
        "employees": {"count": employees, "as_of": counted_on.isoformat(), "check": check,
                      "source": EMPLOYEES_URL.format(ticker=ticker.lower())},
        "ttm": ttm_row(measures, history),
        "fiscal_years": fiscal_year_rows(measures, history, years),
        "source": FACTS_URL.format(cik=cik),
    }


# ---- fetching ----------------------------------------------------------------------------------------------


def ticker_ciks():
    listing = fetch_json(TICKERS_URL, agent=SEC_AGENT)
    return {entry["ticker"]: entry["cik_str"] for entry in listing.values()}


def filing_for_count(recent, counted_on):
    """(form, accession, document) of the filing that should state the count dated `counted_on`, or None.

    That is the 10-K or 10-Q whose period ends within 15 days of the date, or else the latest 10-K.
    `recent` is the "filings.recent" table of the SEC's submissions API, newest first.
    """
    columns = ("form", "reportDate", "accessionNumber", "primaryDocument")
    annual = None
    for form, period_end, accession, document in zip(*(recent[column] for column in columns)):
        if form not in ("10-K", "10-Q"):
            continue
        if period_end and abs((date.fromisoformat(period_end) - counted_on).days) <= 15:
            return form, accession, document
        if form == "10-K" and annual is None:
            annual = form, accession, document
    return annual


def check_employees(cik, count, counted_on):
    """The `employees.check` value: whether the filing for that date states the count."""
    try:
        recent = fetch_json(SUBMISSIONS_URL.format(cik=cik), agent=SEC_AGENT, pause=SEC_PAUSE)["filings"]["recent"]
        filing = filing_for_count(recent, counted_on)
        if filing is None:
            return "not_checked"
        form, accession, document = filing
        url = FILING_URL.format(cik=cik, accession=accession.replace("-", ""), document=document)
        text = filing_text(fetch(url, agent=SEC_AGENT, pause=SEC_PAUSE, timeout=90))
    except FETCH_ERRORS:
        return "not_checked"
    found = "found" if count_in_text(text, count) else "not_found"
    return f"{found}_in_{form.replace('-', '').lower()}"


def fetch_company(ticker, ciks, years, verify):
    if ticker not in ciks:
        raise ValueError("ticker not in the SEC's list of filers")
    cik = ciks[ticker]
    facts = fetch_json(FACTS_URL.format(cik=cik), agent=SEC_AGENT, pause=SEC_PAUSE, timeout=90)
    history = parse_employee_history(fetch(EMPLOYEES_URL.format(ticker=ticker.lower()), pause=0.5))
    check = check_employees(cik, history[0][1], history[0][0]) if verify and history else "not_checked"
    return company_result(ticker, cik, facts, history, check, years)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Revenue and profit per employee, as JSON.")
    parser.add_argument("tickers", nargs="*", help="US tickers (default: a basket of large companies)")
    parser.add_argument("--years", type=int, default=5, help="fiscal years of history (default 5)")
    parser.add_argument("--skip-10k-check", action="store_true", help="skip checking the headcount in the filing")
    parser.add_argument("--out", help="also write the JSON to this file")
    args = parser.parse_args(argv)

    tickers = [ticker.upper() for ticker in args.tickers] or DEFAULT_TICKERS
    data, errors = [], []
    try:
        ciks = ticker_ciks()
    except FETCH_ERRORS as error:
        ciks, errors = {}, [{"item": "SEC ticker list", "error": str(error)}]
    for ticker in tickers if ciks else []:
        try:
            data.append(fetch_company(ticker, ciks, args.years, not args.skip_10k_check))
        except FETCH_ERRORS as error:
            errors.append({"item": ticker, "error": f"{type(error).__name__}: {error}"})
    sources = [
        "https://data.sec.gov (XBRL company facts; 10-K and 10-Q text)",
        "https://stockanalysis.com (employee counts)",
    ]
    emit(envelope("per_employee", data, sources, errors), args.out)
    return 0 if data else 1


if __name__ == "__main__":
    raise SystemExit(main())
