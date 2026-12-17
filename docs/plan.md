# ck-adlc: plan harnessu (rdzeń, moduły, warstwy ustawień, niezależność od modelu)

Stan: szkic do decyzji, wersja 3, 17 gru 2026.
Wejście: archiwum `ck-adlc` (kit `tools/ck-adlc`, skille `adlc-*`, notatki `TODO.md`) i fabryka `tf` w wersji 25.48.0.
Diagramy C4: [`architecture/`](architecture/README.md) (Structurizr DSL i obrazy).

Zmiana względem wersji 1: sposób pracy (workflow) nie jest częścią rdzenia. Dzisiejsza pętla ADLC (intake, spec, plan, tdd, verify, review, pr-body) staje się modułem `workflow-sdd`. Rdzeń dostarcza harness i prymitywy, z których każdy workflow jest zbudowany, oraz minimum bramek, którego żaden workflow nie obejdzie.

Zmiana w wersji 3: rdzeń zawężony do prymitywów, na których opiera się minimum organizacji. Kotwice i review przeszły do modułów bibliotecznych `lib-anchors` i `lib-review` (`kind: lib`), od których workflow zależą.

## 1. Cel i zasady

Harness to jeden rdzeń, który każdy w organizacji instaluje jedną komendą. Wszystko inne to moduły, które zespół lub osoba dokłada według swojego stylu pracy, łącznie z samym sposobem pracy. Ustawienia działają warstwami: rdzeń, organizacja, projekt, osoba. Harness działa z modelami Anthropic, Google, OpenAI i bez modelu.

1. **Silnik bez modelu.** Logika (stan zadania, bramki, dowody) to skrypt bez sieci i bez modelu. Model wykonuje kroki oznaczone `agent`, a skrypt je sprawdza.
2. **Neutralne formaty, cienkie adaptery.** Skille w `.agents/skills/<nazwa>/SKILL.md` bez nazw narzędzi w krokach (szczegóły w sekcji "Tool notes"), instrukcje w `AGENTS.md`, konfiguracja w JSON. Adapter dostawcy tylko tłumaczy je na jedno narzędzie.
3. **Rdzeń to harness, nie metodyka.** W rdzeniu jest to, czego potrzebuje każdy, niezależnie od sposobu pracy. Test: "czy ktoś w organizacji mógłby tego nie potrzebować?". Jeśli tak, to moduł. Rdzeń nie odwołuje się do żadnego modułu (reguła z `tf`, `tools/workspace.py refs`).
4. **Każdy punkt wpięcia ma wersję domyślną w rdzeniu.** Sam rdzeń działa bez żadnego modułu: bez workflow (praca swobodna z guardami), z zadaniem z pliku `.md`, z testami przez komendę i kod wyjścia, z całym repo jako jednym obszarem, z `AGENTS.md`.
5. **Minimum jest w rdzeniu, i tylko ono.** Wspólne gwarancje (zgoda człowieka przy wysokim ryzyku, dowody przed oddaniem pracy, guardy) egzekwuje rdzeń w punktach kontrolnych, więc obowiązują w każdym workflow. Prymityw trafia do rdzenia tylko wtedy, gdy minimum organizacji albo moduł przekrojowy musi na nim polegać niezależnie od workflow. Resztę wspólnej logiki workflow biorą z modułów `kind: lib`.
6. **Kontrolowany transfer z `tf`.** Każdy element ma decyzję w rejestrze transferu, przechodzi osobną zmianą z testami i zapisem pochodzenia.
7. **Człowiek decyduje w bramkach.** Harness nie commituje, nie pushuje i nie otwiera PR bez polecenia.
8. **Bez AI w CI.** W pipeline'ach działają tylko deterministyczne komendy harnessu.

## 2. Architektura

```
┌─────────────────────────────────────────────────────────────────────┐
│ MODUŁY (dokłada organizacja, projekt albo osoba)                    │
│ workflow: sdd · lite · bugfix · anchored-spec (kandydat)            │
│ biblioteki workflow: lib-anchors · lib-review                       │
│ integracje: tracker-jira · tracker-github · design-figma            │
│ stos: runner-jest · runner-vitest · runner-maven · layout-nx-domains│
│ sprawdzenia: check-api-contract · check-domain-doctor · check-flags │
│ adaptery: adapter-claude · adapter-codex · adapter-gemini           │
│ tryby i wiedza: mode-auto · mode-personas · guards-extra ·          │
│                 practices-base · skills-*                           │
│ organizacja: org-<nazwa> (warstwy 2 i 3)                            │
├───────────────── kontrakty i punkty hakowe ─────────────────────────┤
│ RDZEŃ (instaluje każdy)                                             │
│ platforma: instalator · warstwy ustawień · loader modułów · haki ·  │
│            audyt skilli · guardy bazowe · init (fakty o repo)       │
│ prymitywy: zadania · silnik etapów (next) · punkty kontrolne i      │
│            minimum org · zgody i stop · dowody · ryzyko i waga      │
│ kontrakty: workflow · tracker · runner · layout · adapter           │
│ skille: ck-adlc (driver) · ck-adlc-init · ck-adlc-modules ·         │
│         adlc-stop                                                   │
└─────────────────────────────────────────────────────────────────────┘
```

Widoki: [rdzeń i moduły](architecture/img/2-Rdzen-i-moduly.png), [wnętrze rdzenia](architecture/img/3-Wnetrze-rdzenia.png), [workflow-sdd](architecture/img/4-Workflow-SDD.png).

### 2.1 Rdzeń: platforma

| Komponent | Co robi | Źródło |
| --- | --- | --- |
| Instalator | `install`, `update`, `check`, `uninstall`, `rollback`; manifest z sumami, kopia zapasowa, `.git/info/exclude`, tryb prywatny i zespołowy | kit `src/kit/*` + `tf` `update.py`, `install.py` |
| Warstwy ustawień | 6 warstw, klasy kluczy, `config show` ze źródłem (sekcja 3) | `tf` `packs.py` |
| Loader modułów | manifest `ck-module.json`, zależności, zgodność wersji, sumy, dozwolone źródła | nowe, wzór `pack.yaml` z `tf` |
| Punkty hakowe | zdarzenia etapów i punktów kontrolnych, czyste środowisko, limit czasu, format ustaleń | pomysł wtyczek z `TODO.md` |
| Audyt skilli | skille rdzenia i modułów przed włączeniem i aktualizacją | `tf` `skill_audit.py` |
| Guardy bazowe | `guard bash`, `guard paths`, `guard secrets` z neutralnym JSON na wejściu; hook podpina adapter | `tf` `guard_bash.py`, `guard_paths.py`, `scan_secrets.py` |
| Init | fakty o repo bez modelu, rejestr detektorów stosu, propozycja ustawień projektu | kit `profile.ts` + `tf` `stack.yaml` |

### 2.2 Rdzeń: prymitywy harnessu

To elementy, na których opiera się minimum organizacji. Gdyby były modułem, workflow mógłby przynieść własną wersję (zgodę zawsze udzieloną, wagę zawsze `light`, dowody bez sprawdzania świeżości) i obejść minimum. Dlatego rdzeń jest właścicielem ich formatu i sprawdzenia.

Test dla każdego kandydata na prymityw: **czy minimum organizacji albo moduł przekrojowy (`mode-auto`, `check-*`, CI) musi na tym polegać, niezależnie od workflow?** Jeśli nie, to moduł `kind: lib`.

| Prymityw | Co robi | Źródło w kicie |
| --- | --- | --- |
| Zadania | `task start [--workflow <id>]`, `task list`, `task status`. Zadanie z workflow albo bez. Stan w `.ck-adlc-docs/tasks/<id>/` | nowe (dziś zadanie = klucz Jiry) |
| Silnik etapów | `next <task>`: wykonuje definicję workflow (etap, aktor `script`/`agent`/`human`, komenda, skill, bramka). Stan tylko z plików. Nie zna faz żadnego workflow | ogólna część `next.ts` |
| Punkty kontrolne i minimum org | standardowe punkty `start`, `before-code`, `before-done`; workflow mapuje na nie swoje etapy, rdzeń dokłada bramki wymagane przez `policy` | nowe |
| Zgody i stop | `approve --by=human:<id>`, `stop` w stałym kształcie (powód z zamkniętego zbioru, pytanie, 2 do 3 opcji, rekomendacja) | `stop.ts`, `weight --approve` |
| Dowody | rekord przebiegów testów z odciskiem plików, `no-run`, `stale-green`, `stale-red`, podsumowanie dowodów | `runs.ts`, część `tdd.ts`, `verify.ts` |
| Ryzyko i waga | obszary wysokiego ryzyka, słowa wrażliwe, osłabione testy, waga `light`/`normal`/`full`. W rdzeniu, bo minimum zależy od wagi | `risk.ts` |

### 2.2a Biblioteki workflow (`kind: lib`)

Wspólna logika, której potrzebują niektóre workflow, ale nie minimum organizacji. Workflow deklaruje je w `requires.modules`.

| Moduł | Co robi | Kto używa | Źródło w kicie |
| --- | --- | --- | --- |
| `lib-anchors` | kotwice: identyfikatory wymagań (`AC-n`, `REQ-n`) powiązane z testami (i później z kodem), braki, testy pominięte i skupione, dryf. Stan testów bierze z dowodów rdzenia | `workflow-sdd`, `workflow-anchored-spec` | uogólnione `trace.ts` |
| `lib-review` | review w świeżym kontekście (important, minor, pre-existing), najwyżej 2 rundy, kontrola na przyszłość dla important, skill `adlc-review`, bramka `review-closed` | `workflow-sdd`, opcjonalnie inne | `review.ts` |

Jeśli organizacja chce wymagać review w każdym workflow, robi to w warstwie `policy`: oznacza `lib-review` jako moduł wymagany i dodaje jego bramkę do `before-done` (`checkpoints.before-done.require: ["lib-review:review-closed"]`). Rdzeń sprawdza wtedy obecność modułu i wynik bramki. Ten sam mechanizm działa dla każdej bramki z modułu.

### 2.3 Rdzeń: kontrakty z wersją domyślną

| Kontrakt | Opis | Domyślnie w rdzeniu | Moduły |
| --- | --- | --- | --- |
| workflow | etapy, aktorzy, skille, bramki, mapowanie na punkty kontrolne, warunek "gotowe" | brak workflow: praca swobodna, guardy, minimum org w `before-done` | `workflow-sdd`, `workflow-lite`, `workflow-bugfix`, `workflow-anchored-spec` |
| tracker | neutralny `ticket.json` (cel, kryteria, linki, pytania, stan) | zadanie z pliku `.md` albo wpisane ręcznie | `tracker-jira`, `tracker-github`, `design-figma` |
| runner | uruchom wybrane testy → red, green, no-run | komenda i kod wyjścia | `runner-jest`, `runner-vitest`, `runner-maven`, `runner-pytest` |
| layout | obszary: `paths`, `verify`, `dependents` | całe repo to jeden obszar | `layout-nx-domains`, `layout-monorepo` |
| adapter | skille, instrukcje, guardy, tiery modeli, opcjonalnie uruchomienie bez okna i koszty | `AGENTS.md` i `.agents/skills` | `adapter-claude`, `adapter-codex`, `adapter-gemini` |

### 2.4 Kontrakt workflow

Workflow to moduł `kind: workflow` z plikiem `workflow.json`. Szkic (do weryfikacji na `workflow-sdd` i `workflow-lite` jednocześnie):

```json
{
  "id": "sdd",
  "needs": { "tracker": true, "runner": true },
  "requires": { "modules": ["lib-anchors", "lib-review"] },
  "stages": [
    { "id": "intake", "actor": "script", "run": "sdd brief {task}", "produces": ["intake/brief.md"] },
    { "id": "spec", "actor": "agent", "skill": "adlc-spec", "check": "sdd spec-check {task}" },
    { "id": "spec-approval", "actor": "human", "approve": "spec" },
    { "id": "plan", "actor": "agent", "skill": "adlc-plan", "check": "sdd plan-check {task}" },
    { "id": "plan-approval", "actor": "human", "approve": "plan", "checkpoint": "before-code" },
    { "id": "red", "actor": "script", "run": "anchors run {task} --phase=red" },
    { "id": "code", "actor": "agent", "skill": "adlc-build" },
    { "id": "green", "actor": "script", "run": "anchors run {task} --phase=green" },
    { "id": "review", "actor": "agent", "skill": "adlc-review", "check": "review status {task} --closed" },
    { "id": "pr-body", "actor": "script", "run": "sdd pr-body {task}", "checkpoint": "before-done" }
  ]
}
```

Zasady kontraktu:

- Etap ma aktora, a bramka to komenda z kodem wyjścia. Silnik nie interpretuje treści etapów.
- Workflow musi oznaczyć `before-code` (jeśli ma etap pisania kodu) i `before-done`. W tych punktach rdzeń dokłada minimum org (np. zgoda człowieka przy wadze `full`, dowody zielone i świeże, brak otwartych stopów).
- Workflow nie może wyłączyć minimum org, guardów ani limitu powtórzeń (ten sam etap trzy razy bez zmiany plików kończy się stopem).
- Workflow może dodać własne komendy CLI (`ck-adlc sdd ...`) i własne skille.

Kandydaci:

| Workflow | Dla kogo | Etapy |
| --- | --- | --- |
| `workflow-sdd` | zadanie z trackera, zmiana wymagająca speca | intake → spec → plan → red → kod → green → review → pr-body (dzisiejszy ADLC) |
| `workflow-lite` | praca bez numeru zadania, eksperyment, drobna zmiana | rozmowa → kod → verify → podsumowanie dowodów (`before-done`) |
| `workflow-bugfix` | błąd | odtworzenie → test regresji (red) → poprawka (green) → verify → opis |
| `workflow-anchored-spec` | kandydat, definicja do potwierdzenia | jak rozumiem: spec żyjący razem z kodem, wymagania zakotwiczone w testach i kodzie, wykrywanie dryfu przy każdej zmianie zamiast specu na jedno zadanie. Opiera się na `lib-anchors` |

### 2.5 Pozostałe moduły

Manifest `ck-module.json` (wspólny dla wszystkich rodzajów):

```json
{
  "id": "runner-jest",
  "version": "1.2.0",
  "kind": "runner",
  "requires": { "core": "^1.0.0", "modules": [] },
  "optional": ["layout-nx-domains"],
  "provides": {
    "commands": [{ "name": "jest-detect", "run": "node dist/detect.mjs" }],
    "skills": ["skills/jest-tdd"],
    "hooks": { "after-green": "node dist/hook.mjs" },
    "config": { "schema": "config.schema.json", "defaults": "defaults.json" },
    "workflow": null,
    "detect": ["package.json#devDependencies.jest"]
  },
  "permissions": { "network": false, "env": [], "timeoutSec": 60 }
}
```

| kind | Co dodaje | Przykłady |
| --- | --- | --- |
| `workflow` | sposób pracy: etapy, bramki, skille, komendy | `workflow-sdd`, `workflow-lite`, `workflow-bugfix` |
| `lib` | wspólna logika dla workflow, bez własnego sposobu pracy | `lib-anchors`, `lib-review` |
| `tracker` | zgłoszenie → `ticket.json` | `tracker-jira`, `tracker-github`, `design-figma` |
| `runner` | uruchamianie testów i odczyt wyniku | `runner-jest`, `runner-vitest`, `runner-maven` |
| `layout` | obszary repo i granice | `layout-nx-domains` |
| `check` | sprawdzenie w punkcie hakowym | `check-api-contract`, `check-domain-doctor`, `check-flags` |
| `adapter` | tłumaczenie na narzędzie agentowe | `adapter-claude`, `adapter-codex`, `adapter-gemini` |
| `mode` | zachowanie przekrojowe, niezależne od workflow | `mode-auto`, `mode-personas`, `guards-extra` |
| `skills` | wiedza | `practices-base`, `skills-*` |
| `org` | warstwy 2 i 3 | `org-<nazwa>`, `team-<nazwa>` |

Punkty hakowe: zdarzenia `stage:<id>:after` dowolnego workflow oraz punkty kontrolne `start`, `before-code`, `before-done`. Moduł `check` podpina się najlepiej do punktu kontrolnego, bo wtedy działa w każdym workflow. Hak dostaje identyfikator zadania i ścieżki w zmiennych środowiskowych, zwraca ustalenia (`severity`, `code`, `message`), nie edytuje artefaktów, niczego nie zatwierdza i nie woła modelu.

Źródła modułów: wbudowane w pakiet rdzenia, w repo projektu (`tools/*/ck-module.json`), rejestr organizacji, osobiste. Bezpieczeństwo: akceptacja uprawnień przed włączeniem, sumy i wersje, brak skryptów instalacyjnych, czyste środowisko haków, limit czasu, audyt skilli, lista dozwolonych źródeł.

### 2.6 Adaptery dostawców

| Możliwość | Neutralne źródło | Claude Code | Codex / Gemini | Gdy narzędzie nie wspiera |
| --- | --- | --- | --- | --- |
| skille | `.agents/skills/*/SKILL.md` | `.claude/skills` | katalog narzędzia albo wskaźnik | wskaźnik w `AGENTS.md` |
| instrukcje | blok w `AGENTS.md` | wskaźnik w `CLAUDE.md` | `AGENTS.md`, `GEMINI.md` jako wskaźnik | `AGENTS.md` |
| guardy | `ck-adlc guard ...` | hooki w `settings(.local).json` | hooki, jeśli są | git hook `pre-commit` + bramki skryptu |
| tiery modeli | `fast`, `std`, `deep` | haiku / sonnet / opus | mapowanie w ustawieniach | wskazówka w tekście |
| bez okna (opcjonalnie) | `run(prompt, budżet)` | `claude -p` | `codex exec`, `gemini -p` | `mode-auto` niedostępny |
| koszty (opcjonalnie) | `usage.jsonl` | parsowanie transkryptu | według narzędzia | brak raportu |

Gwarancje nie zależą od guardów: bramki i minimum org są w skrypcie i działają w każdym narzędziu. Zgodność sprawdza test konformancji adapterów w CI.

## 3. Warstwy ustawień (gradacja)

| # | Warstwa | Plik | W gicie | Kto ustawia |
| --- | --- | --- | --- | --- |
| 1 | rdzeń | `defaults.json` w pakiecie + `defaults` modułów | nie dotyczy | autorzy harnessu i modułów |
| 2 | organizacja (opcjonalna) | moduł `kind: org`, klucz `org` | repo organizacji | właściciel standardu |
| 3 | zespół (opcjonalna) | moduł `kind: org`, klucz `team` | repo zespołu | lider zespołu |
| 4 | projekt | `ck-adlc.json` w korzeniu repo | tak | zespół projektu |
| 5 | osoba, globalnie | `~/.config/ck-adlc/preferences.json` | nie | programista |
| 6 | osoba, w tym repo | `.ck-adlc-docs/local.json` | nie (exclude) | programista |

Klasy kluczy:

- `default`: każda niższa warstwa nadpisuje (np. `testConcurrency`, język speca).
- `policy`: niższa warstwa może tylko zaostrzyć. Przykłady: minimum bramek w punktach kontrolnych, dozwolone workflow (przecięcie list), dozwolone modele (tylko się zwęża), operacje `confirm` mogą stać się `deny`, minimalna waga zadań z obszarów ryzyka. Zasady z `tf`: `narrowed_modes`, `models_approved`, `isolation_min`, `autonomy.operations`.
- `personal`: tylko warstwy 5 i 6 (styl pracy, potwierdzanie każdego kroku, adapter, język odpowiedzi).
- `locked`: wyższa warstwa blokuje klucz, próba zmiany niżej to błąd `check`.

Workflow w warstwach:

- Organizacja może ograniczyć listę dozwolonych workflow i ustalić minimum bramek (`policy`).
- Projekt ustala domyślny workflow (`workflow.default`) i może wymagać konkretnego dla wybranych sytuacji (np. `workflow.require: { "risk": "full", "use": "sdd" }`).
- Osoba wybiera własny workflow w granicach powyższych, także dla pojedynczego zadania (`task start --workflow lite`).

Moduły w warstwach: organizacja oznacza moduły jako wymagane lub zalecane, projekt zapisuje włączone w `ck-adlc.json`, osoba dokłada własne w `local.json`. Osoba nie wyłącza modułu wymaganego przez wyższą warstwę. `ck-adlc config show` pokazuje każdą wartość z warstwą, z której pochodzi.

Warstwa projektu rozwiązuje otwarty problem z `TODO.md`: `testCommand` i mapa ryzyka nie muszą już żyć tylko w lokalnym `adlc.config.json`.

## 4. Układ repozytoriów

Repo harnessu:

```
packages/core/          rdzeń: src/, skills/, templates/, tests/, evals/, defaults.json, schema/
modules/<id>/           moduły wbudowane: ck-module.json, workflow.json (workflow), src/, skills/, tests/
org/template/           szablon modułu organizacji i zespołu
docs/                   plan, architektura (C4), ADR, rejestr transferu, pisanie modułów i workflow
tools/                  bramka modułów (struktura, audyt skilli, konformancja), wydania
.github/workflows/      testy, eval, konformancja adapterów, wydanie (bez AI)
```

W projekcie po instalacji:

```
.ck-adlc/               rdzeń (bundle), manifest z sumami, moduły w .ck-adlc/modules/<id>   (exclude)
.agents/skills/         skille rdzenia i modułów                                           (exclude)
.claude/skills, ...     wynik adaptera                                                     (exclude)
.ck-adlc-docs/          tasks/<id>/, project/, local.json                                  (exclude)
ck-adlc.json            ustawienia projektu, moduły, domyślny workflow                     (commit, opcjonalnie)
AGENTS.md               blok między znacznikami                                            (wg trybu)
```

Tryb prywatny (domyślny): wszystko w `.git/info/exclude`. Tryb zespołowy (`--shared`): `ck-adlc.json`, blok w `AGENTS.md` i `ck-adlc.lock.json` (wersje i sumy rdzenia i modułów) są commitowane.

## 5. Podział dzisiejszego kitu

| Plik kitu | Linii | Dokąd |
| --- | --- | --- |
| `kit/install.ts`, `exclude.ts`, `files.ts`, `payload.ts` | 347 | rdzeń: instalator |
| `cli.ts` | 1029 | rdzeń (komendy platformy i prymitywów) + `workflow-sdd` (komendy `sdd ...`) |
| `config.ts` | 31 | rdzeń: warstwy ustawień (przepisane) |
| `next.ts` | 276 | rdzeń: silnik etapów (część ogólna) + `workflow-sdd`: `workflow.json` (etapy SDD) |
| `stop.ts`, `risk.ts` | 440 | rdzeń: prymitywy |
| `review.ts` | 211 | `lib-review` |
| `runs.ts` | 56 | rdzeń: dowody |
| `trace.ts` | 187 | `lib-anchors` (uogólnione) |
| `tdd.ts`, `verify.ts` | 560 | rdzeń: uruchamianie i zapis dowodów; `lib-anchors`: przebieg red/green dla kotwic; `workflow-sdd`: wyjątki w planie |
| `profile.ts` | 568 | rdzeń: init; detektory Node/Jest/Nx jako dane rdzenia |
| `interface.ts` | 96 | rdzeń: typy neutralne |
| `spec.ts`, `plan.ts`, `pr.ts`, `brief.ts`, `readiness.ts` | 1151 | `workflow-sdd` (część `plan.ts` o importach i `sharedEntrypoint` do `layout-nx-domains`) |
| `ticket.ts`, `parse.ts`, `html.ts` | 593 | `tracker-jira` |
| `domains.ts` | 84 | `layout-nx-domains` |
| odczyt wyniku Jest i Vitest (z `runs.ts`, `tdd.ts`) | | `runner-jest`, `runner-vitest` |

Skille:

| Skill | Dokąd |
| --- | --- |
| `ck-adlc` | rdzeń: ogólny driver (pyta `next`, wykonuje krok, pyta człowieka w bramce), działa z każdym workflow |
| `ck-adlc-init`, `adlc-stop` | rdzeń |
| `adlc-review` | `lib-review` |
| `adlc-spec`, `adlc-plan` | `workflow-sdd` |
| `adlc-intake` | `tracker-jira` (pobranie) + `workflow-sdd` (brief) |

## 6. Fazy

### Faza 0: decyzje i szkielet (ok. 1 tydzień)

- [ ] Decyzje z sekcji 10.
- [ ] Szkielet repo, CI, Conventional Commits, wydanie SemVer (wzór: `tf` `scripts/release.py`, `core-semver`), publikacja do GitHub Packages.
- [ ] ADR-001 architektura (rdzeń, prymitywy, moduły), ADR-002 runtime, ADR-003 format modułu, ADR-004 kontrakt workflow.
- [ ] Rejestr transferu `docs/transfer-register.md` z decyzjami z sekcji 8.

Kryterium: pusty rdzeń instaluje się `npx @circlek-global/ck-adlc install` i odinstalowuje bez śladu.

### Faza 1: rdzeń i `workflow-sdd` z kitu (3 do 4 tygodni)

- [ ] Kit z archiwum przeniesiony w obecnym kształcie, testy i eval zielone (punkt odniesienia).
- [ ] Wydzielenie prymitywów (zadania, silnik etapów, punkty kontrolne, zgody i stop, dowody, ryzyko) i kontraktów z wersjami domyślnymi.
- [ ] Wydzielenie `lib-anchors` (z `trace.ts`) i `lib-review` (z `review.ts`).
- [ ] Kontrakt workflow projektowany na dwóch przypadkach naraz: `workflow-sdd` (przeniesiony ADLC) i `workflow-lite` (bez numeru zadania i bez faz). Jeśli kontrakt obsłuży oba, jest dość ogólny.
- [ ] Moduły wbudowane ładowane statycznie: `workflow-sdd`, `workflow-lite`, `lib-anchors`, `lib-review`, `tracker-jira`, `layout-nx-domains`, `runner-jest`, `runner-vitest`, `design-figma`.
- [ ] Neutralne formaty: `ticket.json`, obszar, wynik runnera, `workflow.json`.
- [ ] Eval z 25 zasianymi błędami przechodzi w `workflow-sdd` bez zmiany wyników.

Kryterium: ścieżka EBO-17558 z pilotażu przechodzi w `workflow-sdd`, rdzeń nie zawiera słów "spec", "plan", "Jira", "nx" ani "jest" w logice, a zmiana bez numeru zadania przechodzi w `workflow-lite` z dowodami w `before-done`.

### Faza 2: warstwy ustawień i minimum org (1 do 2 tygodni)

- [ ] Schemat kluczy z klasami `default`, `policy`, `personal`, `locked`.
- [ ] Sześć warstw, scalanie, zawężanie, `config show` ze źródłem.
- [ ] Minimum bramek w punktach kontrolnych z warstwy `policy`, egzekwowane w każdym workflow, także bramki modułów wymaganych przez org (np. `lib-review:review-closed`).
- [ ] Wybór workflow z warstw (`workflow.default`, `workflow.allowed`, `workflow.require`).
- [ ] `ck-adlc.json`, migracja z `adlc.config.json` (`migrate`).
- [ ] Testy przeniesione z `tf` `test_config_layers.py`.

Kryterium: organizacja wymaga zgody człowieka przy wadze `full`; zadanie w `workflow-lite` o wadze `full` zatrzymuje się w `before-done` na zgodzie.

### Faza 3: system modułów (2 do 3 tygodni)

- [ ] Schemat `ck-module.json`, loader, zależności, zgodność wersji.
- [ ] Dynamiczne ładowanie modułów z Fazy 1.
- [ ] Punkty hakowe (zdarzenia etapów i punkty kontrolne), czyste środowisko, limit czasu, format ustaleń.
- [ ] `modules list|info|add|remove|update`, skill `ck-adlc-modules`.
- [ ] Bezpieczeństwo: akceptacja uprawnień, sumy, audyt skilli, dozwolone źródła.
- [ ] Eval: moduł zgłasza błąd, wiesza się, zwraca śmieci, prosi o niezadeklarowany sekret; workflow próbuje ominąć minimum org.
- [ ] Pierwsze moduły z prawdziwych potrzeb: `check-api-contract`, `check-domain-doctor`, `check-flags`, podpięte do punktów kontrolnych (działają w każdym workflow).

Kryterium: nowe sprawdzenie albo nowy workflow dodaje się modułem, bez zmiany w rdzeniu.

### Faza 4: adaptery (2 do 3 tygodni)

- [ ] Interfejs adaptera z deklaracją możliwości i zachowaniem zastępczym.
- [ ] `adapter-claude` z parytetem wobec dzisiejszego kitu.
- [ ] Guardy bazowe przepisane z `tf` z testami i korpusem z `tools/stress.py`.
- [ ] `adapter-codex`, `adapter-gemini`.
- [ ] Test konformancji w CI i ręczny przebieg `workflow-sdd` i `workflow-lite` na trzech dostawcach.

### Faza 5: kontrolowany transfer z `tf`, fala 1 (2 tygodnie)

Elementy z kolumny "fala 1" w sekcji 8, każdy osobnym PR z wpisem w rejestrze transferu. W tej fazie także `workflow-bugfix`.

### Faza 6: dystrybucja w organizacji i pilotaż (2 do 4 tygodni)

- [ ] Moduł `org-<organizacja>`, rejestr modułów organizacji.
- [ ] Dokumentacja: instalacja w 5 minut, pisanie modułu, pisanie workflow, moduł organizacji.
- [ ] Pilotaż: 2 zespoły, różne stosy, różni dostawcy, co najmniej dwa różne workflow.
- [ ] Metryki: czas od zgłoszenia do PR, odsetek wymagań z testami, odrzucenia na bramkach, pozycje "Not proven", powtórzenia etapów, który workflow wybierają ludzie.

### Faza 7: fala 2 i nowe workflow

`workflow-anchored-spec` (po potwierdzeniu definicji), `mode-auto`, persony, zestawy skilli z `pack-it`, raport kosztów, według wyników pilotażu.

## 7. Proces kontrolowanego transferu z `tf`

1. Wpis w `docs/transfer-register.md`: ścieżka w `tf`, wersja `tf` (25.48.0), decyzja, uzasadnienie, właściciel.
2. Lista założeń Claude Code w elemencie i sposób ich usunięcia albo przeniesienia do adaptera.
3. Przepisanie z testami: przypadki testowe z `tf` przechodzą pierwsze, potem kod.
4. Skille przechodzą neutralizację (bez nazw narzędzi w krokach, "Tool notes", treść zgłoszeń jako dane), audyt i co najmniej 3 scenariusze.
5. Wpis dostaje link do PR i datę. Zmiany w `tf` nie przechodzą automatycznie.

## 8. Rejestr transferu: decyzje wstępne

| Element `tf` | Ścieżka | Decyzja | Fala | Uwagi |
| --- | --- | --- | --- | --- |
| warstwy ustawień i zawężanie | `core/factory/packs.py`, `test_config_layers.py` | rdzeń | F2 | klasy kluczy |
| instalator: backup, rollback, źródła | `update.py`, `install.py` | rdzeń | F1 | |
| tryb prywatny i zespołowy, lock | `install.py` | rdzeń | F2 | |
| `config show` ze źródłem | `tf.py` | rdzeń | F2 | |
| blok instrukcji między znacznikami | `install.py` | rdzeń (`AGENTS.md`) + adapter | F4 | |
| guardy: polecenia, ścieżki, sekrety | `core/hooks/guard_bash.py`, `guard_paths.py`, `scan_secrets.py` | rdzeń + adapter | F4 | |
| audyt skilli, zaufanie do źródeł | `skill_audit.py`, `pack-trust.json` | rdzeń | F3 | |
| format modułu | `pack.yaml`, `PUBLIC_API.md` | rdzeń (inspiracja) | F3 | bez `facets` i routingu |
| detektory stosu | `knowledge/registry/detectors/stack.yaml` | rdzeń (dane) | F1 | |
| wydania SemVer, Conventional Commits | `scripts/release.py`, `core-semver` | narzędzia repo | F0 | |
| bramka skilli | `skill_gate.py` | narzędzia repo + `modules check` | F3 | |
| tiery fast/std/deep | `config.yaml` | rdzeń (pojęcie) + adapter | F4 | |
| styl pracy (autonomous, step-by-step, conversation) | `config.yaml` `styles` | rdzeń (klucz `personal`) + adapter | F2 | |
| `tdd_guard`, `quality_gate`, `skill_hint` | `core/hooks/` | `guards-extra` | 1 | |
| grounding, bezpieczeństwo agenta, git workflow, conventional commits | `core/skills/` | `practices-base` | 1 | |
| pętla zadanie → PR | `tf-task`, `run_state.py` | inspiracja dla `workflow-sdd` | 1 | tylko pomysły, nie kod |
| fazy 0–9 dostarczania | `core-delivery-lifecycle` | możliwy osobny workflow | 2 | jeśli ktoś chce pracować fazami `tf` |
| pętla autonomiczna | `work.py` | `mode-auto` | 2 | nigdy dla `full` |
| kontrola kosztów, log użycia | `core-cost-control`, `log_usage.py` | moduł `cost` | 2 | |
| persony, role, cechy | `packs/*/personas`, `roles`, `traits` | `mode-personas` | 2 | |
| skille inżynierskie | `packs/pack-it/skills/*` | `skills-*` | 2 | wybór po pilotażu |
| `pack-ux`, `pack-docs`, `pack-editorial-pl` | `packs/` | moduły `skills-*` | 2 | |
| `core-project-record` | `core/skills/` | nie bierzemy | | stan zadań jest w prymitywach |
| izolacja w kontenerze, `cleanroom_guard` | `container/`, `core/hooks/` | później | | |
| `mode-pdi`, `mode-quorum`, `jev_guard`, DI Suite | `modes/`, `core/hooks/` | nie bierzemy | | zewnętrzne usługi `tf` |
| plugin Claude, Managed Agents, `mode-team`, statusline | | ewentualnie `adapter-claude` | | |

## 9. Ryzyka

- **Za cienki rdzeń.** Jeśli prymitywy minimum nie trafią do rdzenia, workflow obejdą wspólne gwarancje. Przeciwdziałanie: zgody, dowody, waga i punkty kontrolne w rdzeniu, kryterium Fazy 1 na dwóch różnych workflow.
- **Za gruby rdzeń** (pokusa dokładania "wspólnych" rzeczy). Przeciwdziałanie: test z sekcji 2.2 przy każdym nowym prymitywie, reszta jako `kind: lib`.
- **Kontrakt workflow za wąski albo za szeroki.** Przeciwdziałanie: projektowany na `sdd` i `lite` jednocześnie, wersja `0.x` do końca pilotażu, `bugfix` jako trzeci test w Fazie 5.
- **Rozrost jak w `tf`.** Przeciwdziałanie: moduł tylko z prawdziwej potrzeby, rejestr transferu, minimum punktów hakowych.
- **Rozjazd praktyk między zespołami** (każdy wybiera inny workflow). Przeciwdziałanie: minimum org w punktach kontrolnych, `workflow.allowed` i `workflow.require` w warstwach, metryka wyboru workflow w pilotażu.
- **Niezależność od modelu tylko na papierze.** Przeciwdziałanie: test konformancji i przebieg na trzech dostawcach przed 1.0.
- **Bezpieczeństwo modułów**, w tym workflow, które są instrukcjami dla agenta. Przeciwdziałanie: sekcja 2.5.
- **Migracja obecnych użytkowników kitu.** Przeciwdziałanie: `migrate`, zachowanie nazw `.ck-adlc/` i `.ck-adlc-docs/`, `workflow-sdd` jako domyślny tam, gdzie dziś działa kit.

## 10. Decyzje do podjęcia (Faza 0)

| # | Pytanie | Rekomendacja |
| --- | --- | --- |
| D1 | Runtime rdzenia: TypeScript/Node czy Python? | TypeScript/Node: kit jest gotowy, dystrybucja przez `npx`, elementy `tf` przepisujemy |
| D2 | Workflow w rdzeniu czy jako moduł? | **przyjęte: moduł** (`kind: workflow`); w rdzeniu prymitywy i minimum org |
| D3 | Które prymitywy są w rdzeniu? | **przyjęte:** zadania, silnik etapów, punkty kontrolne, zgody i stop, dowody, ryzyko i waga; kotwice i review jako `lib-anchors` i `lib-review` |
| D4 | Domyślny workflow rdzenia, gdy żaden nie jest wybrany | brak workflow (praca swobodna z guardami i minimum org w `before-done`); `workflow-lite` jako zalecany przez org |
| D5 | Co znaczy `anchored-spec`? | do opisania przez Ciebie; roboczo: spec żyjący z kodem, wymagania zakotwiczone w testach i kodzie, wykrywanie dryfu |
| D6 | Nazwa produktu i pakietu | zostawić `ck-adlc`, `@circlek-global/ck-adlc` |
| D7 | Czy `ck-adlc.json` jest commitowany? | tak, opcjonalnie |
| D8 | Warstwa organizacji jako moduł `kind: org`? | tak |
| D9 | Rejestr modułów organizacji | pakiety w GitHub Packages, indeks JSON do wyszukiwania |
| D10 | Kolejność adapterów | Claude (parytet), Codex, Gemini |
| D11 | Czy błąd z haka modułu blokuje? | moduł deklaruje wagę, projekt może podnieść (`policy`) |
