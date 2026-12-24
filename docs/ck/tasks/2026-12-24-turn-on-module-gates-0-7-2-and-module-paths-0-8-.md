# Quick change: Turn on module-gates 0.7.2 and module-paths 0.8.0

Path: quick
Status: done
Format: 2
Base: 4875d63bc4c9a0b9228ffeee100d01bca1eabb40
Start: 2026-12-24T18:52:47+00:00

## DoD

The lock pins the content of both modules in modules/, and ck info reports no problem.

## Old tests

```json
{"files": [], "command": null, "result": "not run", "reason": "the task changed no existing test file and added no file that can switch old tests off"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src python3 -m ck info --offline --require-modules module-gates", "expect": "differs from the pin in adlc.lock.json", "result": {"tree": "b7784b7b9a4bcc40a95e42bdc930d3e63a93eb15", "at": "2026-12-24T18:52:47+00:00", "final": 0, "old": 1}}
```
