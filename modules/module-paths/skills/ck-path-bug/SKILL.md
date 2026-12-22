---
name: ck-path-bug
description: "Kroki ścieżki bug ck-adlc (Current/Expected/Unchanged, test repro przed poprawką, weryfikacja); czytany przez /ck:bug i /ck:work."
invocation: path
---
# Bug

Najpierw dowód, że błąd istnieje, potem poprawka, potem dowód, że zniknął. Kolejności pilnują hooki: zapis kodu
przed zapisanym repro jest odrzucany, a koniec tury bez weryfikacji blokowany.

1. Ustal i zapisz trzy rzeczy, każdą w jednym albo dwóch zdaniach:
   - **Current**: co się dzieje (wejście, wynik, komunikat);
   - **Expected**: co powinno się dziać;
   - **Unchanged**: czego poprawka nie może zmienić.
2. `python .ck-adlc/modules/module-paths/hooks/paths.py start bug --title "<tytuł>" --current "…" --expected "…" --unchanged "…"`
   (gdy `python` nie istnieje: `python3`).
3. Napisz test repro w testach projektu: wywołuje dokładnie zachowanie z Current i sprawdza Expected. Kodu
   produkcyjnego jeszcze nie zmieniaj.
4. `python .ck-adlc/modules/module-paths/hooks/paths.py repro --cmd "<komenda uruchamiająca tylko ten test>" --expect "<fragment komunikatu, po którym widać właściwy powód>"`.
   Polecenie sprawdza, że kod jest niezmieniony, a test pada z podanego powodu, i zapisuje wynik w pliku zadania.
   Gdy test przechodzi albo pada z innego powodu, popraw test, nie `--expect`.
5. Popraw kod. Najmniejsza zmiana, która spełnia Expected i nie rusza Unchanged.
6. `python .ck-adlc/modules/module-paths/hooks/paths.py verify`: ten sam test musi przejść. Wynik trafia do pliku zadania, status zmienia się na `verified`.
7. Zakończ raportem: przyczyna, poprawka, para uruchomień (przed i po) z pliku zadania i wynik weryfikatorów.
   Commit z poprawką zawiera plik zadania i test repro (hook sprawdza to przy zakończeniu tury).

Jeśli błędu nie da się odtworzyć testem, nie poprawiaj na ślepo: zakończ raportem, co sprawdziłeś, i zaproponuj
plan człowiekowi.
