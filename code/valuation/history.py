#!/usr/bin/env python3
"""Returns on capital worked out from past financial statements. It values
nothing: dcf.py does that.

SOURCE
    Mauboussin and Callahan, "Return on Invested Capital" (2022): ROIC on
    average capital (page 7) and incremental ROIC (page 22). The tests in
    tests/test_history.py check this program against published figures.

RETURN ON INVESTED CAPITAL (each year)
    ROIC = NOPAT / the average of invested capital at the end of the year and
           at the end of the year before
    Published figures define invested capital in different ways, so compare a
    company only with figures built the same way.

INCREMENTAL ROIC (for the latest year, over 1, 3 and 5 years)
    What the money put in lately has earned. Capital invested in one year is
    taken to earn from the next, so the capital is counted one year earlier:
      over k years = (NOPAT of the latest year - NOPAT k years before)
                     / (invested capital 1 year before - invested capital k+1 years before)
    One year is noisy; look at 3 and 5 first. It is not workable when invested
    capital did not grow.

HOW TO RUN IT
    python3 history.py inputs.json           print the report
    python3 history.py inputs.json --json    print the same results as JSON
    python3 history.py --example             print an example inputs file
    --log-level DEBUG|INFO|WARNING|ERROR     how much to log to stderr (default WARNING):
                                               DEBUG    the inputs, once checked
                                               INFO     the answers, and the inputs file read
                                               ERROR    an inputs file that cannot be read
                                                        or is rejected (always shown)

THE INPUTS FILE (JSON)
    Lists with one entry per fiscal year, oldest first, all the same length.
    Money amounts use one unit, for example $ millions. null marks a figure
    that is missing.
      years               whole numbers in a row with none left out; required
      nopat               operating profit less cash taxes
      invested_capital    at the year end
    Every list but years may be left out. Nothing is filled in for a missing
    list or figure: what needs it is reported as "cannot be worked out", with
    the reason.
    Any key that starts with "_" is ignored, so notes and sources can live in
    the file.

THE OUTPUT (--json)
    Each result has a "reason", null when it could be worked out. When it could
    not, "reason" says why and the answer is null.
      roic                per year: year, average_invested_capital, roic, reason
      incremental_roic    per span: years (1, 3, 5), added_nopat, added_capital,
                          return, reason
"""

import argparse
import json
import logging
import sys

from dcf import InputError, is_number, is_whole_number, markdown_table, money, percent, years_text

SPANS = (1, 3, 5)            # the years incremental ROIC is measured over
LISTS = ("nopat", "invested_capital")      # the yearly lists that may be given

# The program's log, on stderr. main() sets its level from --log-level.
log = logging.getLogger("history")

# Microsoft, $ billions, fiscal years to June, from "Return on Invested
# Capital", exhibits 2 and 4.
EXAMPLE = {
    "years": [2020, 2021, 2022],
    "nopat": [48, 62, 70],
    "invested_capital": [96, 120, 165],
}


# ---------------------------------------------------------------------------
# Checking the inputs
# ---------------------------------------------------------------------------

def years_problems(years):
    """The years must be whole numbers in a row, or a change from one year to the next has no meaning."""
    if not isinstance(years, list) or not years or not all(is_whole_number(year) for year in years):
        return ["'years' must be a list of whole numbers, oldest first"]
    if years != list(range(years[0], years[0] + len(years))):
        return ["'years' must run oldest first with no year left out or repeated (mark a missing figure null)"]
    return []


def list_problems(key, values, count):
    """The problems with one yearly list, which must have an entry for each of the years."""
    if not isinstance(values, list):
        return [f"'{key}' must be a list with one entry per year"]
    problems = [] if count is None or len(values) == count else [
        f"'{key}' has {len(values)} entries for {years_text(count)}"]
    return problems + [f"'{key}' entry {position} must be a number, or null when it is missing"
                       for position, value in enumerate(values, 1) if value is not None and not is_number(value)]


def check_inputs(raw):
    """Return the inputs without their "_" notes, or raise InputError with every problem."""
    if not isinstance(raw, dict):
        raise InputError(["the inputs file must hold one JSON object: { ... }"])
    inp = {key: value for key, value in raw.items() if not key.startswith("_")}
    problems = [f"'{key}' is not an input this program knows" for key in inp if key != "years" and key not in LISTS]
    problems += years_problems(inp["years"]) if "years" in inp else ["'years' is missing"]
    count = len(inp["years"]) if isinstance(inp.get("years"), list) else None
    for key in LISTS:
        if key in inp:
            problems += list_problems(key, inp[key], count)
    if problems:
        raise InputError(problems)
    log.debug("inputs checked: %s", inp)
    return inp


# ---------------------------------------------------------------------------
# The figures
# ---------------------------------------------------------------------------

def missing(inp, needed):
    """Why the (list, position) figures needed are not all there, or None when they are."""
    reasons = []
    for key, position in needed:
        year = inp["years"][0] + position
        if key not in inp:
            reasons.append(f"'{key}' is not given")
        elif position < 0:
            reasons.append(f"'{key}' of {year} is needed, before the first year given")
        elif inp[key][position] is None:
            reasons.append(f"'{key}' of {year} is missing")
    return "; ".join(dict.fromkeys(reasons)) or None


def roic(inp, position):
    """One year's NOPAT over the average of its opening and closing invested capital."""
    year, average, value = inp["years"][position], None, None
    reason = missing(inp, [("nopat", position), ("invested_capital", position - 1), ("invested_capital", position)])
    if not reason:
        average = (inp["invested_capital"][position - 1] + inp["invested_capital"][position]) / 2
        if average > 0:
            value = inp["nopat"][position] / average
            log.info("ROIC %d: %.4f", year, value)
        else:
            reason = "average invested capital is not above 0"
    return {"year": year, "average_invested_capital": average, "roic": value, "reason": reason}


def incremental_roic(inp, span):
    """Mauboussin's ROIIC for the latest year over a number of years, the capital one year earlier."""
    last = len(inp["years"]) - 1
    added_nopat, added_capital, value = None, None, None
    reason = missing(inp, [("nopat", last), ("nopat", last - span),
                           ("invested_capital", last - 1), ("invested_capital", last - span - 1)])
    if not reason:
        added_nopat = inp["nopat"][last] - inp["nopat"][last - span]
        added_capital = inp["invested_capital"][last - 1] - inp["invested_capital"][last - span - 1]
        if added_capital > 0:
            value = added_nopat / added_capital
            log.info("incremental ROIC over %s: %.4f", years_text(span), value)
        else:
            reason = "invested capital did not grow"
    return {"years": span, "added_nopat": added_nopat, "added_capital": added_capital, "return": value,
            "reason": reason}


def analyse(raw):
    """Check the inputs and work out both returns."""
    inp = check_inputs(raw)
    return {
        "inputs": inp,
        "roic": [roic(inp, position) for position in range(len(inp["years"]))],
        "incremental_roic": [incremental_roic(inp, span) for span in SPANS],
    }


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

def amount(value):
    return "n/a" if value is None else money(value)


def cannot(reason):
    """The last column of a table: why a figure is not there."""
    return f"cannot be worked out: {reason}" if reason else ""


def report(result):
    """The results as a short Markdown report."""
    out = ["# Returns on capital", "", "## Return on invested capital (ROIC)", "",
            "NOPAT over the average of opening and closing invested capital.", "",
            markdown_table(["Year", "Average invested capital", "ROIC", ""], [
                [str(line["year"]), amount(line["average_invested_capital"]), percent(line["roic"]),
                 cannot(line["reason"])] for line in result["roic"]])]
    out += ["", f"## Incremental ROIC, to {result['inputs']['years'][-1]}", "",
            "NOPAT added per $1 of capital added, the capital one year earlier.", "",
            markdown_table(["Over", "NOPAT added", "Capital added", "Incremental ROIC", ""], [
                [years_text(line["years"]), amount(line["added_nopat"]), amount(line["added_capital"]),
                 percent(line["return"]), cannot(line["reason"])] for line in result["incremental_roic"]])]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="ROIC and incremental ROIC from past financial statements. "
                    "The comment at the top of history.py explains the inputs.")
    parser.add_argument("inputs", nargs="?", help="JSON file with the inputs")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument("--example", action="store_true", help="print an example inputs file")
    parser.add_argument("--log-level", default="WARNING", choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="how much to log to stderr (default WARNING)")
    args = parser.parse_args(argv)

    # As in dcf.py: the log goes to stderr, never into the report or JSON on stdout.
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    handler.setLevel(args.log_level)
    level = log.level
    log.addHandler(handler)
    log.setLevel(min(getattr(logging, args.log_level), logging.getLogger().getEffectiveLevel()))
    try:
        return run(args, parser)
    finally:
        log.removeHandler(handler)
        log.setLevel(level)


def run(args, parser):
    if args.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    if not args.inputs:
        parser.error("give an inputs file, or --example")
    try:
        with open(args.inputs, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError) as error:      # no such file, or not valid JSON
        log.error("Cannot read %s: %s", args.inputs, error)
        return 2
    log.info("read %s", args.inputs)
    try:
        result = analyse(raw)
    except InputError as error:
        log.error("Inputs rejected:\n- %s", "\n- ".join(error.problems))
        return 2
    print(json.dumps(result, indent=2) if args.json else report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
