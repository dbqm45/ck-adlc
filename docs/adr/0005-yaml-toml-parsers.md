# ADR-0005: Parsery YAML i TOML dla Pythona 3.10

Stan: przyjęte, 17 gru 2026.

## Kontekst

Rdzeń nie ma zależności uruchomieniowych (ADR-0002), ale musi czytać dwa formaty, których biblioteka standardowa Pythona 3.10 nie obsługuje:

- frontmatter YAML w `SKILL.md` i w plikach agentów (nazwa, opis, `disable-model-invocation`, zagnieżdżone `metadata`): audyt i widoczność skilli;
- TOML konfiguracji użytkownika Codex (`~/.codex/config.toml`: zaufanie projektu, zgody na hooki) dla `ck info`.

Rozważane: (a) własne małe parsery, (b) dołączone kopie bibliotek czystego Pythona, (c) zależności z PyPI, (d) Python 3.11+ (`tomllib`).

## Decyzja

(b): dołączone kopie w `src/ck/_vendor/`, bez edycji, z licencjami i wpisem w `VENDOR.md`:

- **PyYAML 6.0.3** (MIT), ta sama kopia co w `tf`, bez rozszerzenia C; używany wyłącznie przez `safe_load`.
- **tomli 2.2.1** (MIT), czysty Python; używany tylko na Pythonie < 3.11, od 3.11 `tomllib` (to ten sam kod w bibliotece standardowej).

Jedynym miejscem importu jest `ck.formats` (`split_frontmatter`, `load_yaml`, `load_toml`, `FormatError`).

## Konsekwencje

- Frontmatter skilli pisanych przez ludzi i inne narzędzia (wielolinijkowe opisy, listy, zagnieżdżenia) jest czytany poprawnie; własny parser by tu zawodził.
- Brak zależności do instalowania i brak problemów z kompilacją na Windows.
- ok. 260 KB kodu cudzego w repo; aktualizacja to podmiana katalogu (sprawdzana przez testy `tests/test_formats.py`).
- `safe_load` nie tworzy obiektów Pythona z YAML (test na `!!python/object`).
- (a) odrzucone: ryzyko błędów na nietypowym YAML; (c) odrzucone: łamie ADR-0002; (d) odrzucone: R2 (Python 3.10).
