#!/usr/bin/env python3
"""Turn a review agent's verdict into pass or fail, and write the report of it.

    REVIEW_OUTPUT='{"summary": ..., "findings": [...]}' python3 gate.py REPORT.md [--sha COMMIT]

AGENTS.md beside this file describes the verdict, the report and the exit codes.
"""

import argparse
import json
import os
import re
import sys
import unicodedata

PASSED, BLOCKED, INCOMPLETE = 0, 1, 2

VERDICT_KEYS = {"summary", "findings"}
FINDING_KEYS = {"severity", "file", "line", "title", "evidence", "fix"}
SEVERITIES = ("blocking", "advisory")

# GitHub rejects a comment over 65536 characters; the rest is room for what the workflow adds.
REPORT_LIMIT = 60_000
# Most characters shown of one text the model wrote, so one finding cannot fill the report.
FIELD_LIMIT = 2_000
# Room kept for the line that says findings were left out.
NOTE_ROOM = 200

# [study] str.maketrans builds a table for str.translate, which replaces every character in one pass, so the
#         "&" of an "&lt;" it has just written is not escaped a second time
MARKDOWN = str.maketrans(
    {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        # A zero-width space after the @ stops GitHub from reading a mention.
        "@": "@\u200b",
        **{character: "\\" + character for character in "\\`*_[]()!#~|$"},
    }
)

# The shapes of GitHub and Anthropic tokens. The reviewing job holds one of each.
TOKEN = re.compile(r"(?:gh[pousr]_|github_pat_|sk-ant-)[A-Za-z0-9_-]{10,}")


# GitHub turns a bare address into a link when it sees one of these.
ADDRESS = re.compile(r"://|www\.", re.IGNORECASE)


class BadVerdict(Exception):
    """The verdict is not in the agreed shape."""


# [study] json.loads calls object_pairs_hook with each object's (key, value) pairs; without it, a key given
#         twice silently keeps only the last value, so a second "findings": [] would erase the first
def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise BadVerdict("an object has the same key twice")
    return result


def check_keys(value, keys, where):
    if not isinstance(value, dict):
        raise BadVerdict(f"{where} is not an object")
    if set(value) != keys:
        raise BadVerdict(f"{where} does not have exactly the keys {', '.join(sorted(keys))}")


def check_finding(finding, where):
    check_keys(finding, FINDING_KEYS, where)
    for key in ("severity", "file", "title", "evidence", "fix"):
        if not isinstance(finding[key], str):
            raise BadVerdict(f"{where}.{key} is not a string")
    if finding["severity"] not in SEVERITIES:
        raise BadVerdict(f"{where}.severity is not one of {', '.join(SEVERITIES)}")
    # [study] bool is a subclass of int, so isinstance(True, int) is True; type() tells them apart
    if type(finding["line"]) is not int or finding["line"] < 1:
        raise BadVerdict(f"{where}.line is not a whole number from 1")
    if not finding["file"].strip() or not finding["title"].strip():
        raise BadVerdict(f"{where} has an empty file or title")


def parse_verdict(text):
    """The verdict in text. Raises BadVerdict unless it is exactly in the agreed shape."""
    if not text.strip():
        raise BadVerdict("there is no verdict: the review produced no output")
    try:
        verdict = json.loads(text, object_pairs_hook=unique_keys)
    except (ValueError, RecursionError) as error:
        raise BadVerdict("the verdict is not valid JSON") from error
    check_keys(verdict, VERDICT_KEYS, "the verdict")
    if not isinstance(verdict["summary"], str):
        raise BadVerdict("summary is not a string")
    if not isinstance(verdict["findings"], list):
        raise BadVerdict("findings is not a list")
    for index, finding in enumerate(verdict["findings"]):
        check_finding(finding, f"findings[{index}]")
    return verdict


def safe(text):
    """Model text as one line of inert Markdown: no mention, HTML, link, hidden character or token."""
    text = TOKEN.sub("(token removed)", text)
    # [study] Unicode categories starting with "C" are control and format characters, among them the
    #         invisible ones and those that reverse the reading direction
    text = "".join(" " if unicodedata.category(c).startswith("C") else c for c in text)
    # One line, so the text cannot start a heading, a code fence or any other block of its own.
    text = " ".join(text.split())
    if len(text) > FIELD_LIMIT:
        text = text[:FIELD_LIMIT] + " (cut)"
    # A zero-width space after the first character breaks the address, and it still reads the same.
    text = ADDRESS.sub(lambda match: match[0][0] + "\u200b" + match[0][1:], text)
    return text.translate(MARKDOWN)


def finding_block(finding):
    return (
        f"- **{safe(finding['file'])}:{finding['line']}**: {safe(finding['title'])}\n"
        f"  - Evidence: {safe(finding['evidence'])}\n"
        f"  - Fix: {safe(finding['fix'])}\n"
    )


def heading(conclusion, sha):
    return f"## {conclusion}\n\nReviewed commit: {safe(sha) or 'unknown'}\n"


def fit(head, sections):
    """head, then as many finding blocks as stay under REPORT_LIMIT, in order."""
    report, left_out = head, 0
    for title, blocks in sections:
        pending = f"\n### {title}\n\n"
        for block in blocks:
            piece = pending + block
            if left_out or len(report) + len(piece) > REPORT_LIMIT - NOTE_ROOM:
                left_out += 1
                continue
            report, pending = report + piece, ""
    if left_out:
        report += f"\n{left_out} more finding(s) left out to fit in a comment. They count towards the result.\n"
    return report


def review_report(verdict, sha):
    """The report of a valid verdict, and the exit code it means."""
    blocking, advisory = ([f for f in verdict["findings"] if f["severity"] == s] for s in SEVERITIES)
    conclusion = f"Review failed: {len(blocking)} blocking" if blocking else "Review passed: 0 blocking"
    head = heading(f"{conclusion}, {len(advisory)} advisory", sha) + f"\n{safe(verdict['summary'])}\n"
    sections = [
        ("Blocking", [finding_block(f) for f in blocking]),
        ("Advisory", [finding_block(f) for f in advisory]),
    ]
    return fit(head, sections), BLOCKED if blocking else PASSED


def incomplete_report(reason, sha):
    return (
        heading("Review did not complete, so the check fails", sha)
        + f"\n{safe(reason)}. See the workflow run's log, then run the job again.\n"
    )


def judge(text, sha):
    try:
        verdict = parse_verdict(text)
    except BadVerdict as error:
        return incomplete_report(str(error), sha), INCOMPLETE
    return review_report(verdict, sha)


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Judge the review verdict in $REVIEW_OUTPUT.")
    parser.add_argument("report", help="where to write the Markdown report")
    parser.add_argument("--sha", default=os.environ.get("HEAD_SHA", ""), help="the reviewed commit ($HEAD_SHA)")
    options = parser.parse_args(arguments)
    report, code = judge(os.environ.get("REVIEW_OUTPUT", ""), options.sha)
    # JSON can spell half of a surrogate pair, which UTF-8 cannot write; "replace" writes "?" for it.
    with open(options.report, "w", encoding="utf-8", errors="replace") as file:
        file.write(report)
    print(report.partition("\n")[0].lstrip("# "))
    return code


if __name__ == "__main__":
    sys.exit(main())
