# Quick change: Enable teams in this repo

Path: quick
Status: done
Format: 2
Base: 1980a551c48b00ead534d2a85def7d81f78a135f
Start: 2026-12-27T04:49:53+00:00

## DoD

module-paths 0.10.0, module-team and module-team-it are installed here, ck info reports no problems and the team it is on the list.

## Old tests

```json
{"files": [], "command": null, "result": "not run", "reason": "the task changed no existing test file and added no file that can switch old tests off"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src python3 -c \"import json, pathlib; from ck import modules as m; pins = json.loads(pathlib.Path(\\\"adlc.lock.json\\\").read_text())[\\\"modules\\\"]; on = json.loads(pathlib.Path(\\\"adlc.config.json\\\").read_text())[\\\"modules\\\"][\\\"enabled\\\"]; bad = [n for n in (\\\"module-gates\\\", \\\"module-paths\\\", \\\"module-team\\\", \\\"module-team-it\\\") if n not in on or pins.get(n, {}).get(\\\"sha256\\\") != m.digest(m.read_dir(pathlib.Path(\\\"modules\\\") / n))]; assert not bad, f\\\"not enabled from its source: {bad}\\\"\"", "expect": "not enabled from its source: ['module-paths', 'module-team', 'module-team-it']", "result": {"tree": "349945b2e3ac3993230605c3709b2c7fcea0e2d1", "at": "2026-12-27T04:50:08+00:00", "final": 0, "old": 1}}
```

## Report

```text
Report of the harness: Enable teams in this repo
Path: quick. Status: `done`. Proof from 2026-12-27T04:50:09+00:00.

What was checked:
- the quick change
  command: PYTHONPATH=src python3 -c "import json, pathlib; from ck import modules as m; pins = json.loads(pathlib.Path(\"adlc.lock.json\").read_text())[\"modules\"]; on = json.loads(pathlib.Path(\"adlc.config.json\").read_text())[\"modules\"][\"enabled\"]; bad = [n for n in (\"module-gates\", \"module-paths\", \"module-team\", \"module-team-it\") if n not in on or pins.get(n, {}).get(\"sha256\") != m.digest(m.read_dir(pathlib.Path(\"modules\") / n))]; assert not bad, f\"not enabled from its source: {bad}\""
  on the old version: fails with the expected message `not enabled from its source: ['module-paths', 'module-team', 'module-team-it']` (exit code 1)
  on the final version: passes
- old tests on the new code: not run, because the task changed no existing test file and added no file that can switch old tests off

Open points:
- none

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
