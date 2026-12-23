# Szybka zmiana: release.py przy pliku zadania i równoległe testy w verify.py

Ścieżka: quick
Status: done
Start: 2026-12-23T06:05:13+00:00

## DoD

release.py startuje z nowym plikiem w docs/ck/zadania, a inne niezacommitowane zmiany dalej odrzuca; verify.py test uruchamia klasy testów równolegle, wykonuje tyle samo testów co discover i zwraca błąd, gdy test padnie albo liczba się nie zgadza
