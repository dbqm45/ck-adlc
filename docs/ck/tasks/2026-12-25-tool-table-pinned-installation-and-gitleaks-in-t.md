# Quick change: Tool table, pinned installation and gitleaks in the docs

Path: quick
Status: done
Format: 2
Base: f1017080633aee3952a7f51c0c17736781bad64a
Start: 2026-12-25T09:38:27+00:00

## DoD

The docs say per tool what is a hard block and what a request, how to install a pinned version with a checksum, and how to run gitleaks in CI beside our scan.

## Old tests

```json
{"files": ["tests/test_docs.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_docs.PinnedDocsTest", "expect": "no pinned installation in the docs", "result": {"tree": "0131ba11909166881d47402457e05c03f71785d0", "at": "2026-12-25T09:46:35+00:00", "final": 0, "old": 1}}
```

## Report

```text
Report of the harness: Tool table, pinned installation and gitleaks in the docs
Path: quick. Status: `done`. Proof from 2026-12-25T09:52:29+00:00.

What was checked:
- the quick change
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_docs.PinnedDocsTest
  on the old version: fails with the expected message `no pinned installation in the docs` (exit code 1)
  on the final version: passes
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- the change is over the limits of a quick change and needs a plan: 135 changed lines (limit 100); 6 files (limit 5)

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
