# Szybka zmiana: test_stats dekoduje wyjście ck jako UTF-8

Ścieżka: quick
Status: open
Start: 2026-12-22T20:12:28+00:00

## DoD

test_stats.StatsTest.test_cli_empty_and_json przechodzi przy kodowaniu systemu innym niż UTF-8 (LC_ALL=C bez koercji, jak cp1252 na Windows)
