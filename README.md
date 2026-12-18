# ck-adlc

Harness dla narzędzi agentowych: mały rdzeń, który każdy instaluje jedną komendą, i moduły dokładane według stylu pracy. Działa z Claude Code, Codex, Gemini i GitHub Copilot oraz na Linux, macOS i Windows.

Stan: **Faza 1** (instalacja i ustawienia) i **Faza 3** (bezpieczeństwo rdzenia i adaptery, przebieg ręczny zaliczony). Działają `ck install`, `update`, `info`, `uninstall`, `config` i `guard` (skan sekretów w `pre-commit`, guardy poleceń i ścieżek), a adaptery Claude Code, Codex, Gemini i Copilot dają komendy `/ck`, `/ck:init`, `/ck:module` i `/ck:help`, skille i podpięte guardy ([docs/adapters.md](docs/adapters.md)). Faza 2 w toku: `ck module add|remove|update|list|check` instaluje moduły z repo git z przypięciem w `adlc.lock.json` ([docs/modules.md](docs/modules.md)); moduły dają też agentów (subagenci w Claude Code, Codex, Gemini i Copilot).

## Instalacja

Linux, macOS:

```bash
curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.ps1 | iex
```

Skrypt instaluje `uv`, jeśli go nie ma (`uv` sam pobiera Pythona), a potem komendę `ck` z najnowszego wydania (tag `vX.Y.Z`; [CHANGELOG](CHANGELOG.md)). Inne źródło pakietu: zmienna `CK_SOURCE` albo argument skryptu, np. `CK_SOURCE=git+https://github.com/dbqm45/ck-adlc@v0.1.0`.

Potem w repozytorium projektu:

```bash
ck install
```

`ck install` pyta o tryb (prywatnie albo dla zespołu) i podaje zalecenie; `--yes` przyjmuje zalecenie bez pytania, `--dry-run` pokazuje plan bez zapisu.

| Komenda | Co robi |
| --- | --- |
| `ck info` | wersja i najnowsze wydanie (raz na dobę; `--offline` bez sieci), stan instalacji, dryf plików, naruszenia ustawień; kod `1`, gdy jest coś do naprawy; w CI `--verify-org` i `--require-org` sprawdzają politykę organizacji w jej repo |
| `ck update` | odświeża pliki harnessu; ręcznie zmienione zostawia (`--force` nadpisuje po kopii), `--rollback` cofa; `--self` najpierw instaluje najnowsze wydanie `ck` |
| `ck config` | ustawienia z warstwą, z której pochodzą (rdzeń, organizacja, projekt, osoba); `ck config set <klucz> <wartość> [--project \| --me]`; opis: [docs/org-settings.md](docs/org-settings.md) |
| `ck module` | moduły: `available` (katalog), `add <źródło>`, `remove`, `update`, `list`, `check`; opis: [docs/modules.md](docs/modules.md) |
| `ck guard` | `secrets --staged` (hook `pre-commit`, instalowany przez `ck install`), `secrets --since <ref>` (CI); `bash` i `paths` dla hooków narzędzi agentowych; opis: [docs/security.md](docs/security.md) |
| `ck init` | fakty o repo dla `/ck:init` (stos, komendy, CI, styl commitów, struktura; tylko odczyt); `--section PLIK` zapisuje sekcję projektu w `AGENTS.md` i pokazuje różnice |
| `ck uninstall` | usuwa harness; po nim `git status` jest taki jak przed instalacją (`--keep-config` zostawia ustawienia) |

## Dokumentacja

- [Instalacja w 5 minut](docs/instalacja.md)
- [Plan rdzenia](docs/plan.md)
- [Ustawienia: warstwy, polityka organizacji, klucze](docs/org-settings.md)
- [Bezpieczeństwo: skan sekretów, guardy](docs/security.md)
- [Architektura (C4)](docs/architecture/README.md)
- [Decyzje (ADR)](docs/adr/)
- [Rejestr transferu z tf](docs/transfer-register.md)
- [Adaptery narzędzi](docs/adapters.md)
- [Moduły](docs/modules.md)
- [Sprawdzenia adapterów](docs/research/adaptery/README.md)
- [Szkic modułów (odłożone)](docs/moduly-szkic.md)

## Repozytoria

| Repo | Co | Docelowo |
| --- | --- | --- |
| [dbqm45/ck-adlc](https://github.com/dbqm45/ck-adlc) | rdzeń (`ck`) | `<org>/ck-adlc` |
| [dbqm45/ck-adlc-modules](https://github.com/dbqm45/ck-adlc-modules) | wspólne repo modułów, tagi `module-<nazwa>/vX.Y.Z` (ADR-0008) | `<org>/ck-adlc-modules` |
| [dbqm45/ck-adlc-policy](https://github.com/dbqm45/ck-adlc-policy) | polityka organizacji `org.json`, tagi `v1`, … (ADR-0006) | `<org>/ck-adlc-policy` |

## Rozwój

[CONTRIBUTING.md](CONTRIBUTING.md)
