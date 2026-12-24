# Quick change: Run the tests of CI in parallel

Path: quick
Status: done
Format: 2
Base: 278485d4f5c6f612eec0e42bdd98e677b95aa4fb
Start: 2026-12-24T13:22:46+00:00

## DoD

The CI job test runs scripts/verify.py in parallel, on Windows in two parts, and every test class still runs exactly once.

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_verify.VerifyTest.test_ci_runs_every_part", "expect": "python scripts/verify.py test --part ${{ matrix.part }}' not found in", "result": {"tree": "6542ccb2d4ccd858bb17345c92fee2df555b4116", "at": "2026-12-24T13:26:39+00:00", "final": 0, "old": 1}}
```
