# ck-adlc: szkic modułów (odłożone, plan v4 w całości)

Stan na 23 gru 2026 (wydanie 0.11.0): to szkic historyczny (wersja 4). Rdzeń z niego powstał według [plan.md](plan.md), a praca nad zadaniami i review w innym kształcie, według [plan-dzialania.md](plan-dzialania.md):

- [x] Rdzeń
- [x] Praca nad zadaniami: *inaczej*, [`module-paths`](../modules/module-paths/README.md) zamiast `module-workflow`
- [x] Review: *inaczej*, część [`module-gates`](../modules/module-gates/README.md) zamiast osobnego `module-review`
- [ ] Moduły narzędziowe (Jira, Figma, Nx, Jest, Java)
- [ ] Kotwice spec ↔ testy, moduły wiedzy i projektowania
- [ ] Pilotaż z zespołami i benchmark

Legenda: `[x]` zrobione i sprawdzone, `[ ]` otwarte. Słowo *inaczej* oznacza, że wynik różni się od pierwotnego planu.

Różnice rdzenia względem tego szkicu:

| Szkic | Jest |
| --- | --- |
| trzy warstwy, organizacja odłożona | cztery warstwy: rdzeń, organizacja (`extends`, ADR-0006), projekt, osoba |
| `provides.config` ze schematem i `defaults.json` | schemat z wartościami domyślnymi w polu `default`; klucze w przestrzeni `<nazwa bez module->.*` (0.4.0, [modules.md](modules.md#module-settings)) |
| `adapter-claude` w rdzeniu, Codex i Gemini później | cztery adaptery w rdzeniu: Claude Code, Codex, Gemini CLI, Copilot (ADR-0007) |
| `uv tool install` albo `pipx` | skrypt startowy `install.sh` / `install.ps1` (instaluje przez `uv`, także Pythona) |
| ADR-004 `module-workflow` i typy | ADR-0004 to warstwy ustawień; praca nad zadaniami: ADR-0009 (bramki), ADR-0010 (ścieżki), ADR-0015 (feature) |
| moduły w osobnych repo | wspólne repo modułów `ck-adlc-modules` (ADR-0008); `module-gates` i `module-paths` w repo ck-adlc |

Wejście: archiwum `ck-adlc` (kit `tools/ck-adlc` w TS, skille `adlc-*`, notatki `TODO.md`), fabryka `tf` 25.48.0, raport [Tryby pracy agentów nad zadaniami](research/agent-working-modes.md).
Diagramy C4: [`architecture/`](architecture/README.md).

Zmiany względem wersji 3:

- ck-adlc to **osobny produkt**. `tf` jest źródłem sprawdzonych elementów, przenoszonych przez rejestr transferu. Nie jest bazą kodu ani wspólnym silnikiem.
- **Python (stdlib)** zamiast TS. Rust tylko punktowo, gdy pomiar pokaże problem. Kit TS staje się źródłem wymagań i kontraktów, nie kodem.
- **Rdzeń zawężony do harnessu**: instalacja, ustawienia, moduły, namespace skilli, adaptery, minimum bezpieczeństwa, cztery komendy. Silnik etapów, zgody, dowody, ryzyko, kotwice i review wychodzą do modułów.
- **Jeden moduł `module-workflow` z typami** (`sdd`, `bugfix`, `quick`, `research`) zamiast osobnych modułów workflow. `sdd` ma warianty `first`, `anchored`, `as-source`.
- **Proste komendy w namespace `/ck:*`**, wzorowane na Maistrze i `/tf-task`.
- **Trzy warstwy ustawień** (rdzeń → projekt → osoba). Warstwa organizacji jest odłożona, ale format jest na nią przygotowany. *(Zmienione: organizacja jest w rdzeniu, ADR-0006.)*
- Nazwy: `ck info`, `ck config`, `ck module`, pole `type` w manifeście, prefiks `module-`.

## 1. Cel i zasady

Harness to mały rdzeń, który każdy w organizacji instaluje jedną komendą. Wszystko poza rdzeniem to moduły, które projekt lub osoba dokłada według swojego stylu pracy. Harness działa z modelami Anthropic, Google, OpenAI i jest prosty w codziennym użyciu: kilka komend, rozsądne wartości domyślne.

1. **Wygodnie, prosto, modułowo.** Nowa komenda tylko wtedy, gdy nie wystarczy flaga. Nowy moduł tylko z prawdziwej potrzeby.
2. **Rdzeń to harness, nie metodyka.** Test dla każdego elementu: "czy ktoś w organizacji mógłby tego nie potrzebować?". Jeśli tak, to moduł. Rdzeń nie odwołuje się do żadnego modułu.
3. **Sam rdzeń jest użyteczny.** Bez modułów daje `/ck` (rozmowa w harnessie ze skillami w namespace), `/ck:init`, guardy i ustawienia.
4. **Silnik bez modelu.** Stan, bramki i dowody sprawdza skrypt. Model wykonuje kroki agenta, skrypt je weryfikuje.
5. **Neutralne formaty, adaptery w rdzeniu.** Skille w `.agents/skills/<nazwa>/SKILL.md`, instrukcje w `AGENTS.md`, konfiguracja w JSON. Adaptery Claude, Codex i Gemini są w rdzeniu, bo niezależność od dostawcy to obietnica rdzenia.
6. **Review jest stałe, tryb pracy jest konfigurowalny.** Tryb zmienia głębokość planowania i autonomię wykonania. Nie zmienia tego, czy jest review (raport: „Review jest jedynym etapem, który nie zależy od trybu”).
7. **Tryb wybiera się według niejasności, sprawdzalności i zasięgu skutków**, a typ zgłoszenia daje tylko wartość domyślną (raport: tytuł i „Duże firmy delegują to, co ma wyrocznię”).
8. **Człowiek decyduje w bramkach.** Harness nie commituje, nie pushuje i nie otwiera PR bez polecenia. W trybie `--auto` zamiast pytania jest STOP z zapisem.
9. **Bez AI w CI.** W pipeline'ach tylko deterministyczne komendy.
10. **Kontrolowany transfer z `tf`.** Każdy przeniesiony element ma wpis w rejestrze, testy i zapis pochodzenia.

## 2. Architektura

```
┌──────────────────────────────────────────────────────────────────────┐
│ MODUŁY module-* (dokłada projekt albo osoba)                         │
│ module-workflow  /ck:work /ck:dev /ck:bugfix /ck:quick /ck:research  │
│                  silnik etapów, zgody, STOP, dowody, ryzyko i waga   │
│ module-review    /ck:code-review, stałe soczewki                     │
│ module-anchors   kotwice spec ↔ testy (sdd anchored, as-source)      │
│ module-product-design  /ck:product-design                            │
│ module-jira · module-figma · module-nx · module-java · module-*      │
│ (warstwa organizacji: w rdzeniu, ADR-0006)                           │
├────────────────────── ck-module.json (type, provides) ───────────────┤
│ RDZEŃ (instaluje każdy)                                              │
│ ck install · update · info · uninstall                               │
│ ck config (rdzeń → projekt → osoba)    ck module list|add|remove|... │
│ namespace i widoczność skilli · adaptery Claude, Codex, Gemini       │
│ minimum bezpieczeństwa: AGENTS.md, guardy, skan sekretów             │
│ /ck · /ck:init · /ck:module · /ck:help                               │
└──────────────────────────────────────────────────────────────────────┘
```

Widoki: [rdzeń i moduły](architecture/img/2-Core-and-modules.png), [wnętrze rdzenia](architecture/img/3-Core-internals.png), [module-workflow](architecture/img/4-Module-workflow.png), [przebieg `/ck:work`](architecture/img/5-ck-work-flow.png).

### 2.1 Rdzeń

| # | Element | Co robi | Źródło |
| --- | --- | --- | --- |
| 1 | Instalacja i cykl życia | `ck install`: instaluje harness w repo, tworzy `.ck-adlc/`, dopisuje wpisy do `.git/info/exclude`. `ck update`: aktualizacja z kopią zapasową i rollbackiem, manifest instalacji z sumami. `ck info`: diagnoza instalacji, wersji, modułów i konfiguracji. `ck uninstall`: czyste usunięcie | kit `src/kit/*` (wymagania) + `tf` `install.py`, `update.py` (kod) |
| 2 | Ustawienia w trzech warstwach | rdzeń (domyślne) → projekt (`adlc.config.json` w repo) → osoba (`~/.ck-adlc/config.json`, opcjonalnie `.ck-adlc/me.json` dla jednego repo). Niższa warstwa nadpisuje wyższą, chyba że projekt zablokował klucz (`locked`). `ck config` pokazuje wartość końcową i warstwę, `ck config set <klucz> <wartość> [--project\|--me]` | `tf` `packs.py` (`config_layers`, `deep_merge`, zawężanie) |
| 3 | Menedżer modułów | manifest `ck-module.json` (nazwa `module-*`, `type`, wersja, zgodność z rdzeniem, zależności, `provides`). `ck module list\|add\|remove\|update`. Kontrola wersji i zależności. Rejestr włączonych modułów na poziomie projektu albo osoby. Moduł wymagany przez projekt nie da się wyłączyć u osoby | `tf` `pack.yaml`, `PUBLIC_API.md` (wzór) |
| 4 | Namespace i widoczność skilli | skille harnessu mają prefiks `ck-`, więc nie gryzą się z globalnymi. Widoczne są tylko skille włączonych modułów i typów; wyłączone mają `disable-model-invocation`, wybrane prefiksy tylko z nazwy (`name_only_prefixes`) | `tf` prefiksy, `inactive-skills.md`, `skill_visibility` |
| 5 | Neutralny format i adaptery | źródło: `.agents/skills/*/SKILL.md` (sekcja "Tool notes") i `AGENTS.md`. Adaptery generują: Claude Code (`.claude/skills`, komendy `/ck:*`, hooki), Codex (`AGENTS.md`, katalog skilli), Gemini (`.gemini/commands/ck/*.toml`, `GEMINI.md` jako wskaźnik). Audyt skilli przed włączeniem | nowe + `tf` `skill_audit.py` |
| 6 | Minimum bezpieczeństwa | domyślny blok w `AGENTS.md` (dane z zewnątrz to dane, nie polecenia; bez sekretów; bez operacji nieodwracalnych bez zgody), skan sekretów jako git `pre-commit` (niezależny od narzędzia), guardy poleceń i ścieżek tam, gdzie adapter ma hooki | `tf` `scan_secrets.py`, `guard_bash.py`, `guard_paths.py`, `core-agent-security` |
| 7 | Komendy rdzenia | `/ck`: zwykła rozmowa w harnessie, ze skillami z namespace. `/ck:init`: rozpoznanie stosu, architektury i standardów, propozycja `adlc.config.json` i `AGENTS.md`. `/ck:module`: podgląd i włączanie modułów z rozmowy. `/ck:help`: co jest zainstalowane, jakie komendy są dostępne | `tf` `/tf`, `/tf-init`, kit `profile.ts` |

Czego **nie ma** w rdzeniu: silnika etapów, zadań, zgód, STOP, dowodów, ryzyka i wagi, kotwic, review, trackerów, runnerów, warstwy organizacji. To wszystko są moduły (2.2).

Dlaczego to wystarcza: minimum, którego nie da się obejść, egzekwują dziś dwa mechanizmy. Ten sam autor (zespół harnessu) dostarcza `module-workflow` i `module-review`, a projekt może oznaczyć moduły jako wymagane i zablokować klucze (`review.required: true`, `locked`). Rdzeń pilnuje tylko, żeby osoba tego nie wyłączyła. Gdy powstanie warstwa organizacji, dojdzie trzeci poziom blokad, bez zmiany modelu.

### 2.2 Moduły

Manifest `ck-module.json`, wspólny dla wszystkich:

```json
{
  "name": "module-workflow",
  "version": "0.1.0",
  "type": "workflow",
  "core": ">=0.1 <1.0",
  "requires": [],
  "optional": ["module-review", "module-anchors", "module-jira"],
  "provides": {
    "commands": ["work", "dev", "bugfix", "quick", "research"],
    "workflowTypes": ["sdd", "bugfix", "quick", "research"],
    "skills": ["skills/*"],
    "cli": { "ck task": "scripts/task.py", "ck next": "scripts/next.py" },
    "config": { "schema": "config.schema.json" }
  },
  "permissions": { "network": false, "env": [], "timeoutSec": 60 }
}
```

`type`: `workflow`, `review`, `knowledge`, `tracker`, `stack`, `design` (`org` usunięty: warstwa organizacji jest w rdzeniu, ADR-0006). Nazwy katalogów i pakietów mają prefiks `module-`, komendy krótkie nazwy (`/ck:work`, nie `/ck:module-workflow-work`). Skrypty modułów: Python stdlib; inny język tylko jako gotowy plik binarny zadeklarowany w manifeście.

- [x] `module-workflow` (workflow): komendy pracy nad zadaniami, silnik etapów i prymitywy (2.3) (faza: 1). *Inaczej:* `module-paths` z `/ck:work`, `/ck:quick`, `/ck:bug` i `/ck:feature`; bez `/ck:research`.
- [x] `module-review` (review): `/ck:code-review`, stałe soczewki, bramka `review-closed` (2.4) (faza: 1). *Inaczej:* `/ck:review` i świeży recenzent w `module-gates`, bez soczewek zależnych od wagi.
- [ ] `module-anchors` (workflow): kotwice wymagań (`AC-n`) ↔ testy, dryf, `[replaces KEY AC-n]`; potrzebny dla `sdd` `anchored` i `as-source` (faza: 3).
- [ ] `module-product-design` (design): `/ck:product-design`: od pomysłu do PRD i kryteriów (faza: 4).
- [ ] `module-jira` (tracker): zgłoszenie → `ticket.json` (MCP albo REST), szablony story i buga (faza: 1).
- [ ] `module-figma` (design): węzły i teksty z Figmy w briefie (faza: 4).
- [ ] `module-nx`, `module-jest`, `module-java` (stack): obszary repo, runner testów, odczyt wyniku (faza: 1 (Nx, Jest), 4 (Java)).
- [ ] `module-practices` (knowledge): grounding, git workflow, conventional commits z `tf` (faza: 4).
- [ ] `module-skills-*` (knowledge): wybrane skille z `pack-it`, `pack-ux`, `pack-docs` (faza: 5).
- [x] ~~`module-org`~~: zastąpiony warstwą organizacji w rdzeniu (ADR-0006) (faza: usunięty).

Źródła modułów: wbudowane w pakiet rdzenia, w repo projektu (`tools/*/ck-module.json`), repo git organizacji. Bezpieczeństwo: akceptacja uprawnień przed włączeniem, sumy i wersje, brak skryptów instalacyjnych, audyt skilli, limit czasu.

### 2.3 `module-workflow`: praca nad zadaniami

Jedyna część, gdzie ludzie naprawdę różnią się stylem (raport: „Narzędzia SDD dodały lekkie ścieżki”, „Preferencje osoby mieszczą się w stałej ramie zespołu”). Dlatego tu są tryby, a reszta harnessu jest stała.

**Komendy:**

| Komenda | Dla czego | Co robi |
| --- | --- | --- |
| `/ck:work <wejście>` | dowolne zadanie, gdy nie chcesz wybierać | router: rozpoznaje wejście (numer zgłoszenia, tekst, plik), ocenia niejasność, sprawdzalność i zasięg, wybiera typ i mówi to jednym zdaniem. Pyta najwyżej raz, tylko gdy niejasne. Pierwsze słowo wymusza drogę (`quick`, `bug`, `sdd`, `pytanie`), jak w `/tf-task` |
| `/ck:dev <wejście> [--sdd=first\|anchored\|as-source]` | story, task, zmiana zachowania | typ `sdd` (poniżej) |
| `/ck:bugfix <wejście>` | błąd | odtworzenie → test regresji (red) → poprawka (green) → verify. Bez repro albo w obszarze wysokiego ryzyka: eskalacja do `sdd` z pytaniem |
| `/ck:quick <opis>` | drobna, jasna zmiana | bez speca i planu; kod → verify → podsumowanie dowodów. Limit rozmiaru (np. 3 pliki); przekroczenie → propozycja `dev` |
| `/ck:research <pytanie>` | research spike | bez kodu produkcyjnego; wynik to notatka z rekomendacją i źródłami, opcjonalnie prototyp w osobnej gałęzi |

Epik nie ma własnej komendy: `/ck:work` na epiku proponuje podział na zadania (wzór: `proc-requirements-shaping` w `tf`), każde idzie osobno.

**Dwie osie trybu** (raport: „Dwie osie autonomii”; jak Kiro Vibe/Spec i Autopilot/Supervised):

| Oś | Wartości | Jak ustawić |
| --- | --- | --- |
| głębokość planowania | `none` (quick) · `plan` · `spec` (sdd) | typ zadania, flaga, domyślne w projekcie dla typu |
| autonomia wykonania | `step` (zgoda na każdy krok) · `gates` (zgoda w bramkach, domyślne) · `auto` (bez pytań, STOP zamiast pytania) | `--step`, `--auto`, klucz `workflow.autonomy` u osoby |

Projekt ustala sufit: np. `workflow.autonomy.max: "gates"` dla obszarów wysokiego ryzyka albo wagi `full` (`locked`). Osoba wybiera w granicach sufitu.

**Typ `sdd` i warianty** (taksonomia Böckeler, raport: „Narzędzia SDD dodały lekkie ścieżki”):

| Wariant | Co znaczy | Gdzie spec | Wymaga |
| --- | --- | --- | --- |
| `first` (domyślny) | spec na zadanie, potem plan i kod; spec zostaje w historii zadania | `.ck-adlc-docs/tasks/<id>/` (poza gitem) | nic |
| `anchored` | spec żyje razem z kodem; zmiana aktualizuje spec przez delty, kotwice `AC-n` wiążą wymagania z testami, wykrywanie dryfu | `workflow.sdd.specDir` w repo (np. `docs/specs/`) | `module-anchors` |
| `as-source` | spec jest źródłem, kod jest generowany i nie jest edytowany ręcznie | `workflow.sdd.specDir` | `module-anchors`; **eksperyment**, za flagą |

Domyślny wariant ustawia projekt (`workflow.sdd.variant`).

**Etapy `sdd`** (dzisiejszy ADLC z kitu): intake → spec → zatwierdzenie speca → plan → zatwierdzenie planu → red → kod → green → review → pr-body. Etapy zatwierdzeń działają według osi autonomii.

**Prymitywy wewnątrz modułu** (przeniesione z rdzenia v3):

| Prymityw | Co robi | Źródło |
| --- | --- | --- |
| Zadania | `ck task start\|list\|status`, stan w `.ck-adlc-docs/tasks/<id>/` | kit (wymagania), `tf` `run_report.py`, `run_state.py` |
| Silnik etapów | `ck next <task>`: etap, aktor (`script`/`agent`/`human`), komenda, skill, bramka. Stan tylko z plików. Definicje typów w `types/<typ>.json` | kit `next.ts` (wymagania) |
| Zgody i STOP | `ck approve --by=human:<id>`, STOP w stałym kształcie (powód, pytanie, 2–3 opcje, rekomendacja), najwyżej 2 próby naprawy na bramkę | kit `stop.ts`, `tf-task` |
| Dowody | przebiegi testów z odciskiem plików, `no-run`, `stale-green`, `stale-red`, podsumowanie do PR | kit `runs.ts`, `tdd.ts`, `verify.ts` |
| Ryzyko i waga | obszary wysokiego ryzyka, słowa wrażliwe, osłabione testy, waga `light`/`normal`/`full`; waga wpływa na sufit autonomii i liczbę soczewek review | kit `risk.ts` |
| Router | wybór typu i trybu dla `/ck:work`, na tanim modelu, z jednozdaniowym uzasadnieniem | `tf` `/tf-task` (tabela wejścia), `intake.py` |

**Review w workflow.** Każdy typ, który zmienia kod (`sdd`, `bugfix`, `quick`), kończy się etapem review z `module-review`. Gdy `module-review` nie jest zainstalowany, workflow kończy się STOP-em z informacją, chyba że projekt jawnie ustawi `review.required: false`. Domyślnie `true`.

### 2.4 `module-review`: review bez trybów

- `/ck:code-review [zakres]`: review zmian, PR albo gałęzi. Ta sama logika jest wołana z etapu review w `module-workflow`.
- Świeży kontekst, ustalenia `important` / `minor` / `pre-existing`, najwyżej 2 rundy, bramka `review-closed`.
- **Stałe soczewki:** poprawność względem kryteriów, ryzyko i bezpieczeństwo, prostota (KISS, zakres). Waga zadania zmienia tylko liczbę soczewek (`light`: 1 łączona, `normal`: 2, `full`: 3 niezależne) i tier modelu recenzenta. Flagi `--risk`, `--simplicity`, `--spec` uruchamiają pojedynczą soczewkę.
- Review AI nie zatwierdza PR. Merge zatwierdza człowiek inny niż zlecający (raport: „Review jest jedynym etapem”; GitHub, Uber, Anthropic).
- Źródło: kit `review.ts`, skill `adlc-review`, `tf` `scope-reviewer`, `qa-change-review`.

### 2.5 Adaptery

| Możliwość | Neutralne źródło | Claude Code | Codex | Gemini | Gdy brak |
| --- | --- | --- | --- | --- | --- |
| skille | `.agents/skills/*/SKILL.md` | `.claude/skills/ck-*` | katalog skilli Codex | wskaźnik w `GEMINI.md` | wskaźnik w `AGENTS.md` |
| komendy `/ck:*` | `commands/*.md` w modułach | plugin `ck` → `/ck:work` | prompty w `AGENTS.md` | `.gemini/commands/ck/*.toml` → `/ck:work` | `ck <komenda>` w terminalu |
| instrukcje | blok w `AGENTS.md` | wskaźnik w `CLAUDE.md` | `AGENTS.md` | `GEMINI.md` jako wskaźnik | `AGENTS.md` |
| guardy | `ck guard ...` | hooki | hooki, jeśli są | hooki, jeśli są | git `pre-commit` + bramki skryptu |
| tiery modeli | `fast`, `std`, `deep` | haiku / sonnet / opus | mapowanie w ustawieniach | mapowanie w ustawieniach | wskazówka w tekście |
| bez okna | `run(prompt, budżet)` | `claude -p` | `codex exec` | `gemini -p` | `--auto` niedostępne |

Gwarancje nie zależą od hooków: bramki są w skryptach i działają w każdym narzędziu. Zgodność sprawdza test konformancji adapterów w CI.

### 2.6 Persony i zespół (z `tf`, później)

Moduł `module-personas` (albo `module-team`): persony składane z ról, metod, stosu, skilli, cech i nawyków jak w `tf` (`packs/*/personas`, `roles`, `traits`), dispatcher dobierający skład do problemu (`core-problem-routing`, katalog). Na wyjściu pliki agentów w neutralnym formacie rdzenia (`provides.agents`, plan rdzenia sekcja 9a). Domyślnie jeden wykonawca; zespół tylko dla problemów złożonych lub ryzykownych (koszt: benchmark `tf` vs Maister).

## 3. Ustawienia

| # | Warstwa | Plik | W gicie | Kto |
| --- | --- | --- | --- | --- |
| 1 | rdzeń | `schema.json` w pakiecie + schematy modułów (`provides.config`, pole `default`) | nie dotyczy | autorzy harnessu i modułów |
| 2 | projekt | `adlc.config.json` w korzeniu repo | tak (tryb zespołowy) albo nie (tryb prywatny) | zespół projektu |
| 3 | osoba | `~/.ck-adlc/config.json`, `.ck-adlc/me.json` | nie | programista |

Reguły:

- Niższa warstwa nadpisuje wyższą (`deep_merge` z `tf`).
- Projekt może zablokować klucz: `"locked": ["review.required", "workflow.autonomy.max"]`. Próba zmiany u osoby to błąd w `ck info`.
- Listy, które tylko się zwężają: dozwolone typy workflow, dozwolone modele (`narrowed_modes`, `models_approved` z `tf`).
- `ck config` pokazuje każdą wartość z warstwą, z której pochodzi.

Przykład `adlc.config.json`:

```json
{
  "modules": { "enabled": ["module-workflow", "module-review", "module-jira", "module-nx", "module-jest"],
               "required": ["module-review"] },
  "workflow": {
    "defaults": { "story": "sdd", "task": "sdd", "bug": "bugfix", "spike": "research" },
    "sdd": { "variant": "first", "specDir": "docs/specs" },
    "autonomy": { "default": "gates", "max": "auto", "maxForWeight": { "full": "gates" } }
  },
  "review": { "required": true },
  "testCommand": "npx nx test {project}",
  "risk": { "areas": ["libs/payments/**", "libs/auth/**"] },
  "locked": ["review.required", "workflow.autonomy.maxForWeight"]
}
```

Przykład `~/.ck-adlc/config.json`:

```json
{ "adapter": "claude", "workflow": { "autonomy": { "default": "auto" }, "defaults": { "task": "quick" } }, "language": "pl" }
```

Warstwa organizacji: w rdzeniu, wskazywana przez `extends` w `adlc.config.json` (ADR-0006), nie jako moduł.

## 4. Technologia i dystrybucja

- **Python 3.10+, tylko biblioteka standardowa** (jak `tf`). Uzasadnienie: przenoszenie z `tf` jest kopiowaniem z testami, a nie przepisywaniem; skrypty robią mało I/O; więcej osób w organizacji może dopisać moduł.
- **Rust punktowo**: tylko tam, gdzie pomiar pokaże problem (kandydaci: hooki wołane przy każdym wywołaniu narzędzia). Wtedy mały plik binarny wołany przez Pythona, z wersją w czystym Pythonie jako zapasową.
- **Dystrybucja**: paczka `ck-adlc` z komendą `ck`, instalowana skryptem startowym (`install.sh`, `install.ps1`), który używa `uv` i sam dostarcza Pythona 3.10+, także na Windows ([installation.md](installation.md)).
- **Kit TS** (ok. 5,6 tys. linii) nie jest przenoszony jako kod. Zostaje źródłem wymagań, kontraktów, testów akceptacyjnych i eval (25 zasianych błędów) oraz wiedzy z pilota EBO-17558.

## 5. Układ repozytoriów

Repo harnessu:

```
src/ck/                 rdzeń: cli.py, install.py, config.py, modules.py, skills.py, adapters/, guards/
modules/module-*/       moduły wbudowane: ck-module.json, types/, scripts/, skills/, commands/, tests/
docs/                   plan, architektura (C4), research, ADR, rejestr transferu, pisanie modułów
tests/                  testy rdzenia, konformancja adapterów, eval
tools/                  bramka modułów (struktura, audyt skilli), wydania
```

W projekcie po instalacji:

```
.ck-adlc/               rdzeń, manifest z sumami, moduły, me.json                (exclude)
.ck-adlc-docs/          tasks/<id>/: stan, zgody, STOP, dowody, spec (first)     (exclude)
.agents/skills/ck-*     skille rdzenia i modułów                                (exclude)
.claude/, .gemini/      wynik adaptera                                          (exclude)
adlc.config.json        ustawienia projektu                                     (commit w trybie zespołowym)
AGENTS.md               blok między znacznikami                                 (wg trybu)
docs/specs/             specy dla sdd anchored i as-source                      (commit)
```

## 6. Kit TS jako źródło wymagań

| Plik kitu | Linii | Dokąd trafia logika |
| --- | --- | --- |
| `kit/install.ts`, `exclude.ts`, `files.ts`, `payload.ts` | 347 | rdzeń: instalacja |
| `config.ts` | 31 | rdzeń: ustawienia (przepisane na warstwy) |
| `profile.ts` | 568 | rdzeń: `/ck:init`, detektory stosu |
| `interface.ts` | 96 | rdzeń: typy neutralne |
| `cli.ts` | 1029 | rdzeń (`ck install\|update\|info\|config\|module`) + `module-workflow` (`ck task\|next\|approve\|stop`) |
| `next.ts` | 276 | `module-workflow`: silnik etapów + `types/sdd.json` |
| `stop.ts`, `risk.ts` | 440 | `module-workflow`: STOP, ryzyko i waga |
| `runs.ts`, `tdd.ts`, `verify.ts` | 616 | `module-workflow`: dowody |
| `spec.ts`, `plan.ts`, `pr.ts`, `brief.ts`, `readiness.ts` | 1151 | `module-workflow`: typ `sdd` |
| `review.ts` | 211 | `module-review` |
| `trace.ts` | 187 | `module-anchors` |
| `ticket.ts`, `parse.ts`, `html.ts` | 593 | `module-jira` |
| `domains.ts` | 84 | `module-nx` |

Skille: `ck-adlc` → rdzeń `/ck` (driver); `ck-adlc-init` → `/ck:init`; `adlc-stop`, `adlc-spec`, `adlc-plan`, `adlc-intake` (brief) → `module-workflow`; `adlc-review` → `module-review`; pobranie zgłoszenia z `adlc-intake` → `module-jira`.

## 7. Fazy

### Faza 0: decyzje i szkielet (ok. 1 tydzień)

- [x] Decyzje z sekcji 11 (otwarta tylko D5).
- [x] Szkielet repo w Pythonie, CI, Conventional Commits, SemVer (wzór `tf` `scripts/release.py`).
- [x] ADR-001 architektura (mały rdzeń, moduły), ADR-002 Python stdlib, ADR-003 format `ck-module.json`. ADR-y o pracy nad zadaniami: 0009, 0010, 0012 i 0015.
- [x] Rejestr transferu `docs/transfer-register.md` z decyzjami z sekcji 9.
- [ ] Testy akceptacyjne i eval z kitu TS spisane jako przypadki niezależne od języka (razem z pracą nad zadaniami).

Kryterium: `uv tool install` i `ck install` instalują pusty rdzeń, `ck uninstall` usuwa go bez śladu. *(Spełnione, skryptem startowym zamiast `uv tool install`.)*

### Faza 1: rdzeń i pierwsze moduły (3 do 4 tygodni)

- [x] Rdzeń: instalacja, `ck info`, `ck config` z trzema warstwami i `locked`, `ck module`, namespace i widoczność skilli, `adapter-claude` w rdzeniu, minimum bezpieczeństwa, `/ck`, `/ck:init`, `/ck:module`, `/ck:help`. *(Z warstwą organizacji i czterema adapterami.)*
- [x] `module-workflow` z typami `sdd` (`first`), `bugfix`, `quick`; `/ck:work` z routerem. *Inaczej:* `module-paths` ze ścieżkami feature, bug i szybka zmiana.
- [x] `module-review` z `/ck:code-review` i etapem review w workflow. *Inaczej:* `/ck:review` w `module-gates`.
- [ ] `module-jira`, `module-nx`, `module-jest`.
- [ ] Eval z 25 zasianymi błędami przechodzi w `/ck:dev` z wynikami nie gorszymi niż kit TS.

Kryterium: ścieżka EBO-17558 przechodzi w `/ck:dev`; drobna zmiana bez numeru przechodzi w `/ck:quick` z dowodami i review; rdzeń nie zawiera słów "spec", "plan", "Jira", "nx" ani "jest" w logice.

### Faza 2: adaptery Codex i Gemini (2 tygodnie)

- [x] `adapter-codex`, `adapter-gemini` z komendami `/ck:*` tam, gdzie narzędzie je obsługuje (plus Copilot).
- [x] Guardy przeniesione z `tf` z testami i korpusem z `tools/stress.py`.
- [x] Test konformancji w CI (workflow `conformance`), ze ścieżkami na atrapie modelu w Claude Code, Codex i Gemini.
- [ ] Ręczny przebieg `/ck:feature` i `/ck:quick` na trzech dostawcach.

### Faza 3: `sdd anchored` i `module-anchors` (2 tygodnie)

- [ ] `module-anchors` z `trace.ts` i `tf` `module_spec.py` (drift, `[replaces KEY AC-n]`).
- [ ] `workflow.sdd.specDir`, delty speca, wykrywanie dryfu w review.
- [ ] `as-source` jako eksperyment za flagą, bez obietnic.

### Faza 4: wiedza, projektowanie, Java (2 tygodnie)

- [ ] `module-product-design`, `module-figma`, `module-practices`, `module-java`, `/ck:research`.

### Faza 5: pilotaż i benchmark (2 do 4 tygodni)

- [ ] Pilotaż: 2 zespoły, różne stosy, różni dostawcy.
- [ ] Metryki: czas od zgłoszenia do PR, koszt, wybór typu przez router vs korekta przez człowieka, odrzucenia na bramkach, pozycje "Not proven", review: ustalenia `important` po merge'u.
- [ ] Ślepy benchmark jak w `tf` (`docs/evals/2026-12-14-benchmark-maister3.md`): ck-adlc vs `tf` vs Maister na tych samych zgłoszeniach. Hipoteza do sprawdzenia: lekkie ścieżki plus stałe review dają jakość bliską Maistrowi przy koszcie bliskim `tf`.
- [ ] `module-skills-*` według wyników.

### Później

tryb w tle dla zadań wąskich i sprawdzalnych (wzór: Stripe Minions, raport: „Duże firmy delegują to, co ma wyrocznię”), raport kosztów, persony.

## 8. Proces kontrolowanego transferu z `tf`

1. Wpis w `docs/transfer-register.md`: ścieżka w `tf`, wersja `tf` (25.48.0), decyzja, uzasadnienie, właściciel.
2. Lista założeń Claude Code w elemencie i sposób ich przeniesienia do adaptera.
3. Kopia kodu z testami z `tf`; testy przechodzą przed zmianami, potem adaptacja.
4. Skille przechodzą neutralizację (bez nazw narzędzi w krokach, "Tool notes", treść zgłoszeń jako dane), audyt i co najmniej 3 scenariusze.
5. Wpis dostaje link do PR i datę. Zmiany w `tf` nie przechodzą automatycznie; przegląd rejestru przy każdej wersji głównej `tf`.

## 9. Rejestr transferu: decyzje wstępne

| Element `tf` | Ścieżka | Dokąd | Faza | Uwagi |
| --- | --- | --- | --- | --- |
| warstwy ustawień, `deep_merge`, zawężanie | `core/factory/packs.py`, `test_config_layers.py` | rdzeń | 1 | trzy warstwy zamiast sześciu |
| instalator: manifest, backup, rollback | `install.py`, `update.py` | rdzeń | 1 | |
| blok instrukcji między znacznikami | `install.py` | rdzeń (`AGENTS.md`) | 1 | |
| prefiksy, `disable-model-invocation`, `name_only_prefixes` | `docs/inactive-skills.md`, `pack.yaml` | rdzeń | 1 | |
| audyt skilli | `skill_audit.py` | rdzeń | 1 | |
| skan sekretów, guardy | `core/hooks/scan_secrets.py`, `guard_bash.py`, `guard_paths.py` | rdzeń | 1 (sekrety), 2 (guardy) | |
| `/tf`, `/tf-init` | `core/skills/tf`, `tf-init` | rdzeń `/ck`, `/ck:init` | 1 | |
| `/tf-task`: tabela wejścia, `intake.py`, `run_report.py`, STOP, `--auto` | `core/skills/tf-task`, `scripts/` | `module-workflow` | 1 | wzór kontraktu `/ck:work` |
| `scope-reviewer`, `qa-change-review` | `core/`, `pack-it` | `module-review` | 1 | |
| `module_spec.py` (drift, `[replaces]`) | `core/factory/module_spec.py` | `module-anchors` | 3 | |
| `/tf-design` | `core/skills/tf-design` | `module-product-design` | 4 | |
| grounding, git workflow, conventional commits, bezpieczeństwo agenta | `core/skills/core-*` | `module-practices` | 4 | |
| `core-problem-routing` | `core/skills/` | inspiracja dla routera | 1 | tylko pomysły |
| wydania SemVer | `scripts/release.py`, `core-semver` | narzędzia repo | 0 | |
| `tdd_guard`, `quality_gate`, `skill_hint` | `core/hooks/` | `module-workflow` (opcjonalnie) | 2 | |
| `work.py`, kontrola kosztów | `core/`, `core-cost-control` | tryb w tle, raport kosztów | później | |
| persony, `pack-it`, `pack-ux`, `pack-docs` | `packs/` | `module-skills-*` | 5 | wybór po pilotażu |
| `mode-pdi`, `mode-quorum`, `mode-team`, DI Suite, `jev_guard` | `modes/`, `core/hooks/` | nie bierzemy | | usługi specyficzne dla `tf` |
| `core-project-record`, `core-delivery-lifecycle` | `core/skills/` | nie bierzemy | | |

## 10. Ryzyka

- **Rozrost jak w `tf`.** Przeciwdziałanie: test z zasady 2, reguła "flaga zamiast komendy", moduł tylko z prawdziwej potrzeby.
- **Za cienki rdzeń, minimum do obejścia.** Przeciwdziałanie: `modules.required` i `locked` w projekcie, review domyślnie wymagane, `enforced` organizacji (ADR-0006).
- **Router źle wybiera tryb.** Przeciwdziałanie: jednozdaniowe uzasadnienie, korekta jednym słowem, metryka korekt w pilotażu, pierwsze słowo wymusza drogę.
- **Lekkie ścieżki obniżają jakość.** Przeciwdziałanie: review stałe także w `quick`, eskalacja z `bugfix` i `quick`, benchmark w Fazie 5.
- **Python na maszynach deweloperów.** Przeciwdziałanie: sprawdzenie w Fazie 0; w razie problemu `uv` instaluje własnego Pythona.
- **Niezależność od dostawcy tylko na papierze.** Przeciwdziałanie: test konformancji i przebieg na trzech dostawcach w Fazie 2.
- **Rozjazd z `tf`.** Przeciwdziałanie: rejestr transferu z wersją `tf` i przegląd przy wersjach głównych.
- **Migracja użytkowników kitu TS.** Przeciwdziałanie: zachowanie `.ck-adlc/`, `.ck-adlc-docs/`, `adlc.config.json`; `ck install` czyta stary format.

## 11. Decyzje

- [x] **D1. Relacja do `tf`**: **przyjęte:** osobny produkt, kontrolowany transfer przez rejestr
- [x] **D2. Język**: **przyjęte:** Python stdlib; Rust punktowo po pomiarze
- [x] **D3. Zawartość rdzenia**: **przyjęte:** sekcja 2.1
- [x] **D4. Workflow**: *inaczej:* `module-paths` ze ścieżkami quick, bug i feature (ADR-0010)
- [ ] **D5. Warianty `sdd`**: nierozstrzygnięte; dziś ścieżka feature odpowiada wariantowi `first`. Rekomendacja: `first` (domyślny), `anchored` (spec-anchored wg Böckeler, delty speca), `as-source` (eksperyment)
- [x] **D6. Nazwy**: **przyjęte:** prefiks `module-`, pole `type`, `ck info`, `ck config`, `ck module`, komendy `/ck:*`
- [x] **D7. Warstwy ustawień**: **przyjęte:** rdzeń, organizacja (`extends`, ADR-0006), projekt, osoba; ustawienia modułów w tych samych warstwach (0.4.0)
- [x] **D8. Review**: *inaczej:* w `module-gates` (ADR-0009), który organizacja albo projekt wpisuje do `modules.required`; bez soczewek zależnych od wagi
- [x] **D9. Dystrybucja**: **zrobione inaczej:** skrypt startowy `install.sh` / `install.ps1` przez `uv`; wewnętrzny indeks, gdy będzie
- [x] **D10. Kolejność adapterów**: **zrobione:** cztery adaptery w rdzeniu (Claude Code, Codex, Gemini CLI, Copilot), ADR-0007
- [x] **D11. Nazwa pliku projektu**: **przyjęte:** `adlc.config.json`
