# Quick change: Turn on module-paths 0.9.1

Path: quick
Status: done
Format: 2
Base: 66a2fa9c522fec5048c6e33d68eea6f35798116b
Start: 2026-12-25T09:21:19+00:00

## DoD

The lock pins the content of module-paths 0.9.1 from modules/, and ck info reports no problem.

## Old tests

```json
{"files": [], "command": null, "result": "not run", "reason": "the task changed no existing test file and added no file that can switch old tests off"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src python3 -c \"import json, pathlib; from ck import modules as m; r = pathlib.Path.cwd(); pin = json.load(open('adlc.lock.json'))['modules']['module-paths']; assert m.digest(m.read_dir(m.source_of_pin(pin, r).path)) == pin['sha256'], 'module-paths differs from its pin'; print(pin['version'])\"", "expect": "module-paths differs from its pin", "result": {"tree": "3ad8e6c84ac42f451a49e78d65cc68b15225692b", "at": "2026-12-25T09:21:38+00:00", "final": 0, "old": 1}}
```

## Report

```text
Report of the harness: Turn on module-paths 0.9.1
Path: quick. Status: `done`. Proof from 2026-12-25T09:21:39+00:00.

What was checked:
- the quick change
  command: PYTHONPATH=src python3 -c "import json, pathlib; from ck import modules as m; r = pathlib.Path.cwd(); pin = json.load(open('adlc.lock.json'))['modules']['module-paths']; assert m.digest(m.read_dir(m.source_of_pin(pin, r).path)) == pin['sha256'], 'module-paths differs from its pin'; print(pin['version'])"
  on the old version: fails with the expected message `module-paths differs from its pin` (exit code 1)
  on the final version: passes
- old tests on the new code: not run, because the task changed no existing test file and added no file that can switch old tests off

Open points:
- none

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
