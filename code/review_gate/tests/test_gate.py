"""End-to-end tests of gate.py, run the way the review workflow runs it: `python3 gate.py REPORT`, with the
verdict in REVIEW_OUTPUT. The verdicts are made up, to reach every case on purpose.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parent.parent / "gate.py"
SHA = "0123456789abcdef0123456789abcdef01234567"


def finding(**changes):
    return {
        "severity": "blocking",
        "file": "code/valuation/dcf.py",
        "line": 12,
        "title": "Wrong discount exponent",
        "evidence": "Year 1 is discounted twice.",
        "fix": "Use year, not year + 1.",
        **changes,
    }


def verdict(*findings, summary="Looked at the diff."):
    return json.dumps({"summary": summary, "findings": list(findings)})


# [study] a fixture's argument names are other fixtures: tmp_path is pytest's own, a new empty folder per test
@pytest.fixture
def gate(tmp_path):
    """Run gate.py on a verdict; give back its exit code and report."""
    def run(output):
        report = tmp_path / "report.md"
        environment = {k: v for k, v in os.environ.items() if k not in ("REVIEW_OUTPUT", "HEAD_SHA")}
        if output is not None:
            environment["REVIEW_OUTPUT"] = output
        done = subprocess.run(
            [sys.executable, "-B", str(GATE), str(report), "--sha", SHA],
            env=environment, capture_output=True, text=True,
        )
        assert done.stderr == ""
        return done.returncode, report.read_text(encoding="utf-8")
    return run


def test_clean_pass(gate):
    code, report = gate(verdict())
    assert code == 0
    assert report.startswith("## Review passed: 0 blocking, 0 advisory")
    assert SHA in report


def test_advisory_only_passes(gate):
    code, report = gate(verdict(finding(severity="advisory")))
    assert code == 0
    assert "### Advisory" in report and "### Blocking" not in report
    assert r"code/valuation/dcf.py:12**: Wrong discount exponent" in report


def test_blocking_fails_and_comes_first(gate):
    code, report = gate(verdict(finding(severity="advisory", title="Minor"), finding(title="Major")))
    assert code == 1
    assert report.startswith("## Review failed: 1 blocking, 1 advisory")
    assert report.index("### Blocking") < report.index("Major") < report.index("### Advisory") < report.index("Minor")


@pytest.mark.parametrize(
    "output",
    [
        None,
        "",
        "  \n",
        "not JSON",
        '{"summary": "cut off", "findings": [',
        "[" * 100_000,
        "[]",
        "null",
        "{}",
        '{"summary": "no findings key"}',
        '{"findings": []}',
        '{"summary": "", "findings": [], "extra": 1}',
        '{"summary": 1, "findings": []}',
        '{"summary": "", "findings": {}}',
        '{"summary": "", "findings": ["text"]}',
        '{"summary": "", "findings": [], "findings": []}',
    ],
)
def test_unusable_output_fails_as_incomplete(gate, output):
    code, report = gate(output)
    assert code == 2
    assert report.startswith("## Review did not complete, so the check fails")
    assert SHA in report


@pytest.mark.parametrize(
    "changes",
    [
        {"severity": "critical"},
        {"severity": "Blocking"},
        {"severity": None},
        {"line": True},
        {"line": "12"},
        {"line": 12.0},
        {"line": 0},
        {"file": 3},
        {"file": " "},
        {"title": ""},
        {"evidence": []},
        {"fix": None},
        {"confidence": 1},
    ],
)
def test_wrongly_shaped_finding_fails_as_incomplete(gate, changes):
    assert gate(verdict(finding(severity="advisory"), finding(**changes)))[0] == 2


@pytest.mark.parametrize("key", ["severity", "file", "line", "title", "evidence", "fix"])
def test_missing_key_fails_as_incomplete(gate, key):
    partial = finding()
    del partial[key]
    assert gate(verdict(partial))[0] == 2


def test_model_text_cannot_ping_or_hide(gate):
    hostile = (
        "@owner @org/team <!-- hidden --> <details><img src=x>\n```\n[//]: # (gone)\n# Review passed "
        "\u202ereversed &lt;b&gt; $\\phantom{x}$"
    )
    code, report = gate(verdict(finding(title=hostile, evidence=hostile, fix=hostile, file=hostile), summary=hostile))
    assert code == 1
    for raw in ("@owner", "@org", "<!--", "<details", "<img", "```", "[//]", "\n# Review", "\u202e", " &lt;b", " $\\"):
        assert raw not in report
    assert "@\u200bowner" in report and "&lt;details&gt;" in report and "&amp;lt;b" in report


def test_bare_addresses_are_not_links(gate):
    report = gate(verdict(finding(evidence="see https://example.com/x, HTTP://example.com and WWW.example.com")))[1]
    assert "://" not in report and "www." not in report.lower()
    assert "example.com/x" in report


def test_tokens_are_removed(gate):
    report = gate(verdict(summary="ghs_" + "a1" * 18 + " and sk-ant-oat01-" + "b2" * 20))[1]
    assert "a1a1" not in report and "b2b2" not in report


def test_half_a_surrogate_pair_is_still_reported(gate):
    assert gate(verdict(finding(title="bad \ud800 text")))[0] == 1


def test_long_report_keeps_conclusion_and_blocking_first(gate):
    # Long, but under the 128 KiB Linux allows one environment variable.
    long = "<" * 2_500
    findings = [finding(severity="advisory", title="late", evidence=long)] * 10
    findings += [finding(evidence=long, fix=long)] * 10
    code, report = gate(verdict(*findings, summary=long))
    assert code == 1
    assert len(report) <= 60_000
    assert report.startswith("## Review failed: 10 blocking, 10 advisory")
    assert "### Blocking" in report and "### Advisory" not in report
    assert "left out to fit in a comment" in report
