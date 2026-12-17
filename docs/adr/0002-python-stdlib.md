# ADR-0002: Python 3.10+, tylko biblioteka standardowa

Stan: przyjęte, 17 gru 2026.

## Kontekst

Kit `ck-adlc` był napisany w TypeScript, fabryka `tf` w Pythonie (biblioteka standardowa). Elementy rdzenia mają pochodzić z `tf` przez kontrolowany transfer. Harness musi działać na Linux, macOS i Windows.

## Decyzja

Rdzeń w Pythonie 3.10+, bez zależności uruchomieniowych. Dystrybucja przez `uv tool install` (skrypty `install.sh` / `install.ps1` instalują `uv`, a `uv` pobiera Pythona). Rust tylko punktowo, po pomiarze, z gotowymi plikami binarnymi dla trzech systemów i wersją zapasową w Pythonie. Kit TS zostaje źródłem wymagań i testów akceptacyjnych, nie kodu.

## Konsekwencje

- Przeniesienie z `tf` to kopia kodu z testami, nie przepisywanie.
- Formaty czytane przez rdzeń, a nieobsługiwane przez bibliotekę standardową 3.10 (frontmatter YAML w `SKILL.md`, TOML konfiguracji Codex), wymagają dołączonego parsera; decyzja w osobnym ADR w Fazie 0/1.
- CI testuje Python 3.10 i najnowszy na trzech systemach.
