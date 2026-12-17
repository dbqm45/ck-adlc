# ck-adlc

Harness dla narzędzi agentowych: mały rdzeń, który każdy instaluje jedną komendą, i moduły dokładane według stylu pracy. Działa z Claude Code, Codex, Gemini i GitHub Copilot oraz na Linux, macOS i Windows.

Stan: **Faza 0** (szkielet). Działają `ck --version` i `ck info`; pozostałe komendy są zadeklarowane i zgłaszają "jeszcze niezaimplementowane".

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

## Dokumentacja

- [Plan rdzenia](docs/plan.md)
- [Architektura (C4)](docs/architecture/README.md)
- [Decyzje (ADR)](docs/adr/)
- [Rejestr transferu z tf](docs/transfer-register.md)
- [Sprawdzenia adapterów](docs/research/adaptery/README.md)
- [Szkic modułów (odłożone)](docs/moduly-szkic.md)

## Rozwój

[CONTRIBUTING.md](CONTRIBUTING.md)
