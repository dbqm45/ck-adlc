---
name: ck-harness
description: Użyj, gdy pytanie dotyczy samego harnessu ck-adlc w tym repo — co jest zainstalowane, w jakim trybie, jak sprawdzić stan, zaktualizować harness albo zmienić ustawienia (ck info, ck update, ck config).
---

# Harness ck-adlc

ck-adlc to rdzeń harnessu: te same skille, instrukcje i ustawienia w Claude Code, Codex, Gemini i Copilocie.

## Stan

Uruchom `ck info` (albo `ck info --json`) i streść wynik: wersja, tryb (prywatny albo zespołowy), system, adaptery,
pliki zmienione ręcznie, naruszenia ustawień. Kod wyjścia `1` znaczy, że jest coś do naprawy; wynik mówi co.

## Ustawienia

- `ck config` pokazuje każdy klucz z wartością końcową i warstwą, z której pochodzi (rdzeń, projekt, osoba).
- `ck config set <klucz> <wartość>` zapisuje u osoby; `--project` w `adlc.config.json`, `--me` tylko dla tego repo.
- Klucze `locked` (projekt) i `fixed` (rdzeń) są odrzucane z wyjaśnieniem; nie obchodź tego edycją plików.

## Czego nie robisz

- `ck install`, `ck update` i `ck uninstall` uruchamia człowiek w terminalu. Zaproponuj komendę, nie uruchamiaj jej
  sam: zmienia pliki narzędzi agentowych, a część narzędzi trzyma te katalogi w piaskownicy tylko do odczytu.
- Nie edytujesz plików z `.ck-adlc/`, bloku `ck-adlc` w `AGENTS.md` ani skilli `ck-*`: `ck update` je nadpisze.
