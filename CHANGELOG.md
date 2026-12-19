# Changelog

All notable changes to ck-adlc. Format: Keep a Changelog; versions: SemVer.

## [0.2.0] — 2026-12-19
### Added
- **update:** `ck info` pokazuje najnowsze wydanie (raz na dobę; `--offline` bez sieci) i ostrzega, gdy jest nowsze
### Fixed
- **update:** `ck update --self` instaluje najnowszy tag; `uv tool upgrade` nie przesuwał instalacji przypiętej do tagu. Z 0.1.0 przejdź na 0.2.0 skryptem instalacyjnym (raz), dalej wystarczy `ck update --self`

## [0.1.0] — 2026-12-18
### Added
- **install:** skrypty startowe instalują najnowsze wydanie zamiast gałęzi głównej
- **org:** tag głównej wersji polityki (`@v1`) jest ruchomy; `ck info --verify-org` zgłasza nowszą wersję jako ostrzeżenie
- **module:** `/ck:module`, katalog modułów (`modules.catalog`, `ck module available`); komendy `ck` zmieniające harness wymagają zgody człowieka także z poziomu agenta
- **init:** `ck init --facts` i `/ck:init` z sekcją projektu w `AGENTS.md`
- **skills:** `skills.nameOnlyPrefixes` skraca opisy wybranych skilli
- **module:** agenci modułów w Claude Code, Codex, Gemini i Copilot
- **module:** ck module add|remove|update|list|check
- adaptery Claude Code, Codex, Gemini i Copilot
- bezpieczeństwo rdzenia (skan sekretów w pre-commit, ck guard)
- ochrona polityki organizacji z innego repo
- polityka organizacji z innego repo (extends github:…@wersja)
- warstwa organizacji w ustawieniach (extends, krok 1)
- ck install, update, info, uninstall i config (Faza 1)
- szkielet rdzenia w Pythonie (ck --version, ck info), CI na trzech systemach
### Fixed
- **guard:** `rm`, `touch`, `mkdir`, `chmod` i podobne poza repo traktowane jak zapis; skan sekretów przed `git commit` (Gemini CLI wyłącza hooki gita); sam odczyt `core.hooksPath` przechodzi
- guard rozpoznaje ścieżki Windows z ukośnikiem wstecznym
- poprawki z przeglądu Fazy 1 i utwardzenie cyklu życia
