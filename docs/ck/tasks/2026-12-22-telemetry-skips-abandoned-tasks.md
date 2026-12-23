# Quick change: telemetry skips abandoned tasks in the main pair

Path: quick
Status: done
Start: 2026-12-22T20:25:47+00:00

## DoD

ck info --stats counts abandoned tasks (abandon event) separately and does not include them in the main pair; a test in test_stats checks this
