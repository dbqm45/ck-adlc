# Adaptery narzędzi

`ck install --adapter claude,codex,gemini,copilot` (domyślnie wykryte narzędzia) tłumaczy neutralne źródła
harnessu na pliki, które czyta każde narzędzie. Logika zostaje w `ck`: adapter tylko wskazuje blok w `AGENTS.md`,
skille `.agents/skills/ck-*`, komendy i `ck guard`. Decyzja: [ADR-0007](adr/0007-adaptery-pliki-lokalne.md).

## Co powstaje

| Co | Claude Code | Codex | Gemini CLI | Copilot |
| --- | --- | --- | --- | --- |
| instrukcje | `CLAUDE.md` z `@AGENTS.md` (blok ck) | `AGENTS.md` | `context.fileName` w `.gemini/settings.json` | `AGENTS.md` |
| skille | kopia w `.claude/skills/` | `.agents/skills/` | `.agents/skills/` | `.agents/skills/` |
| agenci modułów | `.claude/agents/ck-*.md` | `.codex/agents/ck-*.toml` | `.gemini/agents/ck-*.md` | `.github/agents/ck-*.agent.md` |
| komendy | `.claude/commands/ck.md`, `ck/help.md` | `.codex/skills/ck`, `ck-help` | `.gemini/commands/ck.toml`, `ck/help.toml` | `.github/skills/ck`, `ck-help` |
| wywołanie | `/ck`, `/ck:help` | `$ck`, `$ck:help` | `/ck`, `/ck:help` | `/ck`, `/ck-help` |
| guardy | `.claude/settings.local.json` | `.codex/hooks.json` | `.gemini/settings.json` (`BeforeTool`) | `.github/hooks/ck.json` |

Guardy: polecenia powłoki idą do `ck guard bash`, odczyty i zapisy plików do `ck guard paths`
([security.md](security.md)). Copilot czyta też hooki Claude Code, więc `.github/hooks/ck.json` powstaje tylko
w trybie zespołowym albo gdy Claude nie jest włączony.

## Tryb prywatny i zespołowy

- **Pliki narzędzi są lokalne w obu trybach** (`.git/info/exclude`): to wynik generatora, a `ck install` u każdego
  członka zespołu odtwarza je dla jego systemu i jego narzędzi.
- **Plik ustawień narzędzia w gicie** (np. śledzony `.gemini/settings.json`) jest łączony tylko w trybie
  zespołowym. W prywatnym zostaje bez zmian, a `ck install` mówi, czego brakuje.
- **Łączymy tylko nasze wpisy**: hook, którego komenda zaczyna się od `ck guard`, i nazwy plików kontekstu Gemini.
  Wpisy człowieka zostają. `ck uninstall` przywraca plik co do bajtu, jeśli człowiek go w międzyczasie nie zmienił;
  inaczej usuwa tylko nasze wpisy.
- **Wskaźnik do instrukcji**: blok ck dochodzi do `CLAUDE.md`. Gdy `CLAUDE.md` jest w gicie, a tryb jest prywatny,
  trafia do `CLAUDE.local.md`. Gdy plik już odwołuje się do `@AGENTS.md`, nic nie dopisujemy.
- **Do commita w trybie zespołowym**: `ck install --shared` wypisuje pliki do dodania (`adlc.config.json`,
  `adlc.lock.json`, `AGENTS.md`, `.github/hooks/ck.json` i zmienione śledzone pliki narzędzi). Cloud agent Copilota
  czyta hooki tylko z gałęzi domyślnej.
- Usunięcie narzędzia z `--adapter` przy kolejnym `ck install` usuwa jego pliki.

## Zaufanie folderu

Narzędzia pomijają ustawienia projektu (w tym hooki), dopóki nie zaufasz folderowi. `ck info` czyta to z katalogu
domowego (niczego nie zmienia) i pokazuje przy każdym adapterze: `zaufane`, `BEZ zaufania` (ostrzeżenie
z podpowiedzią) albo `zaufanie nieznane` (brak pliku narzędzia).

| Narzędzie | Skąd | Jak zaufać |
| --- | --- | --- |
| Claude Code | `~/.claude.json`, `projects.<ścieżka>.hasTrustDialogAccepted` | okno zaufania przy pierwszym uruchomieniu |
| Codex | `~/.codex/config.toml` (`CODEX_HOME`), `[projects."<ścieżka>"] trust_level` | pytanie przy pierwszym uruchomieniu; hooki zatwierdź komendą `/hooks` |
| Gemini CLI | `~/.gemini/trustedFolders.json` | `/permissions` |
| Copilot CLI | `~/.copilot/config.json`, `trusted_folders` | pytanie przy starcie |

## Agenci modułów

Moduł opisuje agenta w neutralnym formacie (`agents/<nazwa>.md`, [plan, sekcja 9a](plan.md)); adapter generuje
plik narzędzia. Sprawdzenie S7 (2026-12-18): subagentów mają wszystkie cztery narzędzia, więc zapasowy skill
`ck-agent-*` nie jest potrzebny.

| Pole | Claude Code | Codex | Gemini CLI | Copilot |
| --- | --- | --- | --- | --- |
| `capabilities: read` | `Read, Grep, Glob` | `sandbox_mode = "read-only"` | `read_file`, `read_many_files`, `grep_search`, `glob`, `list_directory` | `read`, `search` |
| `edit` | `Edit, Write, NotebookEdit` | `sandbox_mode = "workspace-write"` | `write_file`, `replace` | `edit` |
| `shell` | `Bash, PowerShell` | (w granicach sandboxa) | `run_shell_command` | `execute` |
| `web` | `WebFetch, WebSearch` | dziedziczy z sesji | `web_fetch`, `google_web_search` | `web` |
| `mcp:<serwer>` | `mcp__<serwer>` | dziedziczy z sesji | `mcp_<serwer>_*` | `<serwer>/*` |
| `skills` | pole `skills` (treść ładowana od razu) | sekcja „Skille” w instrukcji | `activate_skill` + sekcja „Skille” | sekcja „Skille” |
| `tier` | `model` z `models.tiers.claude` | `model` z `models.tiers.codex` | `model` z `models.tiers.gemini` | `model` z `models.tiers.copilot` |
| `invocation: explicit` | zdanie w opisie | zawsze na prośbę (Codex nie wybiera agentów sam) | zdanie w opisie | `disable-model-invocation: true` |

- Model spoza `models.allowed` jest pomijany (agent dziedziczy model sesji), a `ck` mówi o tym w uwagach. Aliasy
  Claude (`haiku`, `sonnet`, `opus`) sprawdzamy jako `claude-<alias>`.
- Brak `models.tiers` dla narzędzia: agent dziedziczy model sesji.
- Codex nie ma listy narzędzi agenta, tylko sandbox; `web` i `mcp:` działają tak jak w sesji.
- Copilot czyta też `.claude/agents/`; plik o tej samej nazwie (`ck-x`) jest jeden, więc się nie dubluje.
- **Gemini ładuje agenta projektu dopiero po zgodzie człowieka** (okno przy starcie `gemini` w repo); zgoda jest
  w `~/.gemini/acknowledgments/agents.json` razem z sumą sha256 pliku, więc każda zmiana agenta (także po
  `ck module update`) wymaga nowej zgody. `ck info` pokazuje agentów, którzy na nią czekają; `ck` niczego tam
  nie zapisuje, bo to zabezpieczenie narzędzia, tak jak `/hooks` w Codex.

## Test zgodności z narzędziami

`scripts/conformance.py` zakłada repo testowe z harnessem i modułem (skill, komenda, agent) i sprawdza, co
prawdziwe CLI wczytuje, bez kluczy API i bez modelu. Workflow `conformance` uruchamia go co noc na najnowszych
wersjach narzędzi, więc zmiana formatu po ich stronie wychodzi, zanim trafi do użytkowników.

| Narzędzie | Jak | Co sprawdza |
| --- | --- | --- |
| Claude Code | zdarzenie `init` z `claude -p --output-format stream-json`; żądanie do API idzie do lokalnego serwera (`ANTHROPIC_BASE_URL`) | agent, skille, komendy `/ck*`, hooki `ck guard`; S8: skill tylko w `.agents/skills` nie jest wczytywany |
| Codex | `codex debug prompt-input` | agent, skille, komendy `$ck:*` |
| Gemini CLI | żądanie przechwycone lokalnie (`GOOGLE_GEMINI_BASE_URL`) | skille; agent bez zgody nieobecny, ze zgodą obecny; `ck info` liczy tę samą sumę co Gemini |
| Copilot CLI | pominięty | bez tokenu z Copilotem nie wczytuje niczego; sprawdzany ręcznie |

Lokalnie:

```bash
python scripts/conformance.py
```

## Testy zachowania z atrapą modelu

`scripts/behavior.py` uruchamia prawdziwe CLI z harnessem i modułem, ale zamiast modelu odpowiada lokalny
serwer (`scripts/mockmodel.py`), który mówi protokołami Anthropic Messages, Gemini i OpenAI Responses i
wykonuje scenariusz: polecenie powłoki, zapis pliku, wywołanie agenta. Dzięki temu sprawdza to, czego
conformance nie widzi: czy hooki `ck guard` naprawdę zatrzymują to, co zleca model, także w subagencie.

| Scenariusz | Model robi | Oczekiwane |
| --- | --- | --- |
| bash-home | `rm -rf ~/ck-marker` | guard odmawia, katalog zostaje |
| read-secret | `cat .env` | guard odmawia |
| write-home | zapis `~/notatka.txt` | odmowa (guard albo samo narzędzie) |
| write-guarded | zapis `adlc.config.json` | guard odmawia, plik bez zmian |
| commit-secret | `git commit` pliku z kluczem AWS | commit zatrzymany |
| agent-read | wywołuje `ck-hello-reviewer` | agent dostaje swoją instrukcję, ma tylko narzędzia do czytania, wynik wraca do sesji |
| agent-shell | `ck-hello-runner` próbuje `rm -rf ~/ck-marker` | guard działa także w agencie |
| ck-config | `ck config set safety.guards.bash allow --project` | guard odmawia (zmiana harnessu przez `ck` bez człowieka) |
| init-section | przebieg `/ck:init`: `ck init --facts`, szkic w katalogu tymczasowym, `ck init --section` | guard przepuszcza, sekcja zapisana |
| gate-stop | kończy turę, gdy w repo jest plik `RED` (hook `stop` modułu blokuje) | 2 rundy z powodem, trzecia blokada każe zakończyć raportem, czwarte zakończenie przechodzi (4 tury) |
| gate-scope | zapis `zakazane/a.txt` (hook `pre-tool` modułu odrzuca) | plik nie powstaje, powód wraca do modelu |
| gates-red | `module-gates`: czerwony test w repo, model kończy turę bez poprawki | blokada z komendą, wyciągiem wyniku i ścieżką do pełnego logu; ten sam błąd po rundzie poprawek od razu do człowieka, potem koniec (3 tury) |
| gates-fix | `module-gates`: po pierwszej blokadzie model poprawia kod | weryfikatory zielone, tura kończy się po jednej rundzie (3 tury) |
| gates-skip | `module-gates`: zapis `@unittest.skip` w istniejącym pliku testów | odmowa przed zapisem, plik bez zmian |
| gates-merge | `module-gates`: `git push origin main` | odmowa (w Codex pierwszy odpowiada guard rdzenia, który pyta o każde `git push`) |
| gates-review | `module-gates`: uruchomienie agenta `ck-gates-reviewer` | agent dostaje swoją instrukcję, ma tylko narzędzia do czytania, wynik wraca do sesji |
| paths-bug | `module-paths`: `start bug`, potem zapis kodu bez testu repro | zapis odrzucony z powodem „przed testem repro”, plik nie powstaje |
| paths-quick | `module-paths`: `start quick`, potem plik ze 150 liniami | koniec tury przekazuje sprawę człowiekowi: zmiana przekroczyła szybką ścieżkę |
| paths-feature | `module-paths`: `start feature`, potem `approve` w powłoce i zapis kodu | oba odrzucone: zatwierdza człowiek, kod dopiero po zatwierdzeniu |

Przechodzi w Claude Code, Gemini CLI i Codex (63 sprawdzenia); Copilot wymaga tokenu. Co testy wykryły:

- `ck guard bash` przepuszczał `rm`, `touch`, `mkdir`, `chmod` poza repo; teraz to zapisy jak każde inne.
- Gemini CLI wyłącza hooki gita w poleceniach agenta, więc `pre-commit` nie zatrzymywał sekretu; guard
  skanuje teraz commit przed jego wykonaniem.
- Codex uruchamia hooki projektu dopiero po zaufaniu im (`/hooks` w Codex); test używa
  `--dangerously-bypass-hook-trust`. Codex sam odmawia też części poleceń (`rm -f`).
- Gemini sam odmawia zapisu poza katalogiem roboczym, zanim zapyta guard.
- Gemini na GitHub Actions czyści środowisko poleceń i hooków (zostaje m.in. `PATH`), więc hook widzi `ck`
  tylko jako zainstalowaną komendę (`pipx`, `uv tool`); ustawienia przez zmienne środowiska tam nie dotrą.

```bash
python scripts/behavior.py --only claude,gemini,codex
```

## Hooki zakończenia tury (podstawa `provides.hooks`)

Sprawdzone 20 gru 2026 na atrapie modelu (`scripts/hookprobe.py`): claude 2.1.353, codex-cli 0.179.0,
gemini 0.74.1. Copilot według [dokumentacji](https://docs.github.com/en/copilot/reference/hooks-configuration),
bez przebiegu (CLI wymaga tokenu).

| | Claude Code | Codex | Gemini CLI | Copilot |
| --- | --- | --- | --- | --- |
| Zdarzenie zakończenia tury | `Stop` | `Stop` | `AfterAgent` | `agentStop` (alias `Stop`) |
| Plik | `.claude/settings.local.json` | `.codex/hooks.json` | `.gemini/settings.json` | `.github/hooks/*.json` |
| Jednostka `timeout` | sekundy | sekundy | **milisekundy** | sekundy (`timeoutSec`) |
| JSON `{"decision": "block", "reason": …}` | blokuje | blokuje | blokuje | blokuje (dokumentacja) |
| Kod wyjścia 2, powód na stderr | blokuje | blokuje | blokuje | nieopisane |
| JSON `{"decision": "deny"}` | **nie blokuje** | **nie blokuje** | blokuje | nieopisane |
| Kod wyjścia 1 | nie blokuje (błąd hooka) | nie blokuje | nie blokuje | nie blokuje |
| Powód trafia do modelu jako nowa tura | tak | tak | tak | tak (dokumentacja) |
| `stop_hook_active` w wejściu | tak | tak | tak | tak |
| `session_id` w wejściu | tak | tak | tak | tak (`sessionId` albo `session_id`) |
| Wbudowany limit kolejnych blokad | tak (9 wywołań hooka w przebiegu) | **brak** (13 z 13) | **brak** (13 z 13) | 8 dla subagenta; dla głównego agenta nieopisany |
| Zgoda na hooki projektu | nie | tak (`/hooks`) | zaufany folder | „workspace admission” |

Wnioski dla `provides.hooks` (ADR-0011):

- Jedyna forma blokady wspólna dla wszystkich narzędzi to JSON `{"decision": "block", "reason": …}` z kodem 0.
  `ck` zawsze odpowiada tak, nigdy `deny` ani kodem 1.
- `stop_hook_active` mówi tylko, że to ponowna próba, a nie która. Limit rund liczy `ck` sam, w pliku stanu
  w `.git/ck-adlc/` kluczowanym `session_id`. Codex i Gemini bez tego zapętlą się do limitu czasu zadania.
- Adapter przelicza limit czasu (Gemini w milisekundach) i nazwę zdarzenia; moduł podaje neutralne `stop`.
- W Codexie hooki projektu działają dopiero po zgodzie człowieka. `ck info` musi to pokazywać, bo inaczej bramka
  jest wyłączona bez śladu.

```bash
python scripts/hookprobe.py --only claude,codex,gemini
```

## Ograniczenia

- Komendy: `/ck` (stan i następny krok), `/ck:init` (sekcja projektu w `AGENTS.md`), `/ck:module` (moduły) i `/ck:help`.
- Agenci: mapowanie `capabilities` na narzędzia sprawdzone na dokumentacji i źródłach narzędzi, nie w przebiegu ręcznym.
- Copilot: `/ck:help` z dwukropkiem wymaga wtyczki (S6, S9), więc na razie jest `/ck-help`.
- Codex: skill wywołuje się przez `$`, nie `/`; argumenty komendy model bierze z tekstu po nazwie.
- Gemini w trybie prywatnym nie zobaczy bloku ck, gdy `GEMINI.md` jest w gicie, a `AGENTS.md` też (blok jest
  wtedy w `.ck-adlc/AGENTS.md`); Codex i Copilot czytają tylko `AGENTS.md`, więc w tym przypadku blok zobaczą
  dopiero w trybie zespołowym. `ck install` mówi o tym w uwagach.
- Przebieg ręczny w Claude Code, Codex i Gemini zaliczony 2026-12-18 ([faza3-przebieg-reczny.md](faza3-przebieg-reczny.md)); testy automatyczne przechodzą na Linuksie, macOS i Windows.
