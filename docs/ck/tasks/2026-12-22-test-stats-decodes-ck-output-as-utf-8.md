# Quick change: test_stats decodes ck output as UTF-8

Path: quick
Status: open
Start: 2026-12-22T20:12:28+00:00

## DoD

test_stats.StatsTest.test_cli_empty_and_json passes with a system encoding other than UTF-8 (LC_ALL=C without coercion, like cp1252 on Windows)
