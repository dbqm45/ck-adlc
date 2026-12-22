---
name: ck-path-quick
description: "Kroki ścieżki szybka zmiana ck-adlc (DoD w jednym zdaniu, progi, weryfikatory); czytany przez /ck:quick i /ck:work."
invocation: path
---
# Szybka zmiana

Dla zmian jasnych i małych: bez planu, bez decyzji architektonicznych. Zmiana zależności nigdy tu nie należy.

1. Napisz DoD w jednym zdaniu: co będzie prawdą po zmianie i jak to sprawdzić.
2. `python .ck-adlc/modules/module-paths/hooks/paths.py start quick --title "<krótki tytuł>" --dod "<DoD>"` (gdy `python` nie istnieje: `python3`).
   Polecenie zapisuje plik zadania w `docs/ck/zadania/` i stan zadania.
3. Zrób zmianę. Dopisz albo zaktualizuj test, gdy zmienia się zachowanie.
4. Uruchom weryfikatory projektu. Zakończenie tury i tak je uruchomi (`module-gates`).
5. `python .ck-adlc/modules/module-paths/hooks/paths.py finish`: zadanie zakończone (status `done` w pliku zadania).
6. Zakończ raportem: co zmieniłeś, DoD i wynik weryfikatorów. Plik zadania dołącz do commita, jeśli commitujesz.

Błąd w samym teście (test źle sprawdza, poprawny kod) to szybka zmiana, nie bug: DoD „test przechodzi i nadal
sprawdza to samo”. Zadanie, którego nie kończysz, zamknij `clear` (telemetria liczy je jako porzucone).

Progi (`paths.quick.limits`, domyślnie 100 linii i 5 plików), ścieżki ryzyka i zależności sprawdza hook przy
zakończeniu tury. Po przekroczeniu nie rozwijaj zmiany: raport dla człowieka, że zadanie wymaga planu.
