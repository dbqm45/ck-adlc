# Adaptery narzędzi

`ck install --adapter claude,codex,gemini,copilot` (domyślnie wykryte narzędzia) tłumaczy neutralne źródła
harnessu na pliki, które czyta każde narzędzie. Logika zostaje w `ck`: adapter tylko wskazuje blok w `AGENTS.md`,
skille `.agents/skills/ck-*`, komendy i `ck guard`. Decyzja: [ADR-0007](adr/0007-adaptery-pliki-lokalne.md).

## Co powstaje

| Co | Claude Code | Codex | Gemini CLI | Copilot |
| --- | --- | --- | --- | --- |
| instrukcje | `CLAUDE.md` z `@AGENTS.md` (blok ck) | `AGENTS.md` | `context.fileName` w `.gemini/settings.json` | `AGENTS.md` |
| skille | kopia w `.claude/skills/` | `.agents/skills/` | `.agents/skills/` | `.agents/skills/` |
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

## Ograniczenia

- Komendy na razie: `/ck` (stan i następny krok) i `/ck:help`. `/ck:init` i `/ck:module` przyjdą w Fazie 4.
- Brak agentów (person) w plikach narzędzi: format jest opisany, generowanie czeka na sprawdzenie S7.
- Copilot: `/ck:help` z dwukropkiem wymaga wtyczki (S6, S9), więc na razie jest `/ck-help`.
- Codex: skill wywołuje się przez `$`, nie `/`; argumenty komendy model bierze z tekstu po nazwie.
- Gemini w trybie prywatnym nie zobaczy bloku ck, gdy `GEMINI.md` jest w gicie, a `AGENTS.md` też (blok jest
  wtedy w `.ck-adlc/AGENTS.md`); Codex i Copilot czytają tylko `AGENTS.md`, więc w tym przypadku blok zobaczą
  dopiero w trybie zespołowym. `ck install` mówi o tym w uwagach.
- Przebieg ręczny w każdym narzędziu (kryterium Fazy 3) jeszcze nie był robiony; testy automatyczne przechodzą na Linuksie, macOS i Windows.
