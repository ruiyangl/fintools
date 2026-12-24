"""Semiconductor hardware prices: memory (DRAM and NAND) spot and contract, and GPU rental per hour.

WHAT IT MEASURES
    data.prices is one flat list of records; `source` and `kind` say what each one is.

    trendforce   memory prices in USD per part: kind "spot", "contract" or "street" (retail SSDs), one record
                 per row of the public tables. `price` is the session average (else the average), `change_pct`
                 the change TrendForce prints beside it, `values` every numeric column.
    ornn         opt-in, not run by default (see LIMITS). kind "rental_index": GPU rental in USD per GPU-hour,
                 one daily settle per GPU type, with the change over 1, 7 and 30 days and the range over 90 days.
    vast.ai      kind "marketplace_asks": the median, lowest and highest price per GPU-hour now asked on the
                 vast.ai marketplace for a few GPU types.

    data.futures says whether a futures price is available (it is not: see FUTURES_NOTE).

WHERE THE NUMBERS COME FROM
    TrendForce's public price pages (trendforce.com/price and /price/flash), read from the HTML.
    Ornn's free public JSON (data.ornn.com/api/public-index), no key.
    vast.ai's public offer search (console.vast.ai/api/v0/bundles), no key.

LIMITS
    TrendForce: on the free pages only the DRAM spot table is updated daily. Other spot tables can be more than
    a week old and contract tables months old, so read `as_of` and `age_days` before using a record. Tables
    that show no numbers are for members only and are left out.
    TrendForce terms: its Terms of Service (https://www.trendforce.com/about/terms, read 2026-12-23) grant a
    "limited, personal, non-commercial" right, and forbid without written consent reproducing or distributing its
    content and using "data mining programs, web crawlers, or similar data collection tools". Content reproduced
    under authorized use must show the source name and page URL. This tool fetches two public pages once per run.
    Whether that is acceptable is the owner's decision, and it is open.
    Ornn: the free history covers the trailing three months. It runs only when named in --sources, because its
    Terms of Use (section 6A, read 2026-12-23) forbid, without a written agreement, automated access to its free
    content, recurring or scheduled calls, display in a dashboard or report, and use to ground an AI system. A
    free, keyless API does not grant any of these. Name it only if the owner says they have permission. This tool
    stores no database or archive of Ornn's history (do not add one), which alone does not make a use allowed.
    --out files kept from day to day would themselves be a stored series.
    vast.ai: these are asking prices on a small peer-to-peer marketplace, not transactions. One machine is often
    listed several times (as 1, 2, 4 or 8 GPUs), and unverified hosts are included, so `offers` is not a count
    of independent sellers. They show the direction of the market; they are not a benchmark. vast.ai's terms of
    use have not been checked.

USAGE
    python3 -B semi_prices.py                        the default sources: trendforce, vast
    python3 -B semi_prices.py --sources vast         chosen sources (trendforce, vast, ornn)
    python3 -B semi_prices.py --sources trendforce,vast,ornn
                                                     with Ornn: only with the owner's permission from Ornn
    python3 -B semi_prices.py --out semi_prices.json

    Exit status 0 if at least one price record was produced, else 1. Check `errors` in the output.
"""

import argparse
import html
import json
import re
import statistics
from datetime import date, timedelta
from http.client import HTTPException
from urllib.parse import quote

from common import emit, envelope, fetch, fetch_json, now_utc, percent_change

TRENDFORCE_URLS = ["https://www.trendforce.com/price", "https://www.trendforce.com/price/flash"]
ORNN_DAILY_URL = "https://data.ornn.com/api/public-index/daily-index/all"
ORNN_HISTORY_URL = "https://data.ornn.com/api/public-index/gpu/{gpu}/index-history"
VAST_URL = "https://console.vast.ai/api/v0/bundles/?q={query}"

# vast.ai's own names for the GPUs, checked against live offers on 2026-12-23.
VAST_GPUS = ["H100 SXM", "H200", "RTX 5090", "B200"]

ORNN_PAUSE = 0.3  # seconds between requests
VAST_PAUSE = 1.0

# MAINTAINER: re-check this when CME or ICE list GPU compute futures, and update or remove the note.
FUTURES_NOTE = (
    "As of 2026-12-23 there is no free, live, exchange-traded futures price for DRAM or GPUs: CME's H100/B200 "
    "rental index futures are reported (not confirmed with the exchange) as delayed to January 2027 pending CFTC "
    "review, ICE has published specs for Ornn-index compute futures with no listing date, Ornn's forward curve is "
    "paid, and crypto 'DRAM' perpetuals track a memory-stock ETF. The nearest free forward-looking figures are "
    "TrendForce contract prices (kind 'contract')."
)

# What a source can raise when it is down or has changed its format.
FAILURES = (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError)

TEXT_COLUMNS = {"item", "brand", "interface", "series", "capacity"}
BLOCK_START = re.compile(r'<div id="(\w+)" class="price-content"')


def describe(error):
    return f"{type(error).__name__}: {error}"


def age_days(as_of, today):
    """Whole days from the date of `as_of` (an ISO date or time) to `today`, or None without a date.

    Never negative: TrendForce dates are GMT+8, which can be a day ahead of a UTC run date.
    """
    if not as_of:
        return None
    return max(0, (today - date.fromisoformat(as_of[:10])).days)


# ---- TrendForce ---------------------------------------------------------------------------------------------


def plain_text(fragment):
    """An HTML fragment as text: tags removed, entities decoded, whitespace collapsed."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def first_match(pattern, text):
    found = re.search(pattern, text, flags=re.S)
    return found.group(1) if found else None


def number(text):
    """'1,400.00' or '-1.33 %' (after any arrow) as a float, or None when the cell holds no number."""
    found = re.search(r"(-?\d[\d,]*(?:\.\d+)?)\s*%?$", text)
    return float(found.group(1).replace(",", "")) if found else None


def column_key(header):
    """'Session Change' -> 'session_change_pct'; 'Daily High' -> 'daily_high'."""
    key = re.sub(r"\W+", "_", header.lower()).strip("_")
    return f"{key}_pct" if "change" in key else key


def section_kind(section_id):
    for kind in ("contract", "street"):
        if kind in section_id.lower():
            return kind
    return "spot"


def section_as_of(block):
    found = re.search(r"Last Update\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s+\(GMT\+8\)", block)
    return f"{found.group(1)}T{found.group(2)}:00+08:00" if found else None


def split_sections(page):
    """[(section_id, its HTML)] for each price block, in page order. HTML comments are removed first."""
    page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    parts = BLOCK_START.split(page)
    return list(zip(parts[1::2], parts[2::2]))


def table_of(block):
    """(headers, rows of cell texts) of a block's price table; no headers for a members-only block."""
    table = first_match(r'<table class="price-table">(.*?)</table>', block) or ""
    head = first_match(r"<thead>(.*?)</thead>", table)
    if head is None:
        return [], []
    headers = [plain_text(cell) for cell in re.findall(r"<th\b[^>]*>(.*?)</th>", head, flags=re.S)]
    body = first_match(r"<tbody>(.*?)</tbody>", table) or ""
    rows = [
        [plain_text(cell) for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, flags=re.S)]
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, flags=re.S)
    ]
    return headers, rows


def first_present(values, *keys):
    for key in keys:
        if values.get(key) is not None:
            return values[key]
    return None


def row_record(section, headers, cells):
    """One table row as a record. Text columns make the item name; every other column but History is a value."""
    names, values = [], {}
    for header, cell in zip(headers, cells):
        if header.lower() in TEXT_COLUMNS:
            names.append(cell)
        elif header.lower() != "history":
            values[column_key(header)] = number(cell)
    return {
        "source": "trendforce",
        **section,
        "item": " ".join(names),
        "price": first_present(values, "session_average", "average"),
        "change_pct": first_present(values, "session_change_pct", "average_change_pct", "change_pct"),
        "values": values,
    }


def section_records(section_id, block, problems):
    """The records of one price block. A block with no table header (members only) gives none."""
    headers, rows = table_of(block)
    if not headers:
        return []
    section = {
        "section_id": section_id,
        "section": plain_text(first_match(r'<div class="price-title">(.*?)</div>', block) or section_id),
        "kind": section_kind(section_id),
        "unit": "USD",
        "as_of": section_as_of(block),
    }
    records = [row_record(section, headers, cells) for cells in rows if len(cells) == len(headers)]
    if not records or len(records) != len(rows):
        problems.append(f"{section_id}: read {len(records)} of {len(rows)} rows (page layout changed?)")
    return records


def parse_trendforce(page, problems=None):
    """One flat record per table row of a TrendForce price page. Rows that cannot be read go to `problems`."""
    problems = [] if problems is None else problems
    records = []
    for section_id, block in split_sections(page):
        records.extend(section_records(section_id, block, problems))
    return records


def collect_trendforce(now, errors, used):
    records = []
    for url in TRENDFORCE_URLS:
        used.append(url)
        problems = []
        try:
            found = parse_trendforce(fetch(url), problems)
            if not found:
                problems.append("no price rows found (page layout changed?)")
            records.extend({**record, "age_days": age_days(record["as_of"], now.date())} for record in found)
        except FAILURES as error:
            problems.append(describe(error))
        errors.extend({"item": url, "error": problem} for problem in problems)
    return records


# ---- Ornn ---------------------------------------------------------------------------------------------------


def change_over(points, days):
    """The percent change of the latest value against the last one dated on or before `days` days earlier.

    `points` is {date: value}. None when the history does not reach back that far.
    """
    if not points:
        return None
    latest = max(points)
    earlier = [day for day in points if day <= latest - timedelta(days=days)]
    if not earlier:
        return None
    return percent_change(points[latest], points[max(earlier)])


def history_points(response):
    """{date: value} from an index-history response."""
    if not response.get("success") or not response.get("data"):
        raise ValueError("no history in the response")
    return {
        date.fromisoformat(point["timestamp"][:10]): point["index_value"]
        for point in response["data"]
        if point["index_value"] is not None
    }


def ornn_record(entry, history, today):
    """The record for one entry of the daily list. `history` is {date: value}, or None if it could not be read."""
    settled = date.fromisoformat(entry["date"][:10])
    price = entry["index_value"]
    points = {}
    if history:
        points = {day: value for day, value in history.items() if day < settled}
        points[settled] = price
    window = [value for day, value in points.items() if day > settled - timedelta(days=90)]
    return {
        "source": "ornn",
        "kind": "rental_index",
        "item": entry["gpu_type"],
        "unit": "USD per GPU-hour",
        "as_of": settled.isoformat(),
        "price": price,
        "change_1d_pct": change_over(points, 1),
        "change_7d_pct": change_over(points, 7),
        "change_30d_pct": change_over(points, 30),
        "low_90d": min(window, default=None),
        "high_90d": max(window, default=None),
        "history_days": len(points) or None,
        "age_days": age_days(settled.isoformat(), today),
    }


def ornn_item(entry, today, errors, used):
    """One GPU's record; a failed history leaves the changes null."""
    url = ORNN_HISTORY_URL.format(gpu=quote(entry["gpu_type"], safe=""))
    used.append(url)
    history = None
    try:
        history = history_points(fetch_json(url, pause=ORNN_PAUSE))
    except FAILURES as error:
        errors.append({"item": f"ornn history {entry['gpu_type']}", "error": describe(error)})
    return ornn_record(entry, history, today)


def collect_ornn(now, errors, used):
    used.append(ORNN_DAILY_URL)
    try:
        daily = fetch_json(ORNN_DAILY_URL)
        if not daily.get("success") or not daily.get("data"):
            raise ValueError("no daily index in the response")
        entries = list(daily["data"])
    except FAILURES as error:
        errors.append({"item": "ornn daily index", "error": describe(error)})
        return []
    records = []
    for entry in entries:
        try:
            records.append(ornn_item(entry, now.date(), errors, used))
        except FAILURES as error:
            errors.append({"item": f"ornn entry {entry}", "error": describe(error)})
    return records


# ---- vast.ai ------------------------------------------------------------------------------------------------


def vast_url(gpu):
    query = {"gpu_name": {"eq": gpu}, "rentable": {"eq": True}, "type": "on-demand", "limit": 200}
    return VAST_URL.format(query=quote(json.dumps(query, separators=(",", ":")), safe=""))


def vast_record(gpu, offers, now):
    """Median, lowest and highest asking price per GPU-hour, or None when no offer has a price."""
    asks = [
        offer["dph_total"] / offer["num_gpus"] for offer in offers if offer.get("dph_total") and offer.get("num_gpus")
    ]
    if not asks:
        return None
    # [study] the median is the middle value, so one extreme ask barely moves it, unlike the mean (the average)
    return {
        "source": "vast.ai",
        "kind": "marketplace_asks",
        "item": gpu,
        "unit": "USD per GPU-hour",
        "as_of": now.isoformat(),
        "price": round(statistics.median(asks), 4),
        "low": round(min(asks), 4),
        "high": round(max(asks), 4),
        "offers": len(asks),
        "age_days": 0,
    }


def collect_vast(now, errors, used):
    records = []
    for index, gpu in enumerate(VAST_GPUS):
        url = vast_url(gpu)
        used.append(url)
        try:
            response = fetch_json(url, pause=VAST_PAUSE if index else 0.0)
            record = vast_record(gpu, response["offers"], now)
            if record is None:
                raise ValueError("no offers")
            records.append(record)
            if response.get("truncated"):
                errors.append({"item": f"vast.ai {gpu}", "error": "offer list truncated: figures cover part of it"})
        except FAILURES as error:
            errors.append({"item": f"vast.ai {gpu}", "error": describe(error)})
    return records


# ---- the command --------------------------------------------------------------------------------------------

COLLECTORS = {"trendforce": collect_trendforce, "ornn": collect_ornn, "vast": collect_vast}
# Ornn is left out: its terms forbid automated use without a written agreement (see the module docstring).
DEFAULT_SOURCES = ["trendforce", "vast"]


def run(sources, now):
    """The envelope for the chosen sources."""
    prices, errors, used = [], [], []
    for name in sources:
        prices.extend(COLLECTORS[name](now, errors, used))
    data = {"prices": prices, "futures": {"available": False, "note": FUTURES_NOTE}}
    return envelope("semi_prices", data, used, errors, generated_at=now)


def source_list(text):
    """'ornn,vast' -> ['ornn', 'vast'], refusing unknown names."""
    names = list(dict.fromkeys(name.strip() for name in text.split(",") if name.strip()))
    unknown = [name for name in names if name not in COLLECTORS]
    if unknown or not names:
        raise argparse.ArgumentTypeError(f"choose from {', '.join(COLLECTORS)}; got {text!r}")
    return names


def main(argv=None):
    parser = argparse.ArgumentParser(description="Memory and GPU rental prices, as JSON.")
    parser.add_argument(
        "--sources",
        type=source_list,
        default=DEFAULT_SOURCES,
        help="comma-separated: trendforce,vast,ornn (default: trendforce,vast; Ornn's terms forbid automated use "
        "without a written agreement)",
    )
    parser.add_argument("--out", help="also write the JSON to this file")
    args = parser.parse_args(argv)

    result = run(args.sources, now_utc())
    emit(result, args.out)
    return 0 if result["data"]["prices"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
