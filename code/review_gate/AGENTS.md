# The review gate

This file provides guidance to coding agents when working in this directory. The repository's own `AGENTS.md`, at the top, still applies.

`gate.py` turns the review agent's verdict into pass or fail. `.github/workflows/review.yml` (at the top of the repository) runs it on each pull request: the model writes the findings, this script alone decides. It uses the Python standard library only and runs as plain `python3 gate.py`.

```
REVIEW_OUTPUT="$verdict" python3 gate.py REPORT.md [--sha COMMIT]
```

## Input

`REVIEW_OUTPUT` holds the verdict as JSON. Pass it through the environment, never as part of a shell command: the model wrote it.

```json
{"summary": "text",
 "findings": [{"severity": "blocking", "file": "path", "line": 1, "title": "text", "evidence": "text", "fix": "text"}]}
```

Every key shown is required and no other is allowed. `severity` is `blocking` or `advisory`; `line` is a whole number from 1; `file` and `title` are not empty. `findings` may be empty. The same shape is written as a JSON schema in `review.yml` (`--json-schema`): change both together.

Linux caps one environment variable at 128 KiB. A larger verdict stops the workflow's step before the script starts: the job fails, with no report.

`--sha` is the reviewed commit; without it `HEAD_SHA` is used.

## Output

A Markdown report at `REPORT.md`: the conclusion, the commit, the summary, then the blocking and the advisory findings, each with `file:line`. It stays under 60000 characters by leaving out findings from the end. The model's text is made inert: no mentions, HTML, links or hidden characters, and nothing shaped like a GitHub or Anthropic token.

| Exit code | Meaning |
|---|---|
| 0 | a valid verdict with no blocking finding |
| 1 | at least one blocking finding |
| 2 | the review did not complete: the verdict is empty, not JSON or not in this shape |

**It fails closed.** Anything it cannot read as a clean verdict is a failure; keep it that way.

## Tests

From this directory: `uv run --no-project --with pytest python -B -m pytest tests`, or `make test MODULE=review_gate` from `code/`.

The workflow takes `gate.py` from the pull request's base commit, so a change here takes effect after it is merged; the tests are what check it before.
