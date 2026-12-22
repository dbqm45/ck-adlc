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

- **Co jest sprawdzane.** Zmiany w drzewie roboczym i commity spoza bazy. Baza to gałąź śledzona, a bez
  niej gałąź domyślna (`origin/HEAD`, `main`, `master`). Commit na nowej gałęzi bez upstreamu też jest
  sprawdzany. Bez żadnej bazy (np. lokalna `main` bez zdalnego repo) każdy nowy HEAD jest sprawdzany raz.
- **Kiedy i co.** Nowy commit (spoza bazy, jeszcze niesprawdzony) dostaje pełne komendy. Koniec tury bez
  nowego commita zależy od `gates.verify.when`:
  - `turn` (domyślnie): uruchamia komendy z `gates.verify.quick`, a dla rodzaju bez wpisu pełną komendę.
    W `quick` zespół ustawia szybszy wariant na swoje narzędzia, np. testy dotkniętego kodu. Moduł nie
    zgaduje go sam, więc działa tak samo w każdym środowisku.
  - `commit`: nic; weryfikatory działają tylko przy nowym commicie.
  Zmiana samej dokumentacji (`*.md`, `*.txt`, `docs/`, obrazy) nie uruchamia weryfikatorów na koniec tury,
  tylko przy commicie. Stan, który przeszedł pełny zestaw, nie jest sprawdzany drugi raz.
- **Niestabilny test.** Czerwony test uruchamia się drugi raz. Zielony za drugim razem nie blokuje: sprawa
  idzie raz do człowieka, a wpis trafia do `.git/ck-adlc/gates/flaky.jsonl`. Czerwony dwa razy idzie dalej
  jak zwykły czerwony wynik.
- **Czerwony wynik blokuje zakończenie.** Powód zawiera komendę, kod wyjścia, wyciąg wyniku i ścieżkę do
  pełnego wyniku, a do tego drogę wyjścia: napraw; oczekiwania testu dopasuj tylko do zachowania, które zadanie każe zmienić;
  nie usuwaj i nie wyłączaj testów; a gdy błąd nie wynika ze zmiany, zakończ raportem.
  Po `hooks.maxAttempts` blokadach z rzędu (domyślnie 2) `ck hook` każe zakończyć turę raportem dla
  człowieka, a następne zakończenie przechodzi.
- **Wyciąg i pełny wynik.** Model dostaje wyciąg: powtórzone linie (po pominięciu liczb) zwinięte do jednej
  z licznikiem `[×N]`, a z długiego wyniku 10 pierwszych i 40 ostatnich linii. Pełny wynik leży w
  `.git/ck-adlc/gates/runs/` (20 ostatnich, poza drzewem gita); agent może go przeczytać, zamiast uruchamiać
  zestaw jeszcze raz. Sekrety w wyciągu i w pliku są zamaskowane skanerem `ck` (`<ukryty sekret: …>`).
- **Ten sam błąd po poprawce.** Gdy w kolejnej rundzie wynik jest identyczny (po pominięciu czasów, dat,
  adresów i ścieżek), sprawa idzie do człowieka od razu, bez wykorzystywania pozostałych rund: agent ma
  opisać, co próbował i jakie ma hipotezy.
- **Błąd zastany.** Przy czerwonym wyniku ta sama komenda uruchamia się na commicie bazy w tymczasowym
  `git worktree` (dostaje dowiązania do `node_modules`, `.venv` i `venv`). Ten sam wynik na bazie, po
  pominięciu liczb, czasów i ścieżek, to błąd zastany: idzie raz do człowieka i nie blokuje kolejnych tur.
  Inny wynik, np. nowy czerwony test obok starego, albo brak porównania blokuje jak zwykle. Wynik bazy jest
  zapamiętany dla jej commita (`.git/ck-adlc/gates/baseline.json`).
- **Problem środowiska** od razu kieruje sprawę do człowieka, bo kolejne rundy niczego nie zmienią:
  - brak komendy (kod 127 lub 9009, „command not found”, „is not recognized”);
  - brak skryptu (`npm` „Missing script”, brak `package.json`, `make` „No rule to make target”);
  - brak samego narzędzia uruchamiającego (`No module named pytest`, `Cannot find module 'jest'`). Brak
    modułu importowanego przez kod projektu to zwykły czerwony wynik.
  - przekroczony czas.
- **Środowisko narzędzia.** Weryfikatory dostają całe środowisko narzędzia (`permissions.env: ["*"]`), więc
  testy widzą `JAVA_HOME`, `VIRTUAL_ENV` czy `DATABASE_URL` tak jak agent. Audyt przy instalacji pokazuje to
  jako `env-all`.
- **Pamięć.** Zielony wynik i sprawa przekazana człowiekowi są zapamiętane dla stanu repo i listy
  weryfikatorów (`.git/ck-adlc/gates/`), więc zakończenie bez zmian nie uruchamia testów drugi raz. Sprawa
  u człowieka wraca dopiero, gdy zmieni się jej przyczyna.
- Wszystkie weryfikatory i porównanie z bazą mają razem 530 s. Uruchamiają się wszystkie, żeby jedna runda
  pokazała wszystkie błędy.
- Repo bez wykrytych komend nie ma weryfikatorów: bramka przepuszcza, a `ck info` o tym ostrzega.

Audyt przy `ck module add` zgłasza `dynamic-exec` w `hooks/stop.py` (moduł uruchamia komendy projektu w
powłoce) i `env-all`. Oba są zamierzone.

## Konfiguracja weryfikatorów

Agent nie zmienia tego, czym sprawdza się jego pracę. Zmiana w zmianie względem bazy od razu kieruje sprawę
do człowieka (raz dla danego zestawu plików):
- pliki konfiguracji: `pytest.ini`, `tox.ini`, `setup.cfg`, `conftest.py` w korzeniu, `jest.config.*`,
  `vitest.config.*`, `.mocharc*`, `karma.conf.*`, `phpunit.xml`, `.eslintrc*`, `eslint.config.*`,
  `.golangci.yml`, `ruff.toml`, `mypy.ini`, `.flake8`, `pyrightconfig.json`, `biome.json`, `.rubocop.yml`,
  `Makefile`, `justfile`, `Taskfile.yml`;
- `package.json`: tylko `scripts`, `jest`, `eslintConfig`, `mocha` (wersja i zależności nie);
- `pyproject.toml`: tylko sekcje `[tool.pytest]`, `[tool.ruff]`, `[tool.mypy]`, `[tool.pyright]`,
  `[tool.coverage]`, `[tool.flake8]`.

Własne komendy w `gates.verify.commands` leżą w `adlc.config.json`, który guard rdzenia chroni przed agentem.

## Kontrola zakresu

Agent nie rozszerza zakresu zadania sam.

- Przed zapisem (narzędzie zapisu albo przekierowanie, `tee`, `cp`… w powłoce, jak widzi je guard) hook
  `pre-tool` odrzuca plik w `gates.scope.protectedPaths` albo poza `gates.scope.allowedPaths`.
- Przy zakończeniu tury hook `stop` sprawdza całą zmianę: drzewo robocze, pliki nieśledzone i commity spoza
  gałęzi śledzonej. Plik poza zakresem od razu kieruje sprawę do człowieka: agent ma cofnąć zmianę albo
  wyjaśnić w raporcie, dlaczego jest potrzebna.
- Ta sama sprawa nie wraca przy kolejnych turach. Wraca, gdy zmieni się lista plików poza zakresem
  (`.git/ck-adlc/gates/ack.json`).
- **Zależności** (`gates.scope.dependencies: ask`, domyślnie): zmiana lockfile'a albo pliku zależności
  (npm, yarn, pnpm, bun, Poetry, uv, Pipenv, PDM, `requirements*.txt`, Go, Cargo, Bundler, Composer, Maven,
  Gradle, NuGet, SwiftPM, pub, Mix, Conan, vcpkg) oraz sekcji zależności w `package.json` i `pyproject.toml`
  idzie raz do człowieka. Agent nie cofa jej sam, tylko opisuje w raporcie, po co jest. `off` wyłącza
  zgłaszanie; organizacja może wymusić `ask`.
- **CI** (`.github/workflows/`, `.gitlab-ci.yml`, CircleCI, Jenkins, Azure Pipelines, Buildkite, Bitbucket,
  Travis, Drone) liczy się jak konfiguracja weryfikatorów: zmiana idzie raz do człowieka.
- **Sekrety w zmianie.** Przy zakończeniu tury skaner `ck` sprawdza wszystko, co może trafić do commita
  (indeks, zmiany, nowe pliki). Prawdopodobny sekret blokuje: powód podaje plik, linię, rodzaj i odcisk, bez
  samego sekretu. Fałszywe trafienie zgłasza się człowiekowi, który dodaje wyjątek w `safety.secretAllow`.
- Porównanie z planem zadania: `module-paths` (specyfikacja feature, progi szybkiej zmiany).

## SAST w ścieżkach auth, wejścia i logów

Zmiana pliku z `gates.sast.paths` (poza testami: auth, logowanie, sesje, tokeny, API, kontrolery, logi) uruchamia
weryfikator `sast` z `gates.verify.commands`, tak jak testy: przy czerwonym wyniku koniec tury jest blokowany,
błędy zastane na bazie nie blokują. Narzędzie wybiera projekt:

```
ck config set gates.verify.commands '{"sast": "semgrep scan --config auto --error --quiet"}' --project
```

Bez komendy `sast` taka zmiana idzie raz do człowieka (`gates.sast.missing` = `ask`; `off` wyłącza). `sast`
w `gates.verify.kinds` uruchamia analizę przy każdej zmianie. Powód: w badaniu Veracode (2025) kod modeli
zawierał podatność w ok. 45% zadań związanych z bezpieczeństwem.

## Ochrona testów

Działa zawsze, bez ustawienia, które ją wyłącza.

- Przed zapisem: odmowa dopisania znacznika wyłączającego test do istniejącego pliku testów. Znaczniki
  wbudowane to m.in. `@pytest.mark.skip`, `xfail`, `@unittest.skip`, `it.skip`, `xit`, `.only`, `@Disabled`,
  `@Ignore`, `t.Skip`, `#[ignore]`. Nowy plik testów może je mieć.
- Przy zakończeniu tury: mniej definicji testów łącznie we wszystkich plikach zmiany (także usuniętych i
  nowych) albo nowy znacznik w diffie blokuje zakończenie. Przeniesienie testu do innego pliku i usunięcie
  pliku pomocniczego bez testów nie są problemem. Po limicie rund sprawa idzie do człowieka i nie wraca, dopóki zestaw problemów się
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

Krok 4 `/ck:review` zapisuje werdykt recenzenta w lokalnym dzienniku hooków
(`python .ck-adlc/modules/module-gates/hooks/scope.py review --verdict ok|important --important N`);
`ck info --stats` liczy z tego weta recenzenta ([docs/telemetria.md](../../docs/telemetria.md)).

## Merge robi człowiek

Hook `pre-tool` odrzuca polecenia, które zamykają zadanie za człowieka:
- `git push` na gałąź główną (`main`, `master`, gałąź domyślna `origin` i `gates.merge.branches`), także
  `HEAD:main`, `+x:refs/heads/main`, `--all`, `--mirror` i zwykłe `git push` z gałęzi głównej;
- `git merge` na gałęzi głównej;
- `gh pr merge` i `gh api … /merge` z metodą `PUT` albo `POST`.

Wyjątek projektu: `gates.merge.agent = "ff-only"` pozwala agentowi scalić fast-forwardem
(`git merge --ff-only`) i wypchnąć gałąź główną bez wymuszenia. Nadal odrzucane są `gh pr merge`, zwykły
`git merge`, `+refspec`, `--force*`, `--all`, `--mirror` i usuwanie gałęzi. Domyślnie `deny`; organizacja może
wymusić `deny` (`tighten`).

Guard rdzenia pyta o każde `git push`. Moduł blokuje push na gałąź główną także wtedy, gdy guard na push
pozwala albo człowiek zatwierdza odruchowo.

## Ustawienia

| Klucz | Domyślnie | Znaczenie |
| --- | --- | --- |
| `gates.verify.kinds` | `["lint", "typecheck", "test"]` | Które weryfikatory uruchamiać. `build` trzeba dodać. Lista `grow`: wartość z `enforced` organizacji można tylko rozszerzać. |
| `gates.verify.commands` | `{}` | Własne komendy `{rodzaj: komenda}`. Rodzaj bez wpisu bierze komendę z `ck init --facts`. |
| `gates.verify.when` | `turn` | `turn`: weryfikatory na koniec każdej tury ze zmianą; `commit`: tylko przy nowym commicie. `tighten`: organizacja może wymusić `turn`. |
| `gates.verify.quick` | `{}` | Szybsze komendy na koniec tury bez nowego commita `{rodzaj: komenda}`. Pełne komendy działają przy commicie. |
| `gates.scope.protectedPaths` | `[]` | Ścieżki (glob, np. `.github/workflows/**`), których agent nie zmienia. Lista `grow`. |
| `gates.scope.dependencies` | `ask` | `ask`: zmiana zależności idzie raz do człowieka; `off`: bez zgłaszania. `tighten`: organizacja może wymusić `ask`. |
| `gates.scope.allowedPaths` | `["**"]` | Ścieżki, w których agent może zmieniać pliki. Lista `narrow`: można ją tylko zawężać. |
| `gates.sast.paths` | auth, login, session, security, crypto, password, token, api, routes, controllers, handlers, logging, logger | Ścieżki, których zmiana uruchamia SAST. Lista `grow`. |
| `gates.sast.missing` | `ask` | `ask`: zmiana w tych ścieżkach bez komendy `sast` idzie raz do człowieka; `off`: bez zgłaszania. `tighten`. |
| `gates.tests.markers` | `[]` | Dodatkowe znaczniki wyłączenia testu (wyrażenia regularne). Lista `grow`. |
| `gates.merge.agent` | `"deny"` | `ff-only`: agent scala tylko fast-forwardem i wypycha bez wymuszenia; `deny`: wcale. `tighten`. |
| `gates.merge.branches` | `["main", "master"]` | Gałęzie, na które agent nie wypycha i na których nie scala (obok gałęzi domyślnej `origin`). Lista `grow`. |

Żeby projekt nie mógł usunąć modułu ani weryfikatora, organizacja ustawia w `enforced`
`modules.required: ["module-gates"]` i `gates.verify.kinds` (przykład: `docs/examples/adlc.org.json`).
`ck module remove module-gates` kończy się wtedy odmową, a lista weryfikatorów zawiera zawsze wartości z
`enforced`.

## Ograniczenia

- Bez `gates.verify.quick` koniec tury uruchamia pełne komendy projektu. Zestaw dłuższy niż 530 s trafia do
  człowieka; wtedy ustaw szybszą komendę w `gates.verify.quick` albo `gates.verify.when: commit`.
- Czerwony test jest uruchamiany dwa razy, więc runda z prawdziwym błędem trwa dłużej.
- Porównanie z bazą widzi tylko wynik komend. Gdy worktree bazy nie ma czegoś, co jest tylko w drzewie
  roboczym (np. `.env`, wygenerowane pliki), wynik bazy będzie inny, a bramka zablokuje jak przy zwykłym
  czerwonym wyniku.
- Niestabilny test daje różne wyniki, więc nie zostanie uznany za błąd zastany.
- Ochrona testów liczy definicje testów i znaczniki w diffie. Nie wykryje osłabienia asercji wewnątrz
  testu; to zadanie świeżego recenzenta.
