# ADR-0014: Zestaw potwierdzający z zadań powstałych po zamrożeniu

Stan: przyjęte, 20 gru 2026. Podstawa: [plan-dzialania.md](../plan-dzialania.md) (D6), raport (R7), [pomiary-plan.md](../pomiary-plan.md).

## Kontekst

tf stroił harness na tych samych zgłoszeniach, na których mierzył wynik, a holdout był oglądany. Projekt ścieżek
będzie robiony bez drugiego człowieka, więc reguła „autor nie czyta” nie wystarczy: autor zobaczy każdy plik
w repo.

## Decyzja

1. Zestaw potwierdzający to **10 zadań, które jeszcze nie istnieją**: issues i PR-y w repo pilota
   (`scripts/pilot.py`), utworzone **po 20 gru 2026**. Nie da się do nich dopasować ścieżek, bo w chwili
   projektowania ich nie ma.
2. Regułę doboru zapisuje się teraz, a zadania wybiera dopiero w Etapie 5.4, po zamrożeniu ścieżek:
   - po 2 zadania z 5 ekosystemów (Node, Python, Go, Rust, Java);
   - najstarsze zamknięte issue typu bug albo feature z PR-em scalonym przez opiekunów;
   - diff od 5 do 300 linii;
   - zadanie ma test, który pada przed zmianą i przechodzi po niej.
3. Wynik zestawu idzie do raportu wydania obok wyników zestawu roboczego. Rozjazd większy od pasma szumu (k≥3)
   oznacza dopasowanie do zestawu roboczego.
4. Zestaw roboczy (benchmarki tf i obecne zadania pilota) wolno oglądać i stroić na nim.

## Konsekwencje

- Pierwszy wynik potwierdzający będzie możliwy najwcześniej po kilku tygodniach (muszą powstać nowe zadania).
- Reguła jest jawna i powtarzalna, więc wybór zadań może sprawdzić ktoś inny.
