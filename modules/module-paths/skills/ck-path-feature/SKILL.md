---
name: ck-path-feature
description: "Kroki ścieżki feature ck-adlc (intent, specyfikacja, recenzja, zatwierdzenie przez człowieka, przekazanie, implementacja); czytany przez /ck:feature i /ck:work."
invocation: path
---
# Feature

Specyfikacja przed kodem i jedna bramka, którą zatwierdza człowiek. Kolejności pilnują hooki: zapis poza plikiem
specyfikacji przed zatwierdzeniem jest odrzucany, a `approve` w sesji agenta zablokowany. Skrypt:
`python .ck-adlc/modules/module-paths/hooks/paths.py` (gdy `python` nie istnieje: `python3`), dalej `paths.py`.

Sprawdź fazę: `paths.py status`. Brak zadania albo status spec, reviewed lub conflict: faza 1. Status approved:
faza 2 (w nowej sesji). Status done: tylko recenzja.

## Faza 1: specyfikacja (effort wysoki)

1. Intent w pięciu polach, każde w jednym–trzech zdaniach: Problem, Outcome (co będzie prawdą po zmianie),
   Affected (moduły, pliki, użytkownicy), Constraints, Open questions. Czytaj kod, niczego nie zmieniaj.
2. `paths.py start feature --title "<tytuł>" --problem "…" --outcome "…" --affected "…" --constraints "…" --questions "pytanie 1; pytanie 2"`.
3. Gdy są otwarte pytania: zadaj je człowiekowi (każde z Twoją rekomendacją) i zakończ turę. Odpowiedzi wpisz
   jako `- [x] pytanie: odpowiedź`.
4. Uzupełnij w pliku specyfikacji:
   - **Wymagania**: ponumerowane, każde z kryterium akceptacji, które sprawdzi test;
   - **Unchanged**: zachowania, które zostają, każde z odwołaniem w odwrotnych apostrofach do pliku kodu albo
     dokumentu domeny (`src/ceny.py:40`, `docs/domena.md#rabaty`);
   - **Plan**: kroki z plikami i testami, mała zmiana na krok.
5. `paths.py spec-check`. Popraw, aż przejdzie.
6. Uruchom agenta ck-paths-spec-reviewer ze ścieżką specyfikacji i listą dokumentów domeny. Zapisz jego wynik:
   `paths.py spec-review --verdict ok|conflict --notes "<uwagi recenzenta>"`. Werdykt przepisz bez zmian.
7. Zakończ turę: pokaż człowiekowi specyfikację w skrócie i poproś o zatwierdzenie w jego terminalu
   (`paths.py approve`). Sam nie zatwierdzasz.

## Po zatwierdzeniu

8. `paths.py handoff --note "<co ustalono, na co uważać>"` i zakończ turę. Implementacja w nowej sesji, od pliku
   przekazania (polecenie startu z effortem fazy jest w pliku).

## Faza 2: implementacja (effort średni, nowa sesja)

9. Przeczytaj plik przekazania i specyfikację. Specyfikacji nie zmieniaj: zmiana unieważnia zatwierdzenie.
10. Kroki planu po kolei: test z kryterium akceptacji, potem kod. Po każdym kroku weryfikatory projektu.
11. Gdy plan okaże się błędny: zatrzymaj się i opisz człowiekowi, co trzeba zmienić w specyfikacji.
12. `paths.py finish`, commit ze specyfikacją, potem `/ck:review`.
