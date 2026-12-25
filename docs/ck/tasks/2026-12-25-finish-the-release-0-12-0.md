# Quick change: Finish the release 0.12.0

Path: quick
Status: done
Format: 2
Base: e5e9c8f6dd8301b24487fa9df689905b7ce68f51
Start: 2026-12-25T20:46:10+00:00

## DoD

module-paths 0.9.3 needs ck 0.12.0 or newer and is pinned in this repo, and docs/installation.md installs release 0.12.0 by its commit.

## Old tests

```json
{"files": [], "command": null, "result": "not run", "reason": "the task changed no existing test file and added no file that can switch old tests off"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src python3 -c \"import json, pathlib; from ck import modules as m; r = pathlib.Path.cwd(); pin = json.load(open('adlc.lock.json'))['modules']['module-paths']; src = m.source_of_pin(pin, r).path; assert json.load(open(src / 'ck-module.json'))['core'].startswith('>=0.12.0'), 'module-paths accepts an older ck'; assert m.digest(m.read_dir(src)) == pin['sha256'], 'module-paths differs from its pin'; print(pin['version'])\"", "expect": "module-paths accepts an older ck", "result": {"tree": "301c9123fb921075d58132aec123bbecdbe25897", "at": "2026-12-25T20:46:22+00:00", "final": 0, "old": 1}}
```

## Report

```text
Report of the harness: Finish the release 0.12.0
Path: quick. Status: `done`. Proof from 2026-12-25T20:46:22+00:00.

What was checked:
- the quick change
  command: PYTHONPATH=src python3 -c "import json, pathlib; from ck import modules as m; r = pathlib.Path.cwd(); pin = json.load(open('adlc.lock.json'))['modules']['module-paths']; src = m.source_of_pin(pin, r).path; assert json.load(open(src / 'ck-module.json'))['core'].startswith('>=0.12.0'), 'module-paths accepts an older ck'; assert m.digest(m.read_dir(src)) == pin['sha256'], 'module-paths differs from its pin'; print(pin['version'])"
  on the old version: fails with the expected message `module-paths accepts an older ck` (exit code 1)
  on the final version: passes
- old tests on the new code: not run, because the task changed no existing test file and added no file that can switch old tests off

Open points:
- none

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
