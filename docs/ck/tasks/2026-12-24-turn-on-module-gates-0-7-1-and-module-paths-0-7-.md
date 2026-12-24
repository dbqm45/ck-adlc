# Quick change: Turn on module-gates 0.7.1 and module-paths 0.7.0

Path: quick
Status: done
Format: 2
Base: 9fdf12cd8f3ca92023ba00137f72978d91b1dcb6
Start: 2026-12-24T12:20:40+00:00

## DoD

The pins in adlc.lock.json match the modules in modules/, checked by the CI job required-modules.

## Tests

```json
{"cmd": "PYTHONPATH=src python3 -m ck info --offline --require-modules module-gates", "expect": "differs from the pin in adlc.lock.json", "result": {"tree": "3818ad2b34a40a2c1c28a6b0d82e67ebdbfe1a39", "at": "2026-12-24T12:20:41+00:00", "final": 0, "old": 1}}
```
