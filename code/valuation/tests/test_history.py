"""history.py: returns on capital against published figures. Sources in figures.py."""

import json

import pytest

import dcf
import history
from figures import HOME_DEPOT_ROIC, MICROSOFT_ROIC, ROIIC_ILLUSTRATION, SNOWFLAKE_ADJUSTED_ROIC, SNOWFLAKE_ROIC
from util import EXACT, changed, log_comparison


def lists(source):
    """The inputs file's part of a source in figures.py, without the published answers."""
    return {key: source[key] for key in ("years", *history.LISTS) if key in source}


def run_json(run_history, save, inputs):
    code, out, err = run_history(save(inputs), "--json")
    assert code == 0, err
    return json.loads(out)


# --- Return on invested capital -----------------------------------------------

@pytest.mark.parametrize("source, year, printed_to", [
    pytest.param(source, year, printed_to, id=f"{name} {year}")
    for name, source, printed_to in (
        ("Microsoft", MICROSOFT_ROIC, 0.01), ("Snowflake", SNOWFLAKE_ROIC, 0.01),
        ("Snowflake adjusted", SNOWFLAKE_ADJUSTED_ROIC, 0.01), ("Home Depot", HOME_DEPOT_ROIC, 0.001))
    for year in source["roic"]
])
def test_roic_matches_the_published_figure(run_history, save, source, year, printed_to):
    line = next(line for line in run_json(run_history, save, lists(source))["roic"] if line["year"] == year)
    # The published ratio is rounded to printed_to. It was worked out before
    # NOPAT and capital were rounded to whole units, so each of those can also
    # be half a unit out, which moves the ratio most when they go opposite ways.
    # That matters for Microsoft in whole $ billions: 62 / 108 is 57.4%, printed 58%.
    nopat = abs(source["nopat"][source["years"].index(year)])
    average = line["average_invested_capital"]
    allowed = printed_to / 2 + (nopat + 0.5) / (average - 0.5) - nopat / average
    log_comparison(f"ROIC {year}", line["roic"], source["roic"][year], allowed)
    assert line["roic"] == pytest.approx(source["roic"][year], abs=allowed)


def test_home_depots_average_capital_matches_its_table(run_history, save):
    result = run_json(run_history, save, lists(HOME_DEPOT_ROIC))
    averages = {line["year"]: line["average_invested_capital"] for line in result["roic"][1:]}
    assert averages == HOME_DEPOT_ROIC["average_invested_capital"]


def test_the_first_year_has_no_opening_capital():
    first = history.analyse(lists(MICROSOFT_ROIC))["roic"][0]
    assert first["roic"] is None
    assert "'invested_capital' of 2019 is needed, before the first year given" in first["reason"]


# --- Incremental return on invested capital -----------------------------------

def test_the_papers_illustration_of_incremental_roic():
    # The paper's illustration, not a real company: capital grows from 10,000 to
    # 11,000, and the year after NOPAT goes from 2,000 to 2,300. Its years are
    # -1, 0 and 1; NOPAT of the first and capital of the last are not printed.
    paper = ROIIC_ILLUSTRATION
    one, three, five = history.analyse({
        "years": [-1, 0, 1], "nopat": [None, *paper["nopat"]],
        "invested_capital": [*paper["invested_capital"], None]})["incremental_roic"]
    assert one["return"] == pytest.approx(paper["roiic"], rel=EXACT)
    assert three["return"] is None and five["return"] is None


def test_longer_spans_count_the_capital_one_year_earlier():
    # Made up: no source prints seven years of both. Every figure is different,
    # so a wrong year gives a wrong answer.
    nopat, capital = [1, 3, 6, 10, 15, 21, 28], [100, 110, 130, 160, 200, 250, 310]
    returns = history.analyse({"years": list(range(2019, 2026)), "nopat": nopat,
                               "invested_capital": capital})["incremental_roic"]
    assert [line["years"] for line in returns] == [1, 3, 5]
    assert [line["return"] for line in returns] == pytest.approx(
        [(28 - 21) / (250 - 200), (28 - 10) / (250 - 130), (28 - 3) / (250 - 100)], rel=EXACT)


def test_capital_that_did_not_grow_is_not_workable():
    # Snowflake's invested capital fell from 170 to 108 in fiscal 2021.
    one = history.analyse(lists(SNOWFLAKE_ROIC))["incremental_roic"][0]
    assert (one["added_nopat"], one["added_capital"]) == (-161, -62)
    assert one["return"] is None and one["reason"] == "invested capital did not grow"


def test_average_capital_of_zero_or_less_has_no_roic():
    # Made up: a company whose customers and suppliers fund more than all its assets.
    line = history.analyse({"years": [2024, 2025], "nopat": [5, 6], "invested_capital": [-20, 20]})["roic"][1]
    assert line["roic"] is None and line["reason"] == "average invested capital is not above 0"


# --- Missing figures ----------------------------------------------------------

def test_a_missing_figure_is_named_and_the_rest_still_worked_out(run_history, save):
    # Home Depot's figures, with the capital of fiscal 2023 marked missing.
    inputs = dict(lists(HOME_DEPOT_ROIC), invested_capital=[None, *HOME_DEPOT_ROIC["invested_capital"][1:]])
    result = run_json(run_history, save, inputs)
    _, fiscal_2024, fiscal_2025 = result["roic"]
    assert fiscal_2024["roic"] is None and fiscal_2024["reason"] == "'invested_capital' of 2023 is missing"
    assert fiscal_2025["roic"] == pytest.approx(HOME_DEPOT_ROIC["roic"][2025], abs=0.001)
    assert result["incremental_roic"][0]["reason"] == "'invested_capital' of 2023 is missing"
    _, text, _ = run_history(save(inputs))
    assert "| 2024 | n/a | n/a | cannot be worked out: 'invested_capital' of 2023 is missing |" in text


def test_a_missing_list_is_named():
    result = history.analyse(changed(lists(HOME_DEPOT_ROIC), invested_capital=None))
    assert result["roic"][-1]["reason"] == "'invested_capital' is not given"
    assert result["incremental_roic"][0]["reason"] == "'invested_capital' is not given"


def test_one_year_alone_works_out_nothing_but_is_not_an_error():
    result = history.analyse({"years": [2022], "nopat": [70], "invested_capital": [165]})
    assert all(line["reason"] for line in result["roic"] + result["incremental_roic"])


# --- Inputs -------------------------------------------------------------------

@pytest.mark.parametrize("changes, problem", [
    ({"nopat": [62, 70]}, "'nopat' has 2 entries for 3 years"),
    ({"nopat": 70}, "'nopat' must be a list with one entry per year"),
    ({"nopat": [48, 62, "70"]}, "'nopat' entry 3 must be a number, or null when it is missing"),
    ({"sales": [1, 2, 3]}, "'sales' is not an input this program knows"),
    ({"years": None}, "'years' is missing"),
    ({"years": [2020, 2021, "2022"]}, "'years' must be a list of whole numbers"),
    ({"years": [2019, 2021, 2022]}, "no year left out"),
    ({"years": [2022, 2021, 2020]}, "'years' must run oldest first"),
])
def test_bad_inputs_are_refused(run_history, save, changes, problem):
    code, out, err = run_history(save(changed(lists(MICROSOFT_ROIC), **changes)))
    assert (code, out) == (2, "")
    assert "Inputs rejected:" in err and problem in err


def test_every_problem_is_reported_at_once_and_notes_are_ignored():
    with pytest.raises(dcf.InputError) as caught:
        history.analyse(dict(lists(MICROSOFT_ROIC), nopat=[1], price=40, _source="10-K"))
    assert len(caught.value.problems) == 2


# --- The command line ---------------------------------------------------------

def test_the_example_round_trips(run_history, save):
    code, example, _ = run_history("--example")
    assert code == 0 and json.loads(example) == history.EXAMPLE
    code, text, err = run_history(save(json.loads(example)))
    assert (code, err) == (0, "")
    assert "| 2022 | 142.50 | 49.1% |  |" in text                               # 70 / 142.5
    assert "| 1 year | 8.00 | 24.00 | 33.3% |  |" in text                       # (70 - 62) / (120 - 96)


def test_info_logs_the_answers(run_history, save):
    code, _, err = run_history(save(lists(MICROSOFT_ROIC)), "--log-level", "INFO")
    assert code == 0
    assert "INFO: ROIC 2022: 0.4912" in err and "INFO: incremental ROIC over 1 year: 0.3333" in err


def test_a_missing_file_exits_with_code_2(run_history):
    code, _, err = run_history("no-such-file.json")
    assert code == 2 and "Cannot read no-such-file.json" in err
