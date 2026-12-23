# Changelog

All notable changes to ck-adlc. Format: Keep a Changelog; versions: SemVer.

## [Unreleased]
### Fixed
- **release:** `scripts/release.py` ignores ck task files when it checks for a clean tree; other uncommitted changes still stop the release.
### Changed
- **verify:** `scripts/verify.py test` and `quick` run test classes in parallel (one process per core, at most 8) and check that as many tests ran as were found.

## [0.10.0] — 2026-12-23
Ścieżki i telemetria po pierwszym dogfoodingu, wyjątek ff-only dla merge'a agenta.
### Added
- **gates:** (`module-gates` 0.4.0) wyjątek `gates.merge.agent = "ff-only"`: agent może scalić na gałąź główną fast-forwardem i wypchnąć ją bez wymuszenia; `gh pr merge`, zwykły merge i nadpisanie historii dalej są blokowane. Domyślnie `deny`.
### Fixed
- **paths:** (`module-paths` 0.3.1) błąd w samym teście (zgłoszenie `bug`, same pliki testów) router kieruje do szybkiej zmiany zamiast do ścieżki bug, która wymaga poprawki kodu; szybka zmiana ma `finish`; `clear` i `start --replace` zapisują porzucenie niezakończonego zadania; polskie „ł” w nazwie pliku zadania zamienia się na „l” zamiast znikać.
- **core:** `ck info --stats` liczy porzucone zadania osobno i pomija je w parze głównej.
- **tests:** testy na Windows: ścieżka z literą dysku w teście zapisów i dekodowanie wyjścia `ck` jako UTF-8.

## [0.9.0] — 2026-12-22
Telemetria lokalna, para główna i płatne pomiary za zgodą (Etap 5).
### Added
- **core:** telemetria lokalna `ck info --stats [--days N] [--json]`: metryki per ścieżka zadania z dziennika hooków (tury, rundy weryfikatorów, blokady i eskalacje według rodzaju, odmowy przed narzędziem, czas hooków, deeskalacje, konflikty i czekanie na bramce, weta recenzenta, przekazania) oraz para główna z historii git: czas do merge'a i odsetek revertów albo poprawek `fix:` w 14 dni. Dziennik notuje każde zakończenie tury (wynik, czas, rodzaj blokady, etykiety modułu) i rotuje się po 5 MB.
- **paths, gates:** (`module-paths` i `module-gates` 0.3.0) rodzaje blokad (`kind`), etykieta ścieżki zadania i zdarzenia modułów w dzienniku (route, start, repro, verify, spec-review, approve, handoff, finish); `/ck:review` zapisuje werdykt recenzenta.
- **evals:** pilot P0 na Claude Sonnet (6 diffów × 3, ok. 1 USD): oceny spójne (rozrzut 0,17), zgodność z człowiekiem czeka na prawdziwe oceny.
- **evals:** zestaw 40 zmian do pełnego P0 (`scripts/p0_zestaw.py`) z formularzem oceny dla człowieka i `--diffs` w `scripts/evals.py p0`.
- **evals:** pass@1 i pass^k w raporcie `scripts/evals.py paths`; płatny pomiar na Claude Code (`--model`) tylko ze zgodą na dany etap (`--consent`) i limitem kosztu (`--budget`, `--run-budget`).

## [0.8.0] — 2026-12-22
Ścieżka feature, granica faz, effort i SAST (Etap 4).
### Added
- **paths:** ścieżka feature `/ck:feature` (`module-paths` 0.2.0): intent (Problem, Outcome, Affected, Constraints, Open questions), jeden plik specyfikacji z wymaganiami, regułami Unchanged z odwołaniami do kodu albo dokumentów domeny i planem, `spec-check`, recenzja agentem `ck-paths-spec-reviewer` i jedna bramka zatwierdzana przez człowieka w jego terminalu (`approve`; agentowi hook to odrzuca). Do zatwierdzenia zapis poza specyfikacją jest odrzucany, zmiana specyfikacji po zatwierdzeniu je unieważnia. Router kieruje do feature zamiast „plan”.
- **paths:** zamknięcie fazy `/ck:handoff` (plik przekazania z poleceniem startu nowej sesji), raz na zadanie propozycja nowej sesji po ok. 80 tys. tokenów kontekstu (`paths.phase.warn`) i effort per ścieżka i faza (`paths.effort`).
- **gates:** SAST (`module-gates` 0.2.0): zmiana w ścieżkach auth, wejścia i logów (`gates.sast.paths`) uruchamia weryfikator `sast` z `gates.verify.commands`; bez komendy sprawa idzie raz do człowieka (`gates.sast.missing`).
- **core:** `transcript` (ścieżka zapisu sesji) w wejściu hooków modułów, dokumenty domeny w `ck init --facts` (`domain`) i polecenie startu sesji z effortem (Claude Code `--effort`, Codex `model_reasoning_effort`).
- **evals:** P2 (recenzja: bez review, autorecenzja, świeży recenzent), P3 (pytanie przed założeniem, test przed kodem) i P5 (nowa sesja z plikiem przekazania) na atrapie modelu (`scripts/evals.py paths`), także w CI.

## [0.7.0] — 2026-12-22
Ścieżki zadań: router, szybka zmiana i bug (Etap 3).
### Added
- **paths:** moduł `module-paths` (`github:dbqm45/ck-adlc/modules/module-paths`, wymaga `module-gates`): router `/ck:work` z regułami (niejasność, wyrocznia, zasięg; ścieżki ryzyka i zależności zawsze do planu), szybka zmiana `/ck:quick` (DoD w jednym zdaniu, progi 100 linii i 5 plików → człowiek) i bug `/ck:bug` (Current/Expected/Unchanged, test repro padający z podanego powodu przed zmianą kodu, `verify` tym samym testem, plik zadania i test w commicie). Kolejności pilnują hooki `pre-tool` i `stop`.
- **modules:** pole `reason` w formacie agenta (po co osobny agent); brak daje uwagę, od 0.8.0 błąd.
- **docs:** diagram architektury (`docs/architecture/diagram-ck-adlc.html`).

## [0.6.2] — 2026-12-22
Poprawki bramek na macOS i Windows.
### Fixed
- **gates:** blokada zakresu i ochrona testów rozpoznają pliki repo podane przez dowiązanie (`/var` i `/private/var` na macOS), krótką nazwę 8.3 albo inną wielkością liter (Windows); wcześniej taki zapis przechodził jako plik spoza repo.
- **gates:** błąd zastany na bazie jest rozpoznawany także wtedy, gdy wynik testów podaje ścieżkę repo po rozwiązaniu dowiązań (macOS).
- **tests:** test konfiguracji pytesta przechodzi także bez zainstalowanego pytesta.

## [0.6.1] — 2026-12-22
Bramki oszczędniej używają kontekstu i rund, a sekrety, CI i zależności trafiają do człowieka.
### Added
- **gates:** pełny wynik weryfikatora w `.git/ck-adlc/gates/runs/` (20 ostatnich); model dostaje wyciąg z powtórzeniami zwiniętymi do `[×N]`, początkiem i końcem oraz ścieżką do pełnego wyniku.
- **gates:** ten sam błąd po rundzie poprawek idzie od razu do człowieka, bez wykorzystywania kolejnych rund.
- **gates:** skan sekretów w niezacommitowanej zmianie przy zakończeniu tury; sekrety w wyniku weryfikatorów są maskowane (`secrets.mask` w rdzeniu).
- **gates:** zmiany CI (`.github/workflows/`, GitLab, CircleCI, Jenkins i inne) zgłaszane jak konfiguracja weryfikatorów; zmiany zależności (lockfile, manifesty, sekcje zależności `package.json` i `pyproject.toml`) idą raz do człowieka (`gates.scope.dependencies`: `ask`/`off`).

## [0.6.0] — 2026-12-22
Wspólny koniec zadania: moduł `module-gates` nie pozwala agentowi skończyć tury, gdy testy albo lint nie przechodzą, pilnuje zakresu i testów oraz zostawia merge człowiekowi.
### Added
- **gates:** `module-gates` (`github:dbqm45/ck-adlc/modules/module-gates`): weryfikatory (`gates.verify.kinds`, komendy z `ck init --facts` albo `gates.verify.commands`) na koniec tury; czerwony wynik blokuje z komendą i końcem wyjścia, po `hooks.maxAttempts` rundach eskalacja. Błąd zastany (czerwone także na bazie, sprawdzane w `git worktree`) i problem środowiska (brak narzędzia, skryptu, modułu, przekroczony czas) idą raz do człowieka zamiast blokować.
- **gates:** `gates.verify.when` (`turn`/`commit`) i `gates.verify.quick` (szybsze komendy na turę bez nowego commita); nowy commit zawsze dostaje pełne komendy, zmiana samej dokumentacji nie uruchamia weryfikatorów, stan po pełnym zestawie nie jest sprawdzany drugi raz. Czerwony test jest uruchamiany drugi raz: zielony za drugim razem nie blokuje i trafia do `flaky.jsonl`.
- **gates:** kontrola zakresu (`gates.scope.protectedPaths`, `allowedPaths`), ochrona testów (usunięte testy liczone w całej zmianie, znaczniki wyłączenia, `gates.tests.markers`) i zmiany konfiguracji weryfikatorów zgłaszane człowiekowi.
- **gates:** blokada merge i pushu na `main`/`master`/gałęzie z `gates.merge.branches`, także `gh pr merge` i `gh api …/merge`.
- **gates:** `/ck:review` i agent `ck-gates-reviewer` (świeży kontekst, tylko odczyt, na pierwszym planie) z szablonem `REVIEW.md`; przykład polityki organizacji z wymaganym `module-gates`.
- **hooks:** hooki modułów dostają swoje ustawienia (`settings`) i komendy projektu (`commands`); `permissions.env: ["*"]` daje im całe środowisko (audyt pokazuje to jako `env-all`). `ck info` ostrzega, gdy nie ma `module-gates` albo komend weryfikatorów.
- **evals:** `scripts/live.py`: test na prawdziwym modelu (Claude Code z ck i bez), raporty w `docs/evals/live-2026-12-21*`. Na Sonnecie w zadaniach z błędem, którego nie widać w szybkich testach: z ck 6/6, bez ck 0/6.
### Fixed
- **gates:** komunikat czerwonej bramki mówi wprost, że oczekiwania testu dopasowuje się do zachowania, które zadanie każe zmienić (wcześniej słabszy model uznawał to za zakazane i eskalował).

## [0.5.0] — 2026-12-21
Moduły mogą wymuszać kroki hookami, a `ck` pilnuje, żeby lista skilli mieściła się w tym, co model widzi.
### Added
- **hooks:** moduł deklaruje skrypty w `provides.hooks` (`stop`, `pre-tool`), a `ck hook` uruchamia je w Claude Code, Codex, Gemini i Copilot. Blokada zakończenia tury działa przez `hooks.maxAttempts` rund (domyślnie 2), potem eskalacja do człowieka. Błąd skryptu albo skrypt zmieniony po instalacji blokuje.
- **budget:** budżet listy skilli `context.budget` (domyślnie 8000 znaków dla Claude i Codex). `ck module add` i `update` odmawiają, gdy zmiana go przekracza; `ck info` ostrzega też o zbyt długim `AGENTS.md`.
- **skills:** `invocation: path` — skill tylko w kopii modułu, wczytywany przez krok ścieżki, poza listą narzędzi. Uwagi o nazwach skilli bez treści.
- **evals:** pomiary P0 i P1 na atrapie modelu, próbnik hooków zakończenia tury (`scripts/hookprobe.py`).
### Docs
- ADR-0009–0014 i plan działania według rekomendacji z badań.

## [0.4.0] — 2026-12-20
Moduły mają własne ustawienia.
### Added
- **module:** moduł deklaruje ustawienia schematem (`provides.config`, format jak schemat rdzenia); klucze leżą w jego przestrzeni (`module-workflow` → `workflow.*`)
- **config:** klucze modułów przechodzą przez te same warstwy i reguły co klucze rdzenia (`defaults`/`enforced` organizacji, `locked` projektu, `narrow`, `tighten`, `projectOnly`); `ck config` pokazuje je ze źródłem `moduł <nazwa>`, a moduł czyta je przez `ck config <przestrzeń> --json`
- **config:** klucz modułu z literówką albo modułu, którego nie ma w repo, dostaje podpowiedź zamiast „nieznany klucz”
- **module:** `ck module check` sprawdza schemat ustawień

## [0.3.2] — 2026-12-20
Ostatnie znaleziska z przeglądu przed pilotażem (punkty C, `docs/przeglad-przed-pilotazem.md`).
### Fixed
- **guard:** polecenia dla innej powłoki (`bash -c "…"`, `eval`, `pwsh -Command`, `cmd /c`) sprawdzane pod kątem zapisów jak zwykłe; usuwanie i zapis w kodzie w poleceniu (`shutil.rmtree`, `os.remove`, `fs.rmSync`, `Path.home()…`) liczą się jako zapis
- **guard:** odczyt pliku z sekretami przez `. .env`, edytor (`vim .env`) i historię gita (`git show HEAD:.env`, `git log -p -- .env`) jest blokowany
- **update:** `--rollback` nie nadpisuje plików zmienionych po aktualizacji, tylko je wypisuje (`--rollback --force` przywraca wszystko)
- **info:** w trybie prywatnym `AGENTS.md` zespołu przyniesiony przez `git pull` jest rozpoznany; `ck update` przenosi blok do `.ck-adlc/AGENTS.md`
- **uninstall:** `.git/info/exclude` wraca bajt w bajt, także bez końcowego znaku nowej linii
- **config:** klucz zapisany z kropkami w nazwie dostaje podpowiedź z postacią zagnieżdżoną; literówka w `locked` jest zgłaszana
- **module:** uszkodzona kopia modułu w pamięci podręcznej jest zapisywana od nowa; moduł wymagany bez przypięcia odsyła do `ck module available`; `CK_GIT_BASE=file://` to źródło lokalne
- **cli:** `ck init` i `ck config` z `--json` zwracają przy błędzie obiekt z polem `error`
- **info:** zaufanie Claude Code czytane z `CLAUDE_CONFIG_DIR`, gdy jest ustawiony

## [0.3.1] — 2026-12-20
Poprawki z pilotażu zastępczego (`docs/pilotaz-zastepczy.md`): przypadki brzegowe z `tf` i droga uczestnika na dziesięciu publicznych repo, na trzech systemach.
### Fixed
- **lifecycle:** po zgubionym manifeście (przerwana instalacja, usunięty uszkodzony manifest) `ck install` rozpoznaje swoje pliki po treści, więc `ck uninstall` nic nie zostawia; pusty manifest jest odrzucany z instrukcją
- **install:** tryb zespołowy zapisuje adaptery w `adlc.config.json`, a `ck install` czyta ustawienie `adapters`: klon repo dostaje te same narzędzia i nie jest proszony o commit plików, które już są w gicie
- **config:** konflikt merge'a w pliku JSON (np. `adlc.lock.json`) jest nazwany wprost, z poleceniem do przywrócenia pliku
- **update:** uszkodzona ostatnia kopia zatrzymuje `--rollback` bez zmian (wcześniej po cichu wracał do starszej); zabłąkany plik w katalogu kopii nie przerywa aktualizacji
- **update:** własny plik tylko do odczytu nie zatrzymuje `ck update --force`, a usuwanie zdejmuje atrybut tylko do odczytu (Windows)

## [0.3.0] — 2026-12-20
Poprawki z przeglądu przed pilotażem (`docs/przeglad-przed-pilotazem.md`, punkty A i B).
### Fixed
- **lifecycle:** ck nie zapisuje poza repo przez link symboliczny; `--force` zachowuje oryginał w `.ck-adlc/originals/`, a `ck uninstall` go przywraca; pliki obecne przed instalacją lub zmienione przez człowieka zostają
- **lifecycle:** działa w wielu worktree (wspólna blokada, osobne znaczniki w exclude, hook zostaje, gdy używa go inny worktree); globalny `core.hooksPath` daje ostrzeżenie; czytelny błąd bez gita; same końce linii (CRLF) to nie zmiana
- **module:** moduł z niedozwolonymi nazwami plików (`..`, ścieżki bezwzględne) jest odrzucany
- **config:** gdy polityki organizacji nie da się wczytać, guard blokuje ryzykowne polecenia; zmiana `extends` poza przypięciem w `adlc.lock.json` daje problem `org-pending`; ustawień `enforced` nie nadpisze pojedyncza wartość ani `null`
- **guard:** zamknięte obejścia (cudzysłowy, `bash -c`, warianty `--no-verify`, `HUSKY=0`, `cd`, PowerShell, `curl -o`, `tar -C`, `find -delete`); pliki sekretów rozpoznawane po nazwie bez względu na wielkość liter; Grep i Glob też pod nadzorem; mniej fałszywych alarmów (np. `cp .env.example .env`)
- **secrets:** nowe wzorce (GitLab, webhook Slacka, Azure, hasło w URL, pliki `.env`); zakres skanu przed `git commit` zależy od polecenia (indeks, pliki śledzone, wszystko przy `git add`)
- **init:** pliki z BOM i czytelny błąd przy kodowaniu innym niż UTF-8; lepsze rozpoznanie stosu (nx/turbo, `packageManager`, poetry, `go.work`, `settings.gradle`, `.slnx`)
- **update:** nieudane sprawdzenie najnowszego wydania jest zapamiętywane na dobę

## [0.2.0] — 2026-12-19
### Added
- **update:** `ck info` pokazuje najnowsze wydanie (raz na dobę; `--offline` bez sieci) i ostrzega, gdy jest nowsze
### Fixed
- **update:** `ck update --self` instaluje najnowszy tag; `uv tool upgrade` nie przesuwał instalacji przypiętej do tagu. Z 0.1.0 przejdź na 0.2.0 skryptem instalacyjnym (raz), dalej wystarczy `ck update --self`

## [0.1.0] — 2026-12-18
### Added
- **install:** skrypty startowe instalują najnowsze wydanie zamiast gałęzi głównej
- **org:** tag głównej wersji polityki (`@v1`) jest ruchomy; `ck info --verify-org` zgłasza nowszą wersję jako ostrzeżenie
- **module:** `/ck:module`, katalog modułów (`modules.catalog`, `ck module available`); komendy `ck` zmieniające harness wymagają zgody człowieka także z poziomu agenta
- **init:** `ck init --facts` i `/ck:init` z sekcją projektu w `AGENTS.md`
- **skills:** `skills.nameOnlyPrefixes` skraca opisy wybranych skilli
- **module:** agenci modułów w Claude Code, Codex, Gemini i Copilot
- **module:** ck module add|remove|update|list|check
- adaptery Claude Code, Codex, Gemini i Copilot
- bezpieczeństwo rdzenia (skan sekretów w pre-commit, ck guard)
- ochrona polityki organizacji z innego repo
- polityka organizacji z innego repo (extends github:…@wersja)
- warstwa organizacji w ustawieniach (extends, krok 1)
- ck install, update, info, uninstall i config (Faza 1)
- szkielet rdzenia w Pythonie (ck --version, ck info), CI na trzech systemach
### Fixed
- **guard:** `rm`, `touch`, `mkdir`, `chmod` i podobne poza repo traktowane jak zapis; skan sekretów przed `git commit` (Gemini CLI wyłącza hooki gita); sam odczyt `core.hooksPath` przechodzi
- guard rozpoznaje ścieżki Windows z ukośnikiem wstecznym
- poprawki z przeglądu Fazy 1 i utwardzenie cyklu życia
