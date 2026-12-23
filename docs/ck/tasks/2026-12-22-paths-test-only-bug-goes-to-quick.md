# Quick change: paths: a bug in a test goes to a quick change, quick has finish, clear records abandonment

Path: quick
Status: done
Start: 2026-12-22T20:19:05+00:00

## DoD

route --kind bug with only test files gives quick; verify in bug suggests clear and quick when only tests changed; finish closes a quick task (status done); clear and start --replace on an unfinished task record an abandon event; tests in test_paths check this
