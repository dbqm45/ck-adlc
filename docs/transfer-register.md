# Rejestr transferu z `tf`

Każdy element przenoszony z fabryki `tf` ma tu wpis przed przeniesieniem. Proces: [plan, sekcja 16](plan.md#16-rejestr-transferu-z-tf-rdzeń) i [szkic modułów, sekcja 8](moduly-szkic.md).

Wersja odniesienia: `tf` 25.48.0.

Status: `zaplanowane` → `w toku` (PR) → `przeniesione` (data, PR) albo `odrzucone` (powód).

| # | Element `tf` | Ścieżka w `tf` | Cel w ck-adlc | Faza | Założenia Claude Code do usunięcia | Status | PR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T1 | instalator, exclude, tryb prywatny i zespołowy | `core/factory/install.py`, `target_managed.py` | `ck install` | 1 | `.claude/`, `CLAUDE.local.md`, `settings.local.json` jako jedyny cel | przeniesione 18 gru 2026 (`src/ck/lifecycle.py`; bez `target_managed.py`, który dotyczy agentów zarządzanych, i bez trybu plugin) | |
| T2 | aktualizacja, backup, rollback, migracje | `core/factory/update.py`, `migrations.py` | `ck update` | 1 | | przeniesione 18 gru 2026 (`lifecycle.py` kopia i rollback, `migrations.py` pusty rejestr; bez autoaktualizacji i workflow CI) | |
| T3 | odinstalowanie | `core/factory/uninstall.py` | `ck uninstall` | 1 | | przeniesione 18 gru 2026 (`plan_uninstall`; od Fazy 3 także scalone ustawienia narzędzi, przywracane co do bajtu) | |
| T4 | diagnoza | `core/factory/check.py`, `hooks_status.py` | `ck info` | 1 | hooki tylko Claude | przeniesione 18 gru 2026 (`src/ck/info.py`: dryf, tryb, system, ustawienia, moduły wymagane, stan hooka `pre-commit`, zaufanie folderu w narzędziach, najnowsze wydanie) | |
| T5 | warstwy ustawień | `core/factory/packs.py`, `test_config_layers.py` | `ck config` | 1 | YAML → JSON; 6 warstw → 3 | przeniesione 18 gru 2026 (`src/ck/config.py`, `schema.json`, `tests/test_config.py`) | |
| T6 | format paczki | `pack.yaml`, `PUBLIC_API.md` | `ck-module.json` (wzór) | 2 | | przeniesione 18 gru 2026 (`src/ck/modules.py` `validate`, `docs/modules.md`; bez `PUBLIC_API.md`) | |
| T7 | audyt skilli | `core/factory/skill_audit.py`, `SKILL_SECURITY.md` | `ck module add` | 2 | nazwy narzędzi Claude w regułach | przeniesione 18 gru 2026 (`modules.audit`: wzorce high/medium bez poziomu provenance, rejestru werdyktów i `audit-ok`) | |
| T8 | widoczność skilli | `docs/inactive-skills.md`, `skill_visibility` | namespace | 2 | `disable-model-invocation` tylko tam, gdzie narzędzie wspiera | przeniesione 18 gru 2026 (`skills.nameOnlyPrefixes`: krótki stały opis w każdym narzędziu, bez `disable-model-invocation`) | |
| T9 | skan sekretów, guardy | `core/hooks/scan_secrets.py`, `guard_bash.py`, `guard_paths.py` | `ck guard` | 3 | format wejścia hooka Claude → cztery formaty (plan 10.1) | przeniesione 18 gru 2026 (`src/ck/secrets.py`, `guard.py`, `hooks.py`; skan linii dodanych w `pre-commit` zamiast PostToolUse; bez TDD, serwerów deweloperskich, izolacji i wyroczni zadań `tf`; podpięcie w narzędziach przez adaptery, `docs/adapters.md`) | |
| T10 | fakty o repo | `core/factory/facts.py`, `profile.py`, `repo_init.py` | `ck init --facts`, `/ck:init` | 4 | | przeniesione 18 gru 2026 (`src/ck/facts.py`: wykrywanie komend z `knowledge/project.py`, plus CI, styl commitów, struktura; bez pobierania dokumentacji, wzorców plików, stron standardów i profili kosztowych) | |
| T11 | `/tf`, `/tf-init` | `core/skills/tf`, `tf-init` | `/ck`, `/ck:init` | 4 | narzędzia Claude w krokach skilli | przeniesione 18 gru 2026 (`assets/commands/init.md`: kroki bez nazw narzędzi, zapis przez `ck init --section`; bez pytań do modelu w tle i odczytów MCP) | |
| T12 | bezpieczeństwo agenta, instrukcje | `core/skills/core-agent-security`, `core-agent-instructions` | blok w `AGENTS.md` | 3 | | przeniesione 18 gru 2026 (sekcja "Bezpieczeństwo" bloku: pochodzenie poleceń, przegląd przed uruchomieniem, sekrety, blokady, oznaki włamania, obce skille) | |
| T13 | wydania | `scripts/release.py`, `conventional.py`, `release_notes.py`, `check_commit_message.py`, `core-semver/scripts/semver.py`, `.githooks/commit-msg`, `tests/test_release.py` | `scripts/`, `.githooks/`, `tests/test_release.py` | 0 | brak; zmiany: wersja w `src/ck/__init__.py`, `CHANGELOG.md` w korzeniu, pierwsze wydanie bez tagu, bez poszerzania `requires.core` paczek | przeniesione 17 gru 2026 | |
| T14 | PyYAML (dołączony) | `core/factory/_vendor/yaml` | `src/ck/_vendor/yaml` (ADR-0005) | 0 | brak | przeniesione 17 gru 2026 | |
| T15 | przypadki brzegowe instalacji i przenośność | `tests/test_install_edges.py` (IE-1…IE-15), `test_install_update.py` (U-6, C-1…C-4), `test_uninstall.py` (UN-11), `test_windows_paths.py` | `tests/test_tf_edges.py` | 4 | bez rejestracji pluginu, launchera `tf.cmd` i źródeł paczek (nie dotyczą ck) | przeniesione 20 gru 2026 (pięć poprawek: rozpoznanie plików ck bez manifestu, adaptery zespołu w klonie, konflikt merge'a w JSON, uszkodzona ostatnia kopia, zabłąkany plik w katalogu kopii) | |
