"""semi_prices without the network.

The fixtures in fixtures/ are trimmed copies of TrendForce's pages (https://www.trendforce.com/price and
/price/flash, fetched 2026-12-23); the expected numbers are the ones those pages showed. The Ornn values are
the H100 SXM settles Ornn published on https://data.ornn.com/markets/h100-sxm.md, read the same day.
"""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

import semi_prices

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 23)
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)

H100 = {date(2026, 11, 22): 2.91, date(2026, 12, 15): 2.73, date(2026, 12, 21): 2.82, date(2026, 12, 22): 2.79}


def page(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def by_item(name):
    return {record["item"]: record for record in semi_prices.parse_trendforce(page(name))}


def h100_entry():
    return {"gpu_type": "H100 SXM", "region": "global", "index_value": 2.79, "date": "2026-12-22T05:00:00.000Z"}


def h100_history():
    points = [{"timestamp": f"{day}T04:00:00.000Z", "index_value": value} for day, value in H100.items()]
    return {"success": True, "gpu_type": "H100 SXM", "access": "public-3mo", "data": points}


# ---- TrendForce ---------------------------------------------------------------------------------------------


def test_dram_spot_record():
    record = by_item("trendforce_dram.html")["DDR5 16Gb (2Gx8) 4800/5600"]
    assert record == {
        "source": "trendforce",
        "section_id": "dram_spot",
        "section": "DRAM Spot Price",
        "kind": "spot",
        "unit": "USD",
        "as_of": "2026-12-23T18:10:00+08:00",
        "item": "DDR5 16Gb (2Gx8) 4800/5600",
        "price": 49.5,
        "change_pct": -1.33,
        "values": {
            "daily_high": 63.0,
            "daily_low": 34.5,
            "session_high": 62.0,
            "session_low": 34.5,
            "session_average": 49.5,
            "session_change_pct": -1.33,
        },
    }


def test_other_dram_rows():
    records = by_item("trendforce_dram.html")
    ddr4 = records["DDR4 16Gb (2Gx8) 3200"]
    assert list(ddr4["values"].values()) == [94.0, 37.0, 94.0, 37.0, 65.5, -0.76]
    module = records["DDR5 RDIMM 32GB 4800/5600"]
    assert module["values"]["weekly_high"] == 1400.0
    assert (module["price"], module["change_pct"]) == (1320.0, -3.3)
    gddr = records["GDDR6 8Gb"]
    assert (gddr["price"], gddr["change_pct"]) == (12.683, 0.78)


def test_contract_block():
    record = by_item("trendforce_dram.html")["DDR5 8GB SO-DIMM"]
    assert (record["kind"], record["section"]) == ("contract", "DRAM Contract Price (2H Oct)")
    assert (record["price"], record["change_pct"]) == (165.0, 24.06)
    assert record["values"]["low_change_pct"] == 35.59


def test_members_only_blocks_are_skipped_silently():
    problems = []
    records = semi_prices.parse_trendforce(page("trendforce_dram.html"), problems)
    assert [record["section_id"] for record in records] == [
        "dram_spot", "dram_spot", "dram_contract", "module_spot", "gddr_spot",
    ]  # fmt: skip
    assert problems == []
    assert "wafer_contract" not in {r["section_id"] for r in semi_prices.parse_trendforce(page("trendforce_nand.html"))}


def test_nand_blocks():
    records = by_item("trendforce_nand.html")
    wafer = records["512Gb TLC"]
    assert (wafer["price"], wafer["change_pct"], wafer["kind"]) == (9.375, -6.89, "spot")
    pcc = records["1TB-mSATA/M.2 TLC PCIe-Value Grade"]
    assert pcc["section"] == "PC-Client OEM SSD Contract Price (4Q'26)"
    assert (pcc["price"], pcc["change_pct"]) == (335.13, None)
    street = records["ADATA SATA 6.0 Gb/s Ultimate SU650 960 GB"]
    assert (street["kind"], street["price"], street["change_pct"]) == ("street", 163.03, -4.49)
    assert records["Kimtigo PCIe 4.0 TP5000 1 TB"]["change_pct"] == 0.0


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ('<span class="fall-trend"><span>&#9660;</span> -1.33 %</span>', -1.33),
        ('<span class="rise-trend"><span>&#9650;</span> 24.06 %</span>', 24.06),
        ('<span class="flat-trend"><span>&mdash;</span> 0.00 %</span>', 0.0),
        ("1,400.00", 1400.0),
        ("-", None),
        ("", None),
    ],
)
def test_number(cell, expected):
    assert semi_prices.number(semi_prices.plain_text(cell)) == expected


def test_a_row_that_does_not_fit_the_header_is_reported():
    broken = page("trendforce_dram.html").replace('<td class="lcd-num-l">63.00</td>', "")
    problems = []
    semi_prices.parse_trendforce(broken, problems)
    assert problems == ["dram_spot: read 1 of 2 rows (page layout changed?)"]


def test_age_days():
    assert semi_prices.age_days("2026-12-23T18:10:00+08:00", TODAY) == 0
    assert semi_prices.age_days("2026-12-14T14:40:00+08:00", TODAY) == 9
    assert semi_prices.age_days("2026-10-30", TODAY) == 54
    assert semi_prices.age_days("2026-12-24T01:00:00+08:00", TODAY) == 0  # GMT+8 is ahead of UTC
    assert semi_prices.age_days(None, TODAY) is None


# ---- Ornn ---------------------------------------------------------------------------------------------------


def test_change_over_matches_ornns_published_h100_changes():
    assert semi_prices.change_over(H100, 1) == pytest.approx((2.79 / 2.82 - 1) * 100)
    assert round(semi_prices.change_over(H100, 1), 1) == -1.1
    assert round(semi_prices.change_over(H100, 7), 1) == 2.2
    assert round(semi_prices.change_over(H100, 30), 1) == -4.1


def test_change_over_gaps_and_short_history():
    points = {date(2026, 1, 1): 100.0, date(2026, 1, 5): 110.0, date(2026, 1, 10): 121.0}
    assert semi_prices.change_over(points, 1) == pytest.approx(10.0)  # no 9 January: falls back to the 5th
    assert semi_prices.change_over(points, 7) == pytest.approx(21.0)  # 3 January is a gap: falls back to the 1st
    assert semi_prices.change_over(points, 9) == pytest.approx(21.0)  # exactly the first date
    assert semi_prices.change_over(points, 10) is None
    assert semi_prices.change_over({}, 1) is None


def test_ornn_record():
    record = semi_prices.ornn_record(h100_entry(), semi_prices.history_points(h100_history()), TODAY)
    assert (record["item"], record["price"], record["as_of"], record["age_days"]) == ("H100 SXM", 2.79, "2026-12-22", 1)
    assert [round(record[f"change_{n}d_pct"], 1) for n in (1, 7, 30)] == [-1.1, 2.2, -4.1]
    assert (record["low_90d"], record["high_90d"], record["history_days"]) == (2.73, 2.91, 4)


def test_ornn_range_leaves_out_values_older_than_90_days():
    history = {date(2026, 9, 1): 9.0, date(2026, 9, 24): 2.94}
    record = semi_prices.ornn_record(h100_entry(), history, TODAY)
    assert (record["low_90d"], record["high_90d"]) == (2.79, 2.94)


def test_ornn_record_without_history():
    record = semi_prices.ornn_record(h100_entry(), None, TODAY)
    assert record["price"] == 2.79
    for key in ("change_1d_pct", "change_7d_pct", "change_30d_pct", "low_90d", "high_90d", "history_days"):
        assert record[key] is None


# ---- vast.ai ------------------------------------------------------------------------------------------------


def test_vast_record():
    offers = [
        {"num_gpus": 1, "dph_total": 2.0},
        {"num_gpus": 4, "dph_total": 12.0},
        {"num_gpus": 8, "dph_total": 32.0},
        {"num_gpus": 2, "dph_total": 10.0},
        {"num_gpus": 0, "dph_total": 1.0},
        {"num_gpus": 1},
    ]
    record = semi_prices.vast_record("H100 SXM", offers, NOW)
    assert (record["price"], record["low"], record["high"], record["offers"]) == (3.5, 2.0, 5.0, 4)
    assert record["as_of"] == "2026-12-23T12:00:00+00:00"
    assert semi_prices.vast_record("H100 SXM", [], NOW) is None


# ---- failures and the envelope ------------------------------------------------------------------------------


def fake_text(url, **options):
    return page("trendforce_nand.html" if url.endswith("flash") else "trendforce_dram.html")


def fake_json(url, **options):
    if url == semi_prices.ORNN_DAILY_URL:
        return {"success": True, "data": [h100_entry()]}
    if "index-history" in url:
        return h100_history()
    return {"offers": [{"num_gpus": 2, "dph_total": 5.0}]}


def failing(match, fallback):
    def fetcher(url, **options):
        if match in url:
            raise OSError("boom")
        return fallback(url, **options)

    return fetcher


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(semi_prices, "fetch", fake_text)
    monkeypatch.setattr(semi_prices, "fetch_json", fake_json)
    monkeypatch.setattr(semi_prices, "now_utc", lambda: NOW)
    return monkeypatch


def test_envelope(offline):
    result = semi_prices.run(["trendforce", "ornn", "vast"], NOW)
    assert list(result) == ["tool", "schema_version", "generated_at", "data", "sources", "errors"]
    assert (result["tool"], result["generated_at"]) == ("semi_prices", "2026-12-23T12:00:00+00:00")
    assert result["errors"] == []
    assert result["data"]["futures"] == {"available": False, "note": semi_prices.FUTURES_NOTE}
    prices = result["data"]["prices"]
    assert {record["source"] for record in prices} == {"trendforce", "ornn", "vast.ai"}
    assert all({"source", "kind", "item", "unit", "as_of", "price", "age_days"} <= set(record) for record in prices)
    assert len(result["sources"]) == 2 + 2 + len(semi_prices.VAST_GPUS)


@pytest.mark.parametrize(
    ("fetcher", "match", "still_there"),
    [
        ("fetch", "trendforce.com/price", {"ornn", "vast.ai"}),
        ("fetch_json", "daily-index", {"trendforce", "vast.ai"}),
        ("fetch_json", "vast.ai", {"trendforce", "ornn"}),
    ],
)
def test_one_failing_source_does_not_stop_the_others(offline, fetcher, match, still_there):
    offline.setattr(semi_prices, fetcher, failing(match, fake_text if fetcher == "fetch" else fake_json))
    result = semi_prices.run(["trendforce", "ornn", "vast"], NOW)
    assert {record["source"] for record in result["data"]["prices"]} == still_there
    assert result["errors"] and all("boom" in error["error"] for error in result["errors"])


def test_failed_history_still_gives_the_daily_price(offline):
    offline.setattr(semi_prices, "fetch_json", failing("index-history", fake_json))
    result = semi_prices.run(["ornn"], NOW)
    [record] = result["data"]["prices"]
    assert (record["price"], record["change_1d_pct"]) == (2.79, None)
    assert [error["item"] for error in result["errors"]] == ["ornn history H100 SXM"]


def test_no_offers_is_an_error_not_a_record(offline):
    offline.setattr(semi_prices, "fetch_json", lambda url, **options: {"offers": []})
    result = semi_prices.run(["vast"], NOW)
    assert result["data"]["prices"] == []
    assert len(result["errors"]) == len(semi_prices.VAST_GPUS)


def test_main_exit_status_and_out_file(offline, tmp_path, capsys):
    out = tmp_path / "prices.json"
    assert semi_prices.main(["--sources", "ornn", "--out", str(out)]) == 0
    assert json.loads(out.read_text()) == json.loads(capsys.readouterr().out)
    offline.setattr(semi_prices, "fetch_json", failing("", fake_json))
    assert semi_prices.main(["--sources", "ornn,vast"]) == 1


def test_default_sources_leave_out_ornn(offline, capsys):
    offline.setattr(semi_prices, "fetch_json", failing("ornn", fake_json))  # any Ornn call would show in errors
    assert semi_prices.main([]) == 0
    result = json.loads(capsys.readouterr().out)
    assert {record["source"] for record in result["data"]["prices"]} == {"trendforce", "vast.ai"}
    assert not [url for url in result["sources"] if "ornn" in url]
    assert result["errors"] == []


def test_naming_ornn_includes_it(offline, capsys):
    assert semi_prices.main(["--sources", "trendforce,vast,ornn"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert {record["source"] for record in result["data"]["prices"]} == {"trendforce", "vast.ai", "ornn"}


def test_unknown_source_is_refused():
    with pytest.raises(SystemExit):
        semi_prices.main(["--sources", "nasdaq"])
