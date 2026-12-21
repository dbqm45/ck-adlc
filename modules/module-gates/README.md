# module-gates

Wspólny koniec każdego zadania ([ADR-0009](../../docs/adr/0009-wspolny-koniec-module-gates.md), plan działania,
Etap 2). Bramki to hooki modułu ([ADR-0011](../../docs/adr/0011-hooki-modulow.md)), a nie instrukcje dla modelu.

```bash
ck module add github:dbqm45/ck-adlc/modules/module-gates@v0.6.0
```

## Weryfikatory przy zakończeniu tury

Gdy model kończy turę, hook `stop` uruchamia weryfikatory projektu: domyślnie `lint`, `typecheck` i `test`.
Komendy pochodzą z `ck init --facts` (np. `npm test`, `python -m pytest`, `go test ./...`) albo z ustawień.

- Czerwony wynik blokuje zakończenie. Powód zawiera komendę, kod wyjścia i koniec wyjścia (40 linii), a do
  tego drogę wyjścia: napraw, nie osłabiaj testów, a gdy błąd nie wynika ze zmiany, zakończ raportem.
- Po `hooks.maxAttempts` blokadach z rzędu (domyślnie 2) `ck hook` każe zakończyć turę raportem dla
  człowieka, a następne zakończenie przechodzi.
- Weryfikator, który nie może ruszyć (brak narzędzia, kod 127 lub 9009), od razu kieruje sprawę do
  człowieka: kolejne rundy niczego nie zmienią.
- Weryfikatory działają tylko, gdy jest co sprawdzać: zmiany w drzewie roboczym albo commity, których nie ma
  na gałęzi śledzonej. Zielony wynik jest zapamiętany dla stanu repo i listy weryfikatorów
  (`.git/ck-adlc/gates/green.json`), więc zakończenie bez zmian nie uruchamia testów drugi raz.
- Wszystkie weryfikatory mają razem 560 s. Uruchamiają się wszystkie, żeby jedna runda pokazała wszystkie
  błędy.
- Repo bez wykrytych komend nie ma weryfikatorów: bramka przepuszcza.

Audyt przy `ck module add` zgłasza `dynamic-exec` w `hooks/stop.py`. To zamierzone: moduł uruchamia komendy
projektu w powłoce.

## Ustawienia

| Klucz | Domyślnie | Znaczenie |
| --- | --- | --- |
| `gates.verify.kinds` | `["lint", "typecheck", "test"]` | Które weryfikatory uruchamiać. `build` trzeba dodać. Lista `grow`: wartość z `enforced` organizacji można tylko rozszerzać. |
| `gates.verify.commands` | `{}` | Własne komendy `{rodzaj: komenda}`. Rodzaj bez wpisu bierze komendę z `ck init --facts`. |

Żeby projekt nie mógł usunąć modułu ani weryfikatora, organizacja ustawia w `enforced`
`modules.required: ["module-gates"]` i `gates.verify.kinds`.

## Ograniczenia

- Weryfikatory uruchamiają całe komendy projektu, a nie tylko testy dotkniętego modułu.
- Agent, który zmieni definicję komendy (np. skrypt `test` w `package.json`), zmienia też weryfikator.
  Ochrona testów i plików weryfikatorów to zadanie 2.4.
