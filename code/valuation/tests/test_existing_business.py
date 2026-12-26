"""The two readouts of what growth adds: the value of the existing business,
and the return on new investment the forecast implies. Sources in figures.py.

Buffett's Scott Fetzer example of owner earnings (1986 letter) is not here: the
letter never prints maintenance capex or the owner earnings total as a number."""

import json

import pytest

import dcf
from figures import ILLUSTRATION, ONE_DOLLAR_TEST, ROIC_EXHIBIT_21, SP500_2013, STEADY_STATE
from util import BOOK, CLOSE, EXACT, changed, log_comparison

# Made up, for what no source offers: the book's illustration gives no profit
# for year 0. These are its own margin and tax rate on its starting sales of 100.
STARTING = {"starting_operating_profit": 15.0, "starting_cash_taxes": 3.75}
UPKEEP = {"starting_depreciation": 4.0, "starting_maintenance_capex": 6.0}      # made up too
WITH_STARTING = dict(ILLUSTRATION, **STARTING)


def standing_still(nopat, cost_of_capital, method="perpetuity", **extra):
    """dcf.py's results for a company with no debt or cash and this NOPAT in
    year 0. The forecast is the book's illustration; the readout does not use it."""
    return dcf.analyse(changed(
        ILLUSTRATION, inflation=None, continuing_value_method=method, cost_of_capital=cost_of_capital,
        starting_operating_profit=nopat, starting_cash_taxes=0, **extra))["existing_business"]


# --- The existing business: published answers ---------------------------------

def test_level_nopat_of_100_at_10_percent_is_worth_1000():
    value = standing_still(STEADY_STATE["nopat"], STEADY_STATE["cost_of_capital"])["corporate_value"]
    log_comparison("steady-state value", value, STEADY_STATE["level"], CLOSE)
    assert value == pytest.approx(STEADY_STATE["level"], abs=CLOSE)


def test_nopat_shrinking_10_percent_a_year_is_worth_450():
    value = standing_still(STEADY_STATE["nopat"], STEADY_STATE["cost_of_capital"], "perpetuity_with_decline",
                           decline_rate=STEADY_STATE["decline_rate"])["corporate_value"]
    log_comparison("declining steady-state value", value, STEADY_STATE["declining"], CLOSE)
    assert value == pytest.approx(STEADY_STATE["declining"], abs=CLOSE)


def test_500_a_year_at_8_percent_is_worth_6250():
    value = standing_still(ONE_DOLLAR_TEST["cash"], ONE_DOLLAR_TEST["cost_of_capital"])["corporate_value"]
    assert value == pytest.approx(ONE_DOLLAR_TEST["value"], abs=CLOSE)


def test_the_sp500_in_2013_paid_24_percent_for_growth():
    # The paper prints 24 percent, and 74 percent for the rest, which does not
    # add up: only the 24 is asserted.
    existing = standing_still(SP500_2013["earnings"], SP500_2013["cost_of_equity"], share_price=SP500_2013["index"])
    log_comparison("steady-state value", existing["value_per_share"], SP500_2013["steady_state_value"], CLOSE)
    assert existing["value_per_share"] == pytest.approx(SP500_2013["steady_state_value"], abs=CLOSE)
    _, middle, _ = existing["price_paid_for_growth"]
    log_comparison("share paid for growth", middle["share_of_price"], SP500_2013["value_creation_share"], 0.005)
    assert middle["share_of_price"] == pytest.approx(SP500_2013["value_creation_share"], abs=0.005)  # whole percents


# --- The existing business: how it fits the DCF -------------------------------

@pytest.mark.parametrize("method, extra", [
    ("perpetuity", {}),
    ("perpetuity_with_inflation", {}),
    ("perpetuity_with_partial_inflation", {"inflation_recouped": 0.5}),
    ("perpetuity_with_decline", {"decline_rate": 0.02}),
])
def test_it_is_the_continuing_value_of_owner_earnings(method, extra):
    inputs = dict(WITH_STARTING, continuing_value_method=method, **extra)
    growth = dcf.growth_after_forecast_period(inputs)
    without = dcf.analyse(inputs)["existing_business"]
    assert without["owner_earnings"] == pytest.approx(11.25, abs=CLOSE)
    assert not without["maintenance_capex_given"]
    assert without["corporate_value"] == pytest.approx(dcf.continuing_value(11.25, 0.08, growth), rel=EXACT)
    # Maintenance capex 2 above depreciation takes off the value of 2 a year.
    upkeep = dcf.analyse(dict(inputs, **UPKEEP))["existing_business"]
    assert upkeep["maintenance_capex_given"]
    assert without["corporate_value"] - upkeep["corporate_value"] == pytest.approx(
        dcf.continuing_value(2, 0.08, growth), abs=CLOSE)


@pytest.mark.parametrize("discounting, factor", [
    ("year_end", 1), ("mid_year", 1), ("mid_year_including_continuing_value", 1.08 ** 0.5)])
def test_only_a_mid_year_continuing_value_moves_it(discounting, factor):
    value = dcf.analyse(dict(WITH_STARTING, discounting=discounting))["existing_business"]["corporate_value"]
    assert value == pytest.approx(11.25 * 1.02 / 0.06 * factor, rel=EXACT)


def test_assets_debt_and_shares_count_as_in_the_dcf():
    existing = dcf.analyse(dict(WITH_STARTING, nonoperating_assets={"cash": 10, "stake": 2}, debt=30,
                                shares_outstanding=10))["existing_business"]
    assert existing["shareholder_value"] == pytest.approx(191.25 + 12 - 30, abs=CLOSE)      # 11.25 x 1.02 / 0.06
    assert existing["value_per_share"] == pytest.approx((191.25 + 12 - 30) / 10, abs=CLOSE)


def test_dominos_existing_business_and_growth_add_up_to_the_dcf():
    # The authors' spreadsheet has no profit for year 0: made up here as its
    # margin and tax rate on its 2019 sales.
    profit = 3618.8 * 0.175
    result = dcf.analyse(dict(dcf.EXAMPLE, starting_operating_profit=profit, starting_cash_taxes=profit * 0.165))
    existing = result["existing_business"]
    for key, growth in existing["value_from_growth"].items():
        assert existing[key] + growth == pytest.approx(result["dcf"][key], rel=EXACT)


def test_value_from_growth_needs_a_forecast_period_and_the_share_a_price():
    only_price = dcf.analyse(changed(WITH_STARTING, forecast_years=None, share_price=250))["existing_business"]
    assert only_price["value_from_growth"] is None and only_price["price_paid_for_growth"]
    only_period = dcf.analyse(WITH_STARTING)["existing_business"]
    assert only_period["value_from_growth"] and only_period["price_paid_for_growth"] is None


def test_the_share_of_the_price_one_point_either_side():
    lines = dcf.analyse(dict(WITH_STARTING, share_price=250))["existing_business"]["price_paid_for_growth"]
    assert [line["cost_of_capital"] for line in lines] == [0.07, 0.08, 0.09]
    for line in lines:
        value = 11.25 * 1.02 / (line["cost_of_capital"] - 0.02)
        assert line["value_per_share"] == pytest.approx(value, rel=EXACT)
        assert line["share_of_price"] == pytest.approx(1 - value / 250, abs=CLOSE)


@pytest.mark.parametrize("changes", [
    {"cost_of_capital": 0.03},                          # one point lower is the 2% inflation itself
    {"cost_of_capital": 0.06, "inflation": 0.05},       # the same, where 0.06 - 0.01 is not quite 0.05
    {"cost_of_capital": 0.025},                         # one point lower is below it
    {"cost_of_capital": 0.005, "continuing_value_method": "perpetuity_with_decline", "decline_rate": 0.1},  # below 0
])
def test_a_rate_no_higher_than_growth_is_not_workable_and_not_an_error(run, save, changes):
    inputs = save(dict(WITH_STARTING, share_price=250, **changes))
    code, out, _ = run(inputs, "--json")
    assert code == 0
    low, *others = json.loads(out)["existing_business"]["price_paid_for_growth"]
    assert low["value_per_share"] is None and low["share_of_price"] is None
    assert all(line["share_of_price"] is not None for line in others)
    code, text, _ = run(inputs)
    assert code == 0 and "| not workable | n/a |" in text


# --- The return on new investment ---------------------------------------------

def test_exhibit_21_gives_the_papers_value_and_return():
    # The paper values NOPAT of year 11 as a perpetuity from the end of year 10.
    # This program values the NOPAT of the forecast's own last year. So year 11
    # goes in as a year that stands still: its NOPAT is all free cash flow, and
    # that plus the continuing value a year later is, at the end of year 10,
    # NOPAT / cost of capital again: the paper's continuing value.
    paper = ROIC_EXHIBIT_21
    years = len(paper["nopat"])
    result = dcf.analyse({
        "sales": [1000] * years,                        # any amounts: nothing below uses them
        "operating_profit": paper["nopat"],
        "cash_taxes": [0] * years,
        "fixed_capital_investment": [*paper["investment"], 0],
        "working_capital_investment": [0] * years,
        "cost_of_capital": paper["cost_of_capital"],
        "continuing_value_method": "perpetuity",
        "nonoperating_assets": 0, "debt": 0, "shares_outstanding": 1,
        "forecast_years": years,
    })
    # Every input is printed to 0.1, so each may be 0.05 out. At most that moves
    # each year's free cash flow by 0.1, worth 0.1 x 7.02 over ten years at 7%,
    # and the continuing value by 0.05 / 0.07, worth 0.36 today: 1.07. The
    # printed answer is itself rounded to 0.1.
    r = paper["cost_of_capital"]
    allowed = sum(0.1 / (1 + r) ** year for year in range(1, 11)) + 0.05 / r / (1 + r) ** 10 + 0.05
    value = result["dcf"]["corporate_value"]
    log_comparison("exhibit 21 corporate value", value, paper["corporate_value"], allowed)
    assert value == pytest.approx(paper["corporate_value"], abs=allowed)

    returns = result["return_on_new_investment"]["by_year"]
    for line, investment in zip(returns, paper["investment"]):
        # 14.4% is rounded to 0.1 points. The two NOPATs can be 0.1 out together
        # and the investment 0.05, which moves the return by 14.4% of that.
        allowed = 0.0005 + (0.1 + 0.05 * paper["roiic"]) / investment
        log_comparison(f"exhibit 21 ROIIC year {line['year']}", line["return"], paper["roiic"], allowed)
        assert line["return"] == pytest.approx(paper["roiic"], abs=allowed)
    assert returns[-1] == {"year": 11, "return": None}


def test_with_constant_drivers_the_return_is_the_one_they_imply():
    # NOPAT added next year is growth x (1 + growth) x sales x margin x (1 - tax
    # rate); this year's investment is growth x sales x both investment rates.
    e = dcf.EXAMPLE
    implied = ((1 + e["sales_growth_rate"]) * e["operating_profit_margin"] * (1 - e["cash_tax_rate"])
               / (e["incremental_fixed_capital_rate"] + e["incremental_working_capital_rate"]))
    returns = dcf.analyse(e)["return_on_new_investment"]
    assert [line["year"] for line in returns["by_year"]] == list(range(1, 26))
    assert [line["return"] for line in returns["by_year"][:-1]] == pytest.approx([implied] * 24, rel=EXACT)
    assert returns["by_year"][-1]["return"] is None
    assert returns["over_forecast_period"] == pytest.approx(implied, rel=EXACT)


def test_a_year_that_invests_nothing_or_takes_money_out_has_no_return():
    # Made up: the book's illustration with its investment amounts replaced.
    result = dcf.analyse(changed(
        ILLUSTRATION, fixed_capital_investment=[2, 0, -3, 1], working_capital_investment=[0, 0, 1, 0],
        incremental_fixed_capital_rate=None, incremental_working_capital_rate=None, forecast_years=4))
    returns = result["return_on_new_investment"]
    assert returns["by_year"][0]["return"] == pytest.approx((13.6125 - 12.375) / 2, abs=CLOSE)
    assert [line["return"] for line in returns["by_year"][1:]] == [None, None, None]
    assert returns["over_forecast_period"] is None              # 2 + 0 - 2 = 0 invested in years 1 to 3


@pytest.mark.parametrize("changes", [{"forecast_years": 1}, {"forecast_years": None, "share_price": 250}])
def test_the_forecast_periods_figure_needs_two_years(changes):
    returns = dcf.analyse(changed(ILLUSTRATION, **changes))["return_on_new_investment"]
    assert returns["over_forecast_period"] is None and returns["by_year"][0]["return"] is not None


@pytest.mark.parametrize("method, growth", [("perpetuity", 0), ("perpetuity_with_inflation", 0.02)])
@pytest.mark.parametrize("off", [-0.001, 0.001])
def test_the_break_even_return_is_the_one_the_docstring_gives(method, growth, off):
    # Made up: NOPAT of 100 moves by "growth" in year 1, 20 is invested in year
    # 1, and year 2 earns the break-even return on it, plus or minus a little.
    # With inflation that return is 18%, far above the 8% cost of capital.
    first = 100 * (1 + growth)
    break_even = 0.08 - growth + growth * first / 20
    result = dcf.analyse({
        "sales": [1000, 1000], "cash_taxes": [0, 0], "working_capital_investment": [0, 0],
        "operating_profit": [first, first + 20 * (break_even + off)], "fixed_capital_investment": [20, 0],
        "starting_operating_profit": 100, "starting_cash_taxes": 0,
        "cost_of_capital": 0.08, "continuing_value_method": method, "inflation": 0.02,
        "nonoperating_assets": 0, "debt": 0, "shares_outstanding": 1, "forecast_years": 2,
    })
    assert result["return_on_new_investment"]["over_forecast_period"] == pytest.approx(break_even + off, abs=CLOSE)
    assert (result["existing_business"]["value_from_growth"]["corporate_value"] > 0) == (off > 0)


# --- Inputs -------------------------------------------------------------------

@pytest.mark.parametrize("given, problem", [
    ({"starting_operating_profit": 15}, "give 'starting_operating_profit' and 'starting_cash_taxes' together"),
    ({"starting_cash_taxes": 4}, "give 'starting_operating_profit' and 'starting_cash_taxes' together"),
    (dict(STARTING, starting_depreciation=4), "give 'starting_depreciation' and 'starting_maintenance_capex' together"),
    (UPKEEP, "need 'starting_operating_profit' and 'starting_cash_taxes' too"),
    (dict(STARTING, starting_cash_taxes="4"), "'starting_cash_taxes' must be a number"),
    (dict(STARTING, **UPKEEP, starting_operating_profit=None), "'starting_operating_profit' must be a number"),
    (dict(STARTING, starting_depreciation=4, starting_maintenance_capex=-6),
     "'starting_maintenance_capex' must not be negative"),
])
def test_bad_starting_figures_are_refused_with_the_other_problems(given, problem):
    with pytest.raises(dcf.InputError) as caught:
        dcf.analyse({**ILLUSTRATION, **given, "price": 40})
    text = " | ".join(caught.value.problems)
    assert problem in text and "'price' is not an input" in text


# --- The command line ---------------------------------------------------------

def test_without_the_starting_figures_the_report_says_what_it_needs(run, save):
    code, text, _ = run(save(ILLUSTRATION))
    assert code == 0
    assert ("cannot be worked out: it needs `starting_operating_profit` and `starting_cash_taxes` (year 0)."
            in text)
    assert "Existing-business value per share" not in text
    _, out, _ = run(save(ILLUSTRATION), "--json")
    assert json.loads(out)["existing_business"] is None


def test_the_report_and_json_from_start_to_finish(run, save):
    inputs = save(dict(WITH_STARTING, share_price=250))
    code, text, err = run(inputs, "--log-level", "INFO")
    assert code == 0
    assert "Owner earnings of year 0: 11.25 = operating profit 15.00 - cash taxes 3.75. No maintenance capex" in text
    assert "ASSUMED to equal depreciation" in text
    assert "**Existing-business value per share: 191.25**" in text
    assert "**Value from growth: 65.82 a share**" in text                       # 257.07 - 191.25
    assert "| 8% | 191.25 | 23.5% |" in text                                    # 1 - 191.25 / 250
    assert "**Over the 5-year forecast period: 49.5%**" in text                 # 1.1 x 15% x 75% / 25%
    assert text.index("## Value by forecast period") < text.index("## The existing business")
    assert "INFO: existing-business value per share 191.2500" in err
    assert "INFO: return on new investment 0.4950" in err
    _, out, _ = run(inputs, "--json")
    existing = json.loads(out)["existing_business"]
    assert existing["value_per_share"] == pytest.approx(191.25, abs=CLOSE)
    assert existing["value_from_growth"]["value_per_share"] == pytest.approx(65.82, abs=BOOK)


def test_the_report_names_a_given_maintenance_capex(run, save):
    _, text, _ = run(save(dict(WITH_STARTING, **UPKEEP)))
    assert "Owner earnings of year 0: 9.25 = " in text
    assert "+ depreciation 4.00 - maintenance capex 6.00." in text
    assert "ASSUMED" not in text
