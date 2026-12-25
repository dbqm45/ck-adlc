# Quick change: Turn on module-gates 0.8.0

Path: quick
Status: done
Format: 2
Base: 37b801e64e777f501a1e2cc7d259411b500b58bd
Start: 2026-12-25T17:48:56+00:00

## DoD

The lock pins the content of module-gates 0.8.0 from modules/, and ck info reports no problem.

## Old tests

```json
{"files": [], "command": null, "result": "not run", "reason": "the task changed no existing test file and added no file that can switch old tests off"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src python3 -c \"import json, pathlib; from ck import modules as m; r = pathlib.Path.cwd(); pin = json.load(open('adlc.lock.json'))['modules']['module-gates']; assert m.digest(m.read_dir(m.source_of_pin(pin, r).path)) == pin['sha256'], 'module-gates differs from its pin'; print(pin['version'])\"", "expect": "module-gates differs from its pin", "result": {"tree": "ec5b15526b86d3bb7c0804a3f49a6a7a622634c8", "at": "2026-12-25T17:48:58+00:00", "final": 0, "old": 1}}
```

## Report

```text
Report of the harness: Turn on module-gates 0.8.0
Path: quick. Status: `done`. Proof from 2026-12-25T17:48:59+00:00.

What was checked:
- the quick change
  command: PYTHONPATH=src python3 -c "import json, pathlib; from ck import modules as m; r = pathlib.Path.cwd(); pin = json.load(open('adlc.lock.json'))['modules']['module-gates']; assert m.digest(m.read_dir(m.source_of_pin(pin, r).path)) == pin['sha256'], 'module-gates differs from its pin'; print(pin['version'])"
  on the old version: fails with the expected message `module-gates differs from its pin` (exit code 1)
  on the final version: passes
- old tests on the new code: not run, because the task changed no existing test file and added no file that can switch old tests off

Open points:
- none

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
