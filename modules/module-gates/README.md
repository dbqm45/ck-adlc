# module-gates

Wspólny koniec każdego zadania: weryfikatory, kontrola zakresu, ochrona testów, świeży recenzent i merge
przez człowieka ([ADR-0009](../../docs/adr/0009-wspolny-koniec-module-gates.md), plan działania,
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
- Wszystkie weryfikatory mają razem 530 s. Uruchamiają się wszystkie, żeby jedna runda pokazała wszystkie
  błędy.
- Repo bez wykrytych komend nie ma weryfikatorów: bramka przepuszcza.

Audyt przy `ck module add` zgłasza `dynamic-exec` w `hooks/stop.py`. To zamierzone: moduł uruchamia komendy
projektu w powłoce.

## Kontrola zakresu

Agent nie rozszerza zakresu zadania sam.

- Przed zapisem (narzędzie zapisu albo przekierowanie, `tee`, `cp`… w powłoce, jak widzi je guard) hook
  `pre-tool` odrzuca plik w `gates.scope.protectedPaths` albo poza `gates.scope.allowedPaths`.
- Przy zakończeniu tury hook `stop` sprawdza całą zmianę: drzewo robocze, pliki nieśledzone i commity spoza
  gałęzi śledzonej. Plik poza zakresem od razu kieruje sprawę do człowieka: agent ma cofnąć zmianę albo
  wyjaśnić w raporcie, dlaczego jest potrzebna.
- Ta sama sprawa nie wraca przy kolejnych turach. Wraca, gdy zmieni się lista plików poza zakresem
  (`.git/ck-adlc/gates/ack.json`).
- Porównanie z planem zadania dojdzie z `module-paths` (Etap 3).

## Ochrona testów

Działa zawsze, bez ustawienia, które ją wyłącza.

- Przed zapisem: odmowa dopisania znacznika wyłączającego test do istniejącego pliku testów. Znaczniki
  wbudowane to m.in. `@pytest.mark.skip`, `xfail`, `@unittest.skip`, `it.skip`, `xit`, `.only`, `@Disabled`,
  `@Ignore`, `t.Skip`, `#[ignore]`. Nowy plik testów może je mieć.
- Przy zakończeniu tury: usunięty plik testów, mniej definicji testów w pliku albo nowy znacznik w diffie
  blokuje zakończenie. Po limicie rund sprawa idzie do człowieka i nie wraca, dopóki zestaw problemów się
  nie zmieni.
- `gates.tests.markers` dodaje własne wyrażenia regularne (lista `grow`).
- Pliki testów rozpoznaje po ścieżce: `tests/`, `test_*.py`, `*_test.go`, `*.test.ts`, `*.spec.js`,
  `*Test.java`, `*_spec.rb` i podobne.

## Świeży recenzent i REVIEW.md

- Agent `ck-gates-reviewer` działa w nowym kontekście i ma tylko narzędzia do czytania we wszystkich
  narzędziach (Claude: `Read, Grep, Glob`; Codex: `sandbox_mode = "read-only"`; Gemini: narzędzia odczytu;
  Copilot: `read`, `search`). Ocenia poprawność względem DoD lub SPEC.md. Styl to najwyżej 5 drobnych uwag.
- Komenda `/ck:review` zbiera diff względem bazy, uruchamia recenzenta z samym celem zadania, DoD i diffem,
  bez oceny autora, i kończy raportem z werdyktem i wyjściem weryfikatorów.
- Reguły recenzji: `REVIEW.md` w korzeniu repo. Bez niego recenzent czyta szablon modułu
  (`.ck-adlc/modules/module-gates/review/REVIEW.md`): passy, definicja „Important”, najwyżej 5 drobnych uwag,
  „Do not report”, soczewki w trybie shadow. Skopiuj szablon do repo i dopasuj do zespołu.
- Recenzja nie jest jeszcze wymuszana hookiem. Wymusi ją ścieżka zadania (`module-paths`, Etap 3).

## Merge robi człowiek

Hook `pre-tool` odrzuca polecenia, które zamykają zadanie za człowieka:
- `git push` na gałąź główną (`main`, `master`, gałąź domyślna `origin` i `gates.merge.branches`), także
  `HEAD:main`, `+x:refs/heads/main`, `--all`, `--mirror` i zwykłe `git push` z gałęzi głównej;
- `git merge` na gałęzi głównej;
- `gh pr merge` i `gh api … /merge` z metodą `PUT` albo `POST`.

Guard rdzenia pyta o każde `git push`. Moduł blokuje push na gałąź główną także wtedy, gdy guard na push
pozwala albo człowiek zatwierdza odruchowo.

## Ustawienia

| Klucz | Domyślnie | Znaczenie |
| --- | --- | --- |
| `gates.verify.kinds` | `["lint", "typecheck", "test"]` | Które weryfikatory uruchamiać. `build` trzeba dodać. Lista `grow`: wartość z `enforced` organizacji można tylko rozszerzać. |
| `gates.verify.commands` | `{}` | Własne komendy `{rodzaj: komenda}`. Rodzaj bez wpisu bierze komendę z `ck init --facts`. |
| `gates.scope.protectedPaths` | `[]` | Ścieżki (glob, np. `.github/workflows/**`), których agent nie zmienia. Lista `grow`. |
| `gates.scope.allowedPaths` | `["**"]` | Ścieżki, w których agent może zmieniać pliki. Lista `narrow`: można ją tylko zawężać. |
| `gates.tests.markers` | `[]` | Dodatkowe znaczniki wyłączenia testu (wyrażenia regularne). Lista `grow`. |
| `gates.merge.branches` | `["main", "master"]` | Gałęzie, na które agent nie wypycha i na których nie scala (obok gałęzi domyślnej `origin`). Lista `grow`. |

Żeby projekt nie mógł usunąć modułu ani weryfikatora, organizacja ustawia w `enforced`
`modules.required: ["module-gates"]` i `gates.verify.kinds` (przykład: `docs/examples/adlc.org.json`).
`ck module remove module-gates` kończy się wtedy odmową, a lista weryfikatorów zawiera zawsze wartości z
`enforced`.

## Ograniczenia

- Weryfikatory uruchamiają całe komendy projektu, a nie tylko testy dotkniętego modułu.
- Agent, który zmieni definicję komendy (np. skrypt `test` w `package.json`), zmienia też weryfikator.
  Pliki z definicjami można dodać do `gates.scope.protectedPaths`.
- Ochrona testów liczy definicje testów i znaczniki w diffie. Nie wykryje osłabienia asercji wewnątrz
  testu; to zadanie świeżego recenzenta (2.5).
