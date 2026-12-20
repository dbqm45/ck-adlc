# Bezpieczeństwo rdzenia ck-adlc

Rdzeń ma trzy zabezpieczenia, które działają niezależnie od narzędzia agentowego i modelu:

1. **Skan sekretów w `pre-commit`**: commit z kluczem, tokenem albo hasłem w kodzie zostaje zatrzymany, kto by go nie robił (człowiek czy agent, w dowolnym narzędziu).
2. **Guardy hooków narzędzi** (`ck guard bash`, `ck guard paths`): przed wykonaniem polecenia powłoki albo zapisu pliku przez agenta.
3. **Zasady w bloku `AGENTS.md`**: czego agent nie robi bez zgody człowieka (sekcja "Bezpieczeństwo" bloku).

Rdzeń nie używa AI: to zwykłe, deterministyczne sprawdzenia w Pythonie, bez sieci i bez kluczy API.

## 1. Skan sekretów

### Jak działa

`ck install` instaluje hook gita `pre-commit`, który woła `ck guard secrets --staged`. Skanowane są tylko **linie dodane w commicie**: stare linie w repo nie blokują pracy. Wynik nie zawiera samego sekretu, tylko miejsce, rodzaj i odcisk:

```
✗ prawdopodobne sekrety w commicie (commit zatrzymany):
  src/app.py:2: klucz AWS (sha256:3f9a0c1d2e4b5a67)
Usuń sekret i czytaj wartość ze zmiennej środowiskowej. Prawdziwy sekret, który trafił do pliku, trzeba unieważnić i wygenerować nowy (rotacja).
Fałszywe trafienie: dopisz odcisk albo ścieżkę do safety.secretAllow w adlc.config.json (np. "sha256:3f9a0c1d2e4b5a67") i przekaż zmianę do review.
```

Rozpoznawane: klucze AWS, klucze prywatne (PEM, OpenSSH, PGP), tokeny GitHub, GitLab, Slack (także webhooki), npm, PyPI, klucze API Anthropic, OpenAI, Google, Stripe (live), klucze Azure Storage (`AccountKey=`), JWT, hasła w adresach URL (`postgres://u:hasło@host`; poza `localhost`) oraz hasła i sekrety przypisane w kodzie i konfiguracji: `password = "…"`, ale też `DB_PASSWORD=…` i `AWS_SECRET_ACCESS_KEY=…` w `.env`, `password: …` w YAML, `spring.datasource.password=…` (wartość bez cudzysłowu: od 12 znaków, z literą i cyfrą). Sam plik `.env` (i `.env.local` itp.) w commicie to trafienie; wzory `.env.example`, `.env.sample`, `.env.template`, `.env.dist` przechodzą. Wartości wyglądające na przykład (`example`, `changeme`, `${VAR}`, `os.environ`, `process.env`) i klucze, które tylko nazywają sekret (`secretName`, `password_file`), są pomijane.

### Gdzie jest hook

Tam, gdzie git go uruchomi: `.git/hooks/pre-commit` albo katalog z `core.hooksPath` (husky, lefthook).

| Sytuacja | Co robi `ck install` |
| --- | --- |
| brak hooka | tworzy `pre-commit` ze skanem |
| hook w powłoce (`#!/bin/sh`, `bash`, bez `#!`) | dopisuje blok ck zaraz po linii `#!`, przed resztą skryptu; `ck uninstall` zdejmuje go bajt w bajt |
| hook w innym języku (Python, Node) | nie zmienia go; `ck info` mówi, co dopisać |
| hook śledzony w gicie (np. `.githooks/pre-commit`) | w trybie zespołowym dopisuje blok (do commita); w prywatnym nie zmienia pliku zespołu |

Gdy na maszynie nie ma komendy `ck`, hook tylko ostrzega i przepuszcza commit (ktoś z zespołu bez ck-adlc). `ck info` zgłasza problem (kod `1`), gdy hook nie wywołuje skanu, np. po przegenerowaniu hooków przez husky; `ck update` go przywraca.

### Wyjątki

Skanu nie da się wyłączyć (`safety.secretScan` jest stałe). Fałszywe trafienia dopisuje się do `safety.secretAllow` w `adlc.config.json` (projekt) albo w pliku polityki organizacji. Osoba nie dodaje wyjątków.

```json
{
  "safety": {
    "secretAllow": [
      "sha256:3f9a0c1d2e4b5a67",
      "tests/fixtures/**"
    ]
  }
}
```

- `sha256:…`: odcisk konkretnej wartości z komunikatu skanu (działa w każdym pliku);
- wzorzec ścieżki: wszystko w pasujących plikach (`tests/fixtures/**`, `docs/example.env.md`).

Wyjątek to zmiana `adlc.config.json`, więc przechodzi przez review (CODEOWNERS, [org-settings.md](org-settings.md#jak-wymusić-politykę-w-repo)).

### W CI

Hook można pominąć (`git commit --no-verify`), więc CI powinno skanować to samo:

```yaml
- name: skan sekretów
  run: ck guard secrets --since origin/${{ github.base_ref || 'main' }}
```

`--since <ref>` skanuje linie dodane od wspólnego przodka z `<ref>` do `HEAD`. `ck guard secrets <pliki>` skanuje wskazane pliki w całości. `--json` daje wynik do dalszej obróbki.

## 2. Guardy hooków narzędzi

`ck guard bash` i `ck guard paths` czytają JSON hooka ze standardowego wejścia. Rozpoznają formaty Claude Code, Codex (edycja jako `apply_patch`), Gemini CLI (ścieżki względne wobec `cwd`) i Copilot (`toolName`/`toolArgs`).

### Polecenia powłoki (`ck guard bash`)

| Kategoria | Przykłady | Decyzja |
| --- | --- | --- |
| niebezpieczne | `rm -rf /`, `~`, `.`, `.git`; `git push --force`; `curl … \| sh`, `irm … \| iex`, `base64 -d \| sh`; odczyt `.env`, kluczy, `~/.ssh`, `~/.aws`, także przez `. .env`, edytor (`vim .env`) i historię gita (`git show HEAD:.env`, `git log -p -- .env`) (`cp .env.example .env` i `node --env-file=.env` przechodzą); `printenv`; metadane chmury; `--no-verify` (też `-nm`, skróty `--no-veri`, `HUSKY=0`), zmiana `core.hooksPath` (sam odczyt, np. `git config --get core.hooksPath`, przechodzi), zmiana `.git/hooks`; `git config --global`; `chmod 777`; czyszczenie historii | zawsze odmowa |
| `git commit` | przed wykonaniem guard skanuje to, co commit obejmie: indeks; z `-a` także zmiany w plikach śledzonych; z `git add` w tym samym poleceniu także nowe pliki; znaleziony sekret = odmowa. Potrzebne, bo Gemini CLI wyłącza hooki gita w poleceniach agenta (`core.hooksPath` pusty), więc `pre-commit` tam nie działa | odmowa |
| zmiana harnessu przez `ck` | `ck install`, `ck update`, `ck uninstall`, `ck module add/remove/update`, `ck config set/unset` (bez `--dry-run`) | zawsze pytanie człowieka, bez człowieka odmowa; `safety.guards.bash` tego nie zmienia (to ta sama zmiana co zapis `adlc.config.json` albo `.ck-adlc/`) |
| ryzykowne (słowa w treści napisów, np. w komunikacie commita, się nie liczą) | `sudo`, `git push`, `git reset --hard`, `git clean -f`, usuwanie gałęzi, publikacja pakietu, `terraform apply`, `kubectl apply/delete`, niszczący SQL, wysyłanie plików (`curl -d @plik`), cron/systemd/LaunchAgent, polecenia z `prod` | według `safety.guards.bash`: `allow` przepuszcza, `ask` pyta człowieka (domyślnie), `deny` odmawia |
| zapis przez powłokę | `>`, `>>`, `tee`, `sed -i`, `cp`, `mv`, `rm`, `touch`, `mkdir`, `chmod`/`chown`, `ln`, `dd of=`, `curl -o`, `wget -O`, `tar -C`, `unzip -d`, `rsync`, `find -delete`, PowerShell i cmd (`Remove-Item`, `New-Item`, `Copy-Item`, `del`, `rd`), zapis i usuwanie w kodzie podanym w poleceniu (`open(…, "w")`, `shutil.rmtree`, `os.remove`, `fs.rmSync`, `Path.home()…write_text`); polecenia dla innej powłoki (`bash -c "…"`, `eval`, `pwsh -Command`, `cmd /c`) sprawdzane jak zwykłe; ścieżki z `$HOME`, `${HOME}`, `%USERPROFILE%` i po `cd`/`pushd` w tym samym poleceniu | te same reguły co zapis pliku (niżej) |

Polecenia są sprawdzane także po zdjęciu cudzysłowów i ukośników (`r''m -rf /`, `\rm`) i bez globalnych opcji gita (`git -C x push -f`).

### Ścieżki i zapisy (`ck guard paths`)

| Cel | Decyzja |
| --- | --- |
| pliki z sekretami, po całej nazwie pliku (`.env`, `.env.local` poza wzorami `.env.example` itp., `*.pem`, `*.key`, `*.p12`, `*.jks`, `*.tfstate`, `id_rsa`, `credentials`, `credentials.json`, `secrets.json`, `.npmrc`, `.netrc`) i katalogi poświadczeń (`~/.ssh/`, `~/.aws/`, `~/.azure/`, `~/.config/gcloud/`); `credentials.ts` czy `CredentialsProvider.java` to zwykły kod | odmowa odczytu i zapisu |
| zapisywana treść z sekretem (Write, Edit, `apply_patch`) | odmowa |
| konfiguracja zabezpieczeń i harnessu: `.git/`, `.ck-adlc/`, `adlc.config.json`, `adlc.lock.json`, plik polityki z `extends`, ustawienia hooków narzędzi (`.claude/settings*.json`, `.codex/`, `.gemini/settings.json`, `.github/hooks/`), `.husky/`, `lefthook.yml`, `.pre-commit-config.yaml`, `CODEOWNERS`; w domu: ustawienia narzędzi i `~/.gitconfig`. Bez względu na wielkość liter (`.Claude/` na macOS i Windows to ten sam katalog) | pytanie człowieka |
| zapis poza repo | według `safety.guards.paths`: `deny-outside-repo` (domyślnie) odmawia, `allow` przepuszcza. Zawsze wolno pisać w katalogu tymczasowym systemu i w katalogach narzędzi w domu (`~/.claude`, `~/.codex`, `~/.gemini`, `~/.copilot`), poza ich plikami ustawień |

### Odpowiedź guarda

- **odmowa:** kod `2` i powód na stderr; tak blokują wszystkie cztery narzędzia;
- **pytanie:** JSON w formacie narzędzia (`permissionDecision: "ask"`, w Gemini `decision: "ask"`);
- **brak zastrzeżeń:** kod `0` bez wyjścia, czyli zwykłe uprawnienia narzędzia (guard niczego nie zatwierdza za człowieka).

Bez człowieka (`--headless`, zmienna `CK_GUARD_HEADLESS=1` albo `CI`) pytanie staje się odmową, bo w trybie bez okna `ask` wiesza sesję (Gemini) albo i tak jest odrzucane. Każdy błąd guarda (uszkodzone wejście, wyjątek) to odmowa: guard zamyka się przy błędzie. Uszkodzone ustawienia albo polityka organizacji, której nie da się wczytać (brak kopii, uszkodzony `adlc.lock.json`), nie luzują guarda: ryzykowne polecenia są wtedy odrzucane (`deny`), a zapis poza repo zabroniony.

### Podpięcie do narzędzi

`ck install` z adapterami dopisuje te wpisy sam ([adapters.md](adapters.md)): Claude Code w
`.claude/settings.local.json` (`Bash` → `ck guard bash`, `Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob` → `ck guard paths`),
Codex w `.codex/hooks.json` (`Bash`, `apply_patch|Edit|Write`), Gemini w `.gemini/settings.json` (`BeforeTool`:
`^run_shell_command$`, `^(write_file|replace|read_file|read_many_files|grep_search|search_file_content|glob)$`), Copilot w `.github/hooks/ck.json` (także `grep` i `glob`).
Wpisy człowieka zostają; `ck uninstall` usuwa tylko nasze. Szczegóły formatów: [research/adaptery](research/adaptery/README.md).

Hooki działają dopiero w zaufanym folderze narzędzia (`ck info` pokazuje stan); Codex wymaga też zgody na każdy hook (`/hooks`).

## 3. Czego rdzeń nie zabezpiecza

- **Skrypt uruchomiony z pliku** (`./deploy.sh`, `npm run x`) nie jest sprawdzany przed wykonaniem: guard widzi tylko polecenie. Przed tym chroni piaskownica narzędzia.
- **Maszyna developera nie jest granicą zaufania**: człowiek może zmienić pliki i pominąć hook. Gwarancję daje repo: review, CODEOWNERS i skan w CI (`--since`).
- **Wzorce są heurystyką**: rozpoznają typowe sekrety i polecenia, nie każde możliwe. Fałszywe alarmy usuwa się wyjątkami, a zasady w `AGENTS.md` mówią agentowi, czego nie robić, także gdy guard czegoś nie rozpozna.
