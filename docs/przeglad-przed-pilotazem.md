# Przegląd przed pilotażem (2026-12-20)

Cztery niezależne przeglądy kodu (guard i sekrety; cykl życia; ustawienia, polityka i moduły; CLI, adaptery i
szablony) plus przejście ścieżki uczestnika pilotażu od zera. Każde znalezisko odtworzone; najważniejsze sprawdzone
drugi raz niezależnie. Stan wersji: 0.2.0.

**Stan: A i B poprawione** (każde z testem regresji w `tests/test_prepilot.py`; wydanie 0.3.0). C zostaje na
po pilotażu. Commity: `fix(lifecycle)` ×2 (A1–A5, B8), `fix(config)` (A6–A8), `fix(guard)` (A9–A11, B1–B4, B9),
`fix(init)` (B5–B7).

Ścieżka uczestnika (skrypt startowy → `ck install` → `ck info` → `ck init` → commit z kluczem AWS) działa:
instalacja 6 s, commit z sekretem zatrzymany.

## A. Przed pilotażem: utrata danych i luki, na które pilotaż realnie trafi

| # | Obszar | Problem | Gdzie |
| --- | --- | --- | --- |
| A1 | moduły | Nazwy plików modułu z gita nie są sprawdzane: `..`, ścieżka bezwzględna albo `\` zapisują i usuwają pliki poza repo; zapis idzie też przez istniejące symlinki w repo | `modules.py` fetch_remote, cache_get; `lifecycle.py` execute; `fsutil.write_bytes` |
| A2 | cykl życia | `ck install --force` na własnym nieśledzonym pliku, potem `ck uninstall`: plik znika bez kopii | `lifecycle.py` plan, `_purge` |
| A3 | cykl życia | `ck uninstall` usuwa pliki śledzone przez git (przejęte, bo identyczne albo po `--force`) | `lifecycle.py` plan, uninstall |
| A4 | cykl życia | Symlink `CLAUDE.md -> AGENTS.md` zamieniany w zwykły plik (zostaje po `uninstall`) | `fsutil.write_bytes` |
| A5 | cykl życia | Worktree: wspólne `info/exclude` i `hooks/`; instalacja w jednym worktree odsłania pliki drugiego, `uninstall` zabiera hook wszystkim; to samo przy globalnym `core.hooksPath` | `lifecycle._plan_exclude`, `repo.exclude_path`, `hooks.py` |
| A6 | ustawienia | Gdy polityki organizacji nie da się wczytać (brak kopii w pamięci, zmienione `extends` w tym samym repo, uszkodzony `me.json`), guard luzuje się do domyślnych albo `allow` projektu | `config.py` load, `guard.py` |
| A7 | ustawienia | Część klucza-obiektu z `enforced`/`locked` znika, gdy wyżej podać napis albo `null` zamiast obiektu | `config.py` merge obiektów |
| A8 | ustawienia | Uszkodzony `adlc.lock.json` po cichu ignorowany: sprawdzenie odłączenia polityki pominięte, `ck info` milczy | `config.py`, `info.py` |
| A9 | adaptery | Wbudowane wyszukiwanie (Claude `Grep`/`Glob`, Gemini `grep_search`/`glob`, Copilot `grep`/`glob`) nie trafia do `ck guard paths`: agent czyta `.env` przez Grep | `adapters.py` matchery |
| A10 | sekrety | Skan nie łapie najczęstszych formatów: `DB_PASSWORD=...`, `AWS_SECRET_ACCESS_KEY=...` bez cudzysłowu, YAML `password:`, `.properties`, `glpat-`, webhook Slack, `AccountKey=`, `postgres://u:p@h` | `secrets.py` RULES |
| A11 | guard | Naturalne zapisy poza repo przechodzą: `$HOME/...`, `${HOME}`, `cd .. && ...`, `pushd ~`; ścieżki chronione porównywane z wielkością liter (`.Claude/`, `.GIT/hooks` na macOS i Windows); `git commit -nm`, `--no-veri`, `git push -fu` | `guard.py` |

## B. Przed pilotażem: fałszywe alarmy i złe podpowiedzi, które zniechęcą uczestników

| # | Obszar | Problem |
| --- | --- | --- |
| B1 | guard | Wzorzec plików z sekretami bez kotwicy i na pełnej ścieżce: odmowa dla `CredentialsProvider.java`, `credentials.ts`, `en.keys.json`, `*.keymap.ts`, całego repo w katalogu `credentials-api/` |
| B2 | guard | `cp .env.example .env`, `node --env-file=.env` zawsze odmowa, bez możliwości złagodzenia |
| B3 | guard | Skan przy `git commit` obejmuje nieśledzone pliki spoza commita |
| B4 | guard | `git branch -d` (bezpieczne) pyta jak `-D`; `sudo`/`kubectl` w treści komunikatu commita albo `grep` pytają |
| B5 | `ck init` | Niepoprawny UTF-8 w `AGENTS.md` psuje polskie znaki bez ostrzeżenia; plik sekcji nie w UTF-8 to traceback; `--section -` czyta stdin w kodowaniu systemu (Windows) |
| B6 | `ck init --facts` | `package.json` z BOM nierozpoznany; `packageManager: pnpm@…` daje `npm`; Nx bez `scripts`, Gradle tylko z `settings.gradle.kts`, `go.work`, `.sln` w `src/` nierozpoznane; zależności Pythona po podciągu (`mypy-boto3-s3` → mypy); polskie nazwy katalogów jako `\305\272...` |
| B7 | `ck info` | Nieudane sprawdzenie wydania nie jest zapamiętywane: za firmowym proxy każde `ck info` czeka 5 s |
| B8 | cykl życia | `core.autocrlf=true` (Windows) w trybie zespołowym daje fałszywy konflikt; bez gita w `PATH` tryb prywatny zmienia pliki śledzone, a w worktree kończy się tracebackiem |
| B9 | guard (Windows) | `Remove-Item`, `New-Item`, `Copy-Item`, `del /s`, `rd /s`, `curl -o`, `wget -O`, `tar -C`, `unzip -d` nie są celami zapisu |

## C. Po pilotażu (znane, mniej pilne)

Stan: poprawione 20 gru 2026 (wydanie 0.3.2), z testami w `tests/test_review_c.py`. Rollback zostawia pliki zmienione po aktualizacji (`--force` przywraca i je), a `ck info` rozpoznaje `AGENTS.md` zespołu po `git pull` w trybie prywatnym.

- Guard: zapisy w `bash -c "…"`, `eval`, `python -c` i drobne obejścia czytania sekretów (`. .env`, `git show HEAD:.env`, `vim .env`). Zgodnie z [security.md](security.md#3-czego-rdzeń-nie-zabezpiecza) wzorce są heurystyką, nie piaskownicą.
- `ck update --rollback` nadpisuje zmiany zrobione po aktualizacji; w trybie prywatnym `git pull` nadpisuje utworzony przez ck `AGENTS.md` (opisać w dokumentacji).
- Drobne: brak końcowego `\n` w `info/exclude` po `uninstall`; `git_host()` dla `CK_GIT_BASE=file://`; mylący komunikat dla kluczy z kropką w polityce; literówki w `locked`; uszkodzona kopia modułu w pamięci nie jest naprawiana; zła podpowiedź dla modułu wymaganego bez przypięcia; `ck init`/`ck config` z `--json` bez obiektu błędu; zaufanie Claude przy `CLAUDE_CONFIG_DIR`.

## Sprawdzone i w porządku

Wszystkie generowane pliki narzędzi parsują się, a prawdziwy Claude Code wczytuje `/ck*` i skill. Uszkodzone wejście
guarda daje odmowę. Duże polecenia kończą się w <0,4 s. W 21 prawdziwych lockfile'ach nie ma fałszywych alarmów.
Działają: pełny cykl prywatny z istniejącymi plikami ustawień, CRLF i BOM w `AGENTS.md`, submoduły i ścieżki ze
spacjami i polskimi znakami, repo bez commitów. Blokady `enforced`/`locked` dla wartości prostych i list, `modules.sources`,
weryfikacja sum polityki i modułów z locka oraz czyste błędy dla złych manifestów też działają.
