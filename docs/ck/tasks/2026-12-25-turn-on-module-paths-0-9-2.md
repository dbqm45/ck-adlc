# Quick change: Turn on module-paths 0.9.2

Path: quick
Status: done
Format: 2
Base: 44f15d668956d4c378bd56544a245b2fc6cbecb6
Start: 2026-12-25T16:50:22+00:00

## DoD

The lock pins the content of module-paths 0.9.2 from modules/, and ck info reports no problem.

## Old tests

```json
{"files": [], "command": null, "result": "not run", "reason": "the task changed no existing test file and added no file that can switch old tests off"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src python3 -c \"import json, pathlib; from ck import modules as m; r = pathlib.Path.cwd(); pin = json.load(open('adlc.lock.json'))['modules']['module-paths']; assert m.digest(m.read_dir(m.source_of_pin(pin, r).path)) == pin['sha256'], 'module-paths differs from its pin'; print(pin['version'])\"", "expect": "module-paths differs from its pin", "result": {"tree": "a6e5b46ed91a735f8183bb590045a0e02c081061", "at": "2026-12-25T16:50:38+00:00", "final": 0, "old": 1}}
```

## Report

```text
Report of the harness: Turn on module-paths 0.9.2
Path: quick. Status: `done`. Proof from 2026-12-25T16:50:39+00:00.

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
