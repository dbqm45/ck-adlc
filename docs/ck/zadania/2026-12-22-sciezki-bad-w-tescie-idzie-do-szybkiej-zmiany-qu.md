# Szybka zmiana: ścieżki: błąd w teście idzie do szybkiej zmiany, quick ma finish, clear zapisuje porzucenie

Ścieżka: quick
Status: done
Start: 2026-12-22T20:19:05+00:00

## DoD

route --kind bug z samymi plikami testów daje quick; verify w bug przy zmianie tylko testów podpowiada clear i quick; finish zamyka zadanie quick (status done); clear i start --replace na niezakończonym zadaniu zapisują zdarzenie abandon; testy w test_paths to sprawdzają
