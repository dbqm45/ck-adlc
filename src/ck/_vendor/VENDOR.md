# Dołączone biblioteki

Rdzeń nie ma zależności uruchomieniowych (ADR-0002). Formaty, których biblioteka standardowa Pythona 3.10 nie czyta, obsługują dołączone kopie czystego Pythona (ADR-0005). Nie wolno ich edytować; aktualizacja to podmiana całego katalogu i wpis poniżej.

| Biblioteka | Wersja | Licencja | Źródło | Do czego | Użycie |
| --- | --- | --- | --- | --- | --- |
| PyYAML | 6.0.3 | MIT (`yaml/LICENSE`) | kopia z `tf` `core/factory/_vendor/yaml` (bez rozszerzenia C) | frontmatter `SKILL.md` i plików agentów | tylko `yaml.safe_load` przez `ck.formats` |
| tomli | 2.2.1 | MIT (`tomli/LICENSE`) | sdist z PyPI, katalog `src/tomli` | odczyt konfiguracji Codex (`~/.codex/config.toml`) | tylko na Pythonie < 3.11; od 3.11 `tomllib` z biblioteki standardowej |

Importy wyłącznie przez `ck.formats`; reszta kodu nie importuje `ck._vendor` bezpośrednio.
