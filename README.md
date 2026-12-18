# ck-adlc

Harness dla narzędzi agentowych: mały rdzeń, który każdy instaluje jedną komendą, i moduły dokładane według stylu pracy. Działa z Claude Code, Codex, Gemini i GitHub Copilot oraz na Linux, macOS i Windows.

Stan: **Faza 1** (instalacja i ustawienia). Działają `ck install`, `update`, `info`, `uninstall` i `config`. `ck module` (Faza 2) i `ck guard` (Faza 3) są zadeklarowane i zgłaszają "jeszcze niezaimplementowane"; pliki adapterów narzędzi przyjdą w Fazie 3.

## Instalacja

Linux, macOS:

```bash
curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.ps1 | iex
```

Skrypt instaluje `uv`, jeśli go nie ma (`uv` sam pobiera Pythona), a potem komendę `ck`. Inne źródło pakietu: zmienna `CK_SOURCE` albo argument skryptu.

Potem w repozytorium projektu:

```bash
ck install
```

`ck install` pyta o tryb (prywatnie albo dla zespołu) i podaje zalecenie; `--yes` przyjmuje zalecenie bez pytania, `--dry-run` pokazuje plan bez zapisu.

| Komenda | Co robi |
| --- | --- |
| `ck info` | stan instalacji, dryf plików, naruszenia ustawień; kod `1`, gdy jest coś do naprawy; w CI `--verify-org` i `--require-org` sprawdzają politykę organizacji w jej repo |
| `ck update` | odświeża pliki harnessu; ręcznie zmienione zostawia (`--force` nadpisuje po kopii), `--rollback` cofa |
| `ck config` | ustawienia z warstwą, z której pochodzą (rdzeń, organizacja, projekt, osoba); `ck config set <klucz> <wartość> [--project \| --me]`; opis: [docs/org-settings.md](docs/org-settings.md) |
| `ck uninstall` | usuwa harness; po nim `git status` jest taki jak przed instalacją (`--keep-config` zostawia ustawienia) |

## Dokumentacja

- [Plan rdzenia](docs/plan.md)
- [Ustawienia: warstwy, polityka organizacji, klucze](docs/org-settings.md)
- [Architektura (C4)](docs/architecture/README.md)
- [Decyzje (ADR)](docs/adr/)
- [Rejestr transferu z tf](docs/transfer-register.md)
- [Sprawdzenia adapterów](docs/research/adaptery/README.md)
- [Szkic modułów (odłożone)](docs/moduly-szkic.md)

## Rozwój

[CONTRIBUTING.md](CONTRIBUTING.md)
