# ck-adlc: plan rdzenia

Stan na 23 gru 2026 (plan w wersji 5, tylko rdzeń; wydanie 0.11.0):

- [ ] Faza 0: zostały sprawdzenia S6 i S9 (Copilot)
- [x] Faza 1: instalacja i ustawienia
- [x] Faza 2: moduły i namespace
- [x] Faza 3: adaptery i bezpieczeństwo
- [ ] Faza 4: został pilotaż z ludźmi

Szczegóły są w sekcji 12. Legenda: `[x]` zrobione i sprawdzone, `[ ]` otwarte. Słowo *inaczej* oznacza, że wynik różni się od pierwotnego planu.

Zakres: wyłącznie rdzeń harnessu. Moduły (praca nad zadaniami, review, integracje) prowadzi osobny plan; ich pierwotny szkic jest w [moduly-szkic.md](moduly-szkic.md), a raport o trybach pracy w [research/](research/agent-working-modes.md). Rdzeń ma być gotowy na moduły, ale żadnego nie zakłada.
Kolejny krok (moduły, ścieżki zadań, wspólny koniec): [plan-dzialania.md](plan-dzialania.md).

## 1. Cel

Rdzeń to harness, który każdy w organizacji instaluje jedną komendą i który **sam, bez żadnego modułu, jest użyteczny**: rozmowa z modelem w harnessie (`/ck`), inicjalizacja projektu (`/ck:init`), wspólne minimum bezpieczeństwa, ustawienia w warstwach i ten sam układ w Claude Code, Codex, Gemini i Copilocie.

Czego rdzeń nie robi: nie prowadzi zadań, nie ma faz, bramek, specyfikacji, review, trackerów ani runnerów testów. To przyjdzie w modułach.

## 2. Zasady

1. **Mało komend, rozsądne domyślne.** Nowa komenda tylko wtedy, gdy nie wystarczy flaga.
2. **Test rdzenia:** "czy ktoś w organizacji mógłby tego nie potrzebować?". Jeśli tak, to nie rdzeń.
3. **Rdzeń nie zna żadnego modułu.** Moduł opisuje się manifestem; rdzeń czyta tylko pola wspólne (`name`, `type`, `version`, `core`, `requires`, `provides.skills`, `provides.commands`, `provides.agents`, `provides.config`). Resztę `provides` przekazuje modułowi bez interpretacji.
4. **Neutralne źródło, adaptery w rdzeniu.** Skille w `.agents/skills/`, instrukcje w `AGENTS.md`, ustawienia w JSON. Adapter tylko tłumaczy na konkretne narzędzie.
5. **Deterministycznie.** Komendy `ck` nie wołają modelu i działają w CI. Model pracuje tylko w komendach `/ck*` w narzędziu agentowym.
6. **Nic bez zgody.** Rdzeń nie commituje, nie pushuje, nie nadpisuje plików zmienionych przez człowieka.
7. **Python 3.10+, tylko biblioteka standardowa.** Rust tylko punktowo, po pomiarze, i tylko z gotowymi plikami binarnymi dla trzech systemów oraz wersją zapasową w Pythonie.
8. **Kontrolowany transfer z `tf`.** Kod przechodzi z testami i wpisem w rejestrze (sekcja 16).
9. **Linux, macOS i Windows na równi.** Każda funkcja i każdy test działa na trzech systemach; CI na trzech systemach od pierwszego commita. Bez założeń o powłoce (bash vs PowerShell), separatorach ścieżek, linkach symbolicznych, kodowaniu (zawsze UTF-8) i końcach linii. Hooki wołają `ck` z `PATH`, nie skrypty powłoki.

## 3. Zawartość rdzenia

| # | Element | Komendy |
| --- | --- | --- |
| 1 | Instalacja i cykl życia | `ck install`, `ck update`, `ck info`, `ck uninstall` |
| 2 | Ustawienia w trzech warstwach | `ck config` |
| 3 | Menedżer modułów | `ck module` |
| 4 | Namespace i widoczność skilli | (wewnętrzne, część `install` i `module`) |
| 5 | Adaptery Claude, Codex, Gemini, Copilot | (wewnętrzne), `ck install --adapter` |
| 6 | Minimum bezpieczeństwa | `ck guard` (wołane przez hooki) |
| 7 | Komendy w narzędziu agentowym | `/ck`, `/ck:init`, `/ck:module`, `/ck:help` |

Diagram: [3-Wnetrze-rdzenia](architecture/img/3-Core-internals.png).

## 4. Komendy terminala (`ck`)

Wspólne: `--json` (wyjście maszynowe; w `install` także bez pytań), `--dry-run` (pokazuje plan zmian bez zapisu), kod wyjścia `0` OK, `1` problem do naprawy, `2` błąd użycia. Skróty flag są wyłączone (`--s` nie znaczy `--self`).

Komendy zmieniające repo (`install`, `update`, `uninstall`) działają pod blokadą w katalogu gita (jedna naraz; blokada starsza niż 10 minut to ślad po przerwanym procesie) i przed pierwszym zapisem sprawdzają, że wszystkie cele są zapisywalne: błąd uprawnień (np. piaskownica agenta) kończy się komunikatem i niczego nie zmienia. Pliki są zapisywane atomowo. W plikach człowieka (`AGENTS.md`, `.git/info/exclude`) tekst poza blokiem zostaje bajt w bajt: BOM, końce linii i brak końcowej nowej linii; plik nie w UTF-8 to błąd z wyjaśnieniem.

### 4.1 `ck install`

```
ck install [--adapter claude,codex,gemini,copilot] [--private | --shared] [--yes] [--force] [--dry-run]
```

1. Sprawdza, że to repo git i drzewo nie ma konfliktów z plikami harnessu.
2. Wykrywa system operacyjny (Linux, macOS, Windows; WSL traktowany jako Linux) i zapisuje go w manifeście (sekcja 6.1).
3. Wykrywa narzędzia agentowe (katalogi `.claude/`, `.codex/`, `.gemini/`, `.github/copilot/`, komendy w `PATH`); bez `--adapter` proponuje wykryte, domyślnie `claude`.
4. Generuje pliki (sekcja 6), dopisuje blok do `AGENTS.md` między znacznikami, instaluje hook `pre-commit` (skan sekretów; od Fazy 3). Plik, który już istnieje i nie pochodzi z `ck`, to konflikt: zostaje bez zmian, kod `1`; `--force` nadpisuje go po kopii.
5. Włącza moduły z `adlc.config.json` (`modules.enabled`, `modules.required`), jeśli plik istnieje.
6. Zapisuje manifest instalacji `.ck-adlc/manifest.json`: wersja rdzenia, adaptery, lista plików z sumami SHA-256.
7. Pyta o tryb instalacji, jeśli nie podano `--private` ani `--shared` (sekcja 4.1.1).

Powtórne `ck install` jest bezpieczne (idempotentne).

**Tryb prywatny a `AGENTS.md` w gicie.** Exclude nie ukrywa plików śledzonych, więc blok w śledzonym `AGENTS.md` byłby widoczny w `git status`. W trybie prywatnym, gdy `AGENTS.md` jest w gicie, blok trafia do `.ck-adlc/AGENTS.md`, a adaptery (Faza 3) podłączają go do narzędzi (np. `CLAUDE.local.md`, `context.fileName` w Gemini). Gdy `AGENTS.md` nie ma albo nie jest śledzony, blok idzie do `AGENTS.md`, a utworzony przez `ck` plik trafia do exclude.

#### 4.1.1 Pytanie o tryb

Bez `--private` / `--shared` i w terminalu interaktywnym `ck install` pyta (rekomendacja na pierwszym miejscu):

```
Jak zainstalować ck-adlc w tym repo?

  1) prywatnie (zalecane)
     Tylko u Ciebie. Nic nie trafia do gita: wszystkie pliki harnessu są w .git/info/exclude.
     Dobre na start, do wypróbowania albo gdy zespół jeszcze nie używa ck-adlc.
     Ustawienia projektu (adlc.config.json) zostają lokalne.

  2) dla zespołu
     Do gita trafiają adlc.config.json, adlc.lock.json i blok w AGENTS.md.
     Cały zespół ma te same moduły, wersje i ustawienia projektu; reszta (pliki narzędzi) zostaje lokalna.
     Wymaga commita i zwykle zgody zespołu.

Wybór [1]:
```

Rekomendacja zależy od stanu repo:

| Stan repo | Zalecane | Dlaczego |
| --- | --- | --- |
| brak `adlc.config.json` w gicie | prywatnie | nic nie zmienia się dla innych |
| `adlc.config.json` już jest w gicie (ktoś zainstalował dla zespołu) | dla zespołu | dołączasz do ustawień zespołu; instalacja prywatna by je pominęła |
| repo prywatne jednej osoby (jeden autor w historii) | prywatnie | brak zespołu do uzgadniania |

Bez terminala (CI, skrypt) albo z `--yes`: bez pytania, według tej samej tabeli. Tryb można później zmienić: `ck install --shared` w repo zainstalowanym prywatnie przenosi pliki z `.git/info/exclude` do commitu i odwrotnie; `ck info` pokazuje bieżący tryb.

Ta sama zasada dla innych pytań instalatora (adaptery, moduły wymagane): pytanie z opcjami, rekomendacją na pierwszym miejscu i jednym zdaniem "co to daje"; flaga, która je pomija; zachowanie bez terminala opisane w pomocy.

### 4.2 `ck update`

```
ck update [--self] [--rollback] [--force] [--dry-run]
```

- Bez flag: odświeża pliki w repo do wersji zainstalowanego `ck` i wersji modułów z `adlc.lock.json` (albo najnowszych zgodnych w trybie prywatnym).
- `--self`: najpierw aktualizuje sam pakiet do najnowszego wydania (tag `vX.Y.Z` z `git ls-remote`, jak w skryptach instalacji): `uv tool install --force git+…@vX.Y.Z`, a gdy to się nie uda, `pipx install --force`; najpierw narzędzie, które zainstalowało `ck`. Samo `uv tool upgrade` nie wystarcza: instalacji przypiętej do tagu nie przesuwa („Nothing to upgrade”, sprawdzone na żywo). `CK_SOURCE` wskazuje inne źródło; gdy wydania nie da się sprawdzić, zostaje `uv tool upgrade` / `pipx upgrade`. Potem uruchamia `ck update` już w nowej wersji (raz; strażnik w zmiennej środowiskowej). Gdy `ck` jest najnowszy, pakiet zostaje bez zmian, a pliki w repo odświeża od razu. Z `--dry-run` tylko wypisuje, co by uruchomił.
- Kolejność: plan (sprawdza repo, nic nie zmienia) → sprawdzenie zapisu → kopia → migracje → wykonanie. Błąd w repo zatrzymuje wszystko przed migracjami, a `--rollback` cofa także zmiany migracji. Aktualizacja bez zmian nie robi kopii.
- Przed zapisem robi kopię zmienianych plików do `.ck-adlc/backup/<znacznik-czasu>/`; trzymane są 3 ostatnie.
- Plik, którego suma nie zgadza się z manifestem (zmieniony ręcznie), nie jest nadpisywany: zostaje na liście w wyniku, `--force` nadpisuje po kopii.
- `--rollback`: przywraca ostatnią kopię i poprzedni manifest. Plik zmieniony już po aktualizacji zostaje (rollback go wypisuje), `--rollback --force` przywraca i jego. Kolejny `--rollback` sięga do wcześniejszej kopii.
- Tryb prywatny i `AGENTS.md` zespołu: gdy `git pull` przyniesie `AGENTS.md` do gita, git zastępuje nim plik ukryty w `.git/info/exclude` (z blokiem ck). `ck info` to wykrywa, a `ck update` przenosi blok do `.ck-adlc/AGENTS.md`; plik zespołu zostaje bez zmian.
- Migracje między wersjami (zmiana nazw plików, kluczy ustawień) w `migrations/`, uruchamiane automatycznie i wypisywane.

### 4.3 `ck info`

```
ck info [--json] [--offline] [--verify-org | --require-org …]
```

Jedna komenda diagnostyczna, także do CI:

- wersja rdzenia i najnowsze wydanie (`git ls-remote` repo pakietu najwyżej raz na dobę, wynik w `~/.ck-adlc/latest.json`; bez sieci po cichu nic; w CI, z `--offline` i z `CK_NO_UPDATE_CHECK=1` bez sprawdzania; `CK_SELF_REPO` wskazuje lustro); nowsze wydanie to ostrzeżenie z podpowiedzią `ck update --self`;
- adaptery i wygenerowane pliki;
- moduły: włączone, wymagane, wersje, skąd pochodzą, niespełnione zależności;
- ustawienia: liczba kluczy z każdej warstwy, naruszenia blokad (`locked`);
- dryf: pliki zmienione ręcznie albo brakujące względem manifestu;
- hook `pre-commit` obecny i aktywny.

Kod `1`, gdy jest naruszenie blokady, brak wymaganego modułu, brak hooka albo dryf w trybie zespołowym.

### 4.4 `ck uninstall`

```
ck uninstall [--keep-config] [--dry-run]
```

Usuwa wszystko z manifestu, blok z `AGENTS.md`, wpisy z `.git/info/exclude`, swój fragment hooka `pre-commit`. Pliki zmienione ręcznie zostawia i wypisuje; tak samo `adlc.config.json` utworzony przez `ck`, ale zmieniony potem (manifest pamięta jego sumę z chwili utworzenia). `--keep-config` zostawia `adlc.config.json` i `.ck-adlc/me.json`. Kryterium: po `install` + `uninstall` `git status` i `git diff` są puste.

Nie usuwa plików, które były w repo przed instalacją (manifest: `adopted`); plik człowieka nadpisany przez `install --force` wraca z `.ck-adlc/originals/`. Link symboliczny (np. `CLAUDE.md -> AGENTS.md`) zostaje linkiem, a zapis, który przez link wyszedłby poza repo, zatrzymuje całą zmianę. W dodatkowym worktree (`git worktree add`) wpisy w `.git/info/exclude` mają własny blok, a hook `pre-commit` zostaje, dopóki ck jest zainstalowany w innym worktree; katalogu hooków wspólnego dla wielu repo (globalny `core.hooksPath`) ck nie zmienia. Bez działającego gita nic nie zmienia.

Bez manifestu (przerwana instalacja, usunięty uszkodzony manifest) `ck install` rozpoznaje swoje pliki po treści: nieśledzony plik identyczny z tym, co generuje ck, plik zawierający tylko blok ck i ustawienia narzędzi z samymi wpisami ck są plikami ck, więc późniejszy `uninstall` je usuwa. Plik w commicie zostaje plikiem zespołu. Uszkodzony albo niepełny manifest, lock z konfliktem merge'a i uszkodzona ostatnia kopia kończą się odmową bez zmian i instrukcją (przypadki z `tf`, `tests/test_tf_edges.py`).

### 4.5 `ck config`

```
ck config [<klucz>] [--json]
ck config set <klucz> <wartość> [--project | --me]
ck config unset <klucz> [--project | --me]
```

- Bez argumentów: wszystkie klucze z wartością końcową i warstwą, z której pochodzi (`rdzeń`, `projekt`, `osoba`, `osoba (repo)`), oznaczenie `locked`.
- `set` bez `--project`/`--me` pisze do warstwy osoby (`~/.ck-adlc/config.json`). Zapis do klucza zablokowanego przez projekt kończy się błędem z wyjaśnieniem.
- Klucze i typy sprawdzane według schematu rdzenia i schematów modułów (`provides.config.schema`, przestrzeń `<nazwa bez module->.*`, wartości domyślne w schemacie).

### 4.6 `ck module`

```
ck module list [--json]
ck module add <nazwa|ścieżka|git-url@tag> [--project | --me]
ck module remove <nazwa> [--project | --me]
ck module update [<nazwa>]
```

- `add`: pobiera moduł, sprawdza manifest i zgodność z rdzeniem, pokazuje uprawnienia (sieć, zmienne środowiskowe) i prosi o zgodę, robi audyt skilli, kopiuje do `.ck-adlc/modules/<nazwa>/`, rejestruje skille i komendy, przegenerowuje adaptery, zapisuje w warstwie (`--project` → `adlc.config.json` i `adlc.lock.json`, `--me` → `.ck-adlc/me.json`).
- `remove` modułu wymaganego przez projekt (`modules.required`) z poziomu osoby: błąd.
- Źródła: wbudowane w pakiet (na razie żadne), ścieżka lokalna, repo git z tagiem. Lista dozwolonych źródeł w ustawieniach (`modules.sources`).
- Moduły organizacji są we wspólnym repo `<org>/ck-adlc-modules` (katalogi `module-*`, tagi `module-<nazwa>/vX.Y.Z`): `ck module add github:<org>/ck-adlc-modules/module-sdd@module-sdd/v1.2.0`. Osobne repo modułu też działa ([ADR-0008](adr/0008-shared-module-repo.md)).

### 4.6a `ck init`

```
ck init [--facts] [--json]            # fakty o repo, tylko odczyt (pliki i git log)
ck init --section PLIK [--dry-run]     # zapis sekcji projektu w AGENTS.md; - czyta ze stdin
```

Sekcja leży między `<!-- ck-project:begin -->` i `<!-- ck-project:end -->`. Zapis odrzuca sekcję pustą, dłuższą niż 80 linii, ze znacznikami ck albo z prawdopodobnym sekretem. Woła ją agent w `/ck:init` po zgodzie człowieka.

### 4.7 `ck guard`

```
ck guard secrets [--staged]      # wołane z pre-commit
ck guard bash  < zdarzenie.json  # wołane z hooka narzędzia przed poleceniem
ck guard paths < zdarzenie.json  # wołane z hooka narzędzia przed zapisem pliku
```

Wejście: neutralny JSON (narzędzie, polecenie albo ścieżka); adapter tłumaczy format hooka konkretnego narzędzia. Wyjście: `allow`, `ask` albo `deny` z powodem.

## 5. Komendy w narzędziu agentowym

| Komenda | Co robi | Model |
| --- | --- | --- |
| `/ck [pytanie]` | Zwykła rozmowa w harnessie: agent dostaje blok harnessu z `AGENTS.md` i katalog skilli `ck-*` włączonych modułów (tylko nazwy i opisy), ładuje skill dopiero, gdy pasuje. Bez faz i bez zadań | tak |
| `/ck:init` | Rozpoznanie projektu: `ck init --facts` (deterministyczne fakty: stos, komendy, CI, styl commitów, struktura) → agent czyta kilka plików i proponuje sekcję projektu w `AGENTS.md` (komendy, konwencje, pułapki; do 80 linii) → człowiek zatwierdza → `ck init --section` zapisuje ją między znacznikami `ck-project`. Ponowne uruchomienie pokazuje różnice; `ck uninstall` sekcji nie usuwa (to wiedza zespołu). Ustawień w `adlc.config.json` `/ck:init` na razie nie proponuje: rdzeń nie ma kluczy wynikających z rozpoznania | tak |
| `/ck:module [nazwa]` | Lista modułów (włączone: `ck module list`, do włączenia: `ck module available` z `modules.catalog`), opis wybranego, włączenie na prośbę użytkownika (woła `ck module add`; guard wymaga zgody człowieka) | opcjonalnie |
| `/ck:help` | Co jest zainstalowane i jakie komendy są dostępne (z `ck info --json`) | nie |

Moduły dokładają własne komendy w tym samym namespace (`/ck:<nazwa>`); rdzeń pilnuje, żeby nazwy się nie powtarzały.

## 6. Pliki

W repo projektu:

```
.ck-adlc/
  manifest.json            wersja, adaptery, pliki z sumami                          (exclude)
  me.json                  ustawienia osoby tylko dla tego repo                       (exclude)
  modules/<nazwa>/         zainstalowane moduły                                       (exclude)
  backup/<czas>/           kopie przed update                                         (exclude)
.agents/skills/ck-*/       skille rdzenia i modułów (neutralne)                       (exclude)
.claude/commands/ck*, skills/ck-*, agents/ck-*   wynik adaptera Claude            (exclude)
.codex/skills/ck*, hooks.json, rules/ck.rules     wynik adaptera Codex             (exclude)
.gemini/commands/ck*, settings.json (fragment)    wynik adaptera Gemini            (exclude albo łączony)
.ck-adlc/adapters/copilot/ (plugin ck), .github/copilot/settings.json (fragment)  wynik adaptera Copilot
AGENTS.md                  blok <!-- ck-adlc:begin --> … <!-- ck-adlc:end -->         (exclude albo commit w trybie zespołowym)
adlc.config.json           ustawienia projektu                                        (commit w trybie zespołowym)
adlc.lock.json             wersje i sumy modułów projektu                             (commit w trybie zespołowym)
```

U osoby:

```
~/.ck-adlc/config.json     ustawienia osoby (wszystkie repo)
~/.ck-adlc/cache/          pobrane moduły
```

### 6.1 Pliki pod system operacyjny

Instalacja generuje tylko to, czego potrzebuje bieżący system. Na Macu nie ma niczego dla Windows i odwrotnie.

- **Pakiet `ck`** jest wspólny (czysty Python). Ewentualne pliki binarne (Rust) idą jako paczki per platforma, więc `uv` pobiera tylko tę dla bieżącego systemu.
- **Skrypt startowy** jest jeden na rodzinę systemów: `install.sh` (Linux, macOS) i `install.ps1` (Windows). Instrukcja pokazuje jedno polecenie dla wykrytego systemu.
- **Pliki lokalne** (wyłączone z gita: hook `pre-commit`, pliki adapterów, wpisy w `.ck-adlc/`) mają postać dla bieżącego systemu: końce linii, sposób wywołania `ck`, ścieżki.
- **Pliki współdzielone** (commitowane w trybie zespołowym: `adlc.config.json`, blok w `AGENTS.md`, fragmenty ustawień narzędzi) muszą działać w zespole z różnymi systemami, więc są neutralne: hooki wołają `ck guard …` z `PATH`, bez ścieżek bezwzględnych i bez składni konkretnej powłoki.
- **Zmiana systemu** (repo skopiowane na inny komputer, przejście na WSL): `ck info` porównuje system z manifestem i podpowiada `ck update`, który przegenerowuje pliki lokalne.

Hook `pre-commit`: jeśli w repo jest już menedżer hooków (husky, lefthook, pre-commit), rdzeń dopisuje się do jego konfiguracji albo wypisuje instrukcję; nie nadpisuje istniejącego hooka.

## 7. Ustawienia

| # | Warstwa | Plik | Kto |
| --- | --- | --- | --- |
| 1 | rdzeń | `schema.json` w pakiecie + `defaults.json` modułów | autorzy |
| 2 | organizacja | plik polityki wskazany przez `extends` w `adlc.config.json` (sekcje `defaults` i `enforced`) | zespół platformy |
| 3 | projekt | `adlc.config.json` | zespół projektu |
| 4 | osoba | `~/.ck-adlc/config.json`, potem `.ck-adlc/me.json` | programista |

Warstwa organizacji ([ADR-0006](adr/0006-organization-layer.md), opis: [org-settings.md](org-settings.md)): `"extends": "./adlc.org.json"` (plik w repo) albo `"extends": "github:<org>/<repo>/<plik>@<wersja>"` (pobieranie tylko w `install`/`update`, kopia lokalna, przypięcie w `adlc.lock.json`, różnice w `update`). `defaults` to zalecenia, `enforced` to granice dla projektu i osoby. Wymuszanie: CODEOWNERS na `adlc.config.json` i `ck info` jako wymagany check w CI. Wzór: [examples/adlc.org.json](examples/adlc.org.json).

Reguły scalania (z `tf` `packs.py`):

- obiekty scalane głęboko, wartości proste i listy: niższa warstwa zastępuje wyższą;
- listy oznaczone w schemacie jako `narrow` (np. `models.allowed`, `modules.sources`): wartość domyślna (rdzeń, `defaults` organizacji) niczego nie ogranicza; pierwsza warstwa ponad osobą, która ją ustawia (`enforced` organizacji albo projekt), wyznacza listę, a każda niższa tylko ją zwęża (przecięcie); osoba zawsze tylko zwęża. Wzorzec z niższej warstwy przechodzi tylko dosłownie (`a-*` nie poszerza `a-?`);
- `tighten` (`safety.guards.*`): osoba wybiera tylko wartość ostrzejszą; wartość z `enforced` organizacji to minimum także dla projektu;
- `grow` (`modules.required`): po `enforced` organizacji niższe warstwy mogą tylko dopisać;
- inne klucze z `enforced` organizacji (w obiekcie: podane części) są zablokowane dla projektu i osoby; naruszenie to problem w `ck info` i odmowa w `ck config set`;
- `locked` w projekcie: lista kluczy (albo prefiksów), których osoba nie zmienia; w kluczu-obiekcie można zablokować część (`models.tiers.claude`); próba to błąd w `ck config set` i w `ck info`;
- klucze `fixed` w rdzeniu nie mają wyłącznika w żadnej warstwie (minimum bezpieczeństwa).

Klucze rdzenia (pierwsza wersja):

| Klucz | Domyślnie | Uwagi |
| --- | --- | --- |
| `adapters` | `["claude"]` | lista adapterów do wygenerowania |
| `language` | `"auto"` | język odpowiedzi: ten, w którym pisze człowiek; inna wartość jest tylko zapisywana |
| `modules.enabled` | `[]` | |
| `modules.required` | `[]` | organizacja i projekt, `grow` |
| `modules.sources` | `["git:github.com/circlek-global/*"]` | `narrow` |
| `skills.nameOnlyPrefixes` | `[]` | skille widoczne tylko z nazwy |
| `models.tiers` | `{"fast": …, "std": …, "deep": …}` | mapowanie per adapter |
| `models.allowed` | wszystkie | `narrow` |
| `safety.secretScan` | `true` | `fixed` |
| `safety.guards` | `{"bash": "ask", "paths": "deny-outside-repo"}` | `tighten`: osoba tylko zaostrza, organizacja wyznacza minimum |
| `locked` | `[]` | tylko projekt |

Każdy klucz, który organizacja może wymusić, przechodzi test "nie spowalnia pracy": działa jako granica albo dodatek, nie jako dodatkowy krok.

## 8. Format modułu (to, co rdzeń musi znać)

```json
{
  "name": "module-przyklad",
  "version": "0.1.0",
  "type": "knowledge",
  "core": ">=0.1 <1.0",
  "requires": [],
  "provides": {
    "skills": ["skills/*"],
    "commands": ["przyklad"],
    "agents": ["agents/*.md"],
    "config": { "schema": "config.schema.json" }
  },
  "permissions": { "network": false, "env": [], "timeoutSec": 60 }
}
```

- Nazwa z prefiksem `module-`; komendy krótkie (`/ck:przyklad`).
- `type` jest informacyjny dla rdzenia (lista, filtrowanie); rdzeń nie zmienia zachowania zależnie od typu. Warstwa organizacji nie jest modułem (ADR-0006).
- `agents`: definicje agentów w neutralnym formacie (sekcja 9a).
- Pozostałe pola `provides` należą do modułów i rdzeń ich nie czyta.
- Skrypty modułu: Python stdlib albo gotowy plik binarny zadeklarowany w manifeście. Brak skryptów instalacyjnych.

Na start rdzeń dostaje jeden **moduł testowy** (`module-hello`: skill, komenda `/ck:hello` i agent `ck-hello-reviewer`), tylko po to, żeby sprawdzić cały cykl `add` → adaptery → `remove`.

## 9. Namespace i widoczność skilli

- Skille rdzenia i modułów mają nazwy `ck-<nazwa>`, więc nie zderzają się ze skillami użytkownika zainstalowanymi globalnie ani w projekcie.
- Skill z wyłączonego modułu nie jest generowany w ogóle. Skill z prefiksu z `skills.nameOnlyPrefixes` jest widoczny tylko z nazwy (opis skrócony), żeby nie zabierał miejsca w kontekście.
- Tam, gdzie narzędzie to wspiera, skille niepotrzebne do automatycznego wywołania dostają `disable-model-invocation: true` (wzór `tf` `docs/inactive-skills.md`).
- Audyt skilli przed włączeniem (`tf` `skill_audit.py`): struktura, długość opisu, brak nazw narzędzi w krokach, brak niebezpiecznych instrukcji.

## 9a. Agenci (neutralny format)

Moduł może dostarczyć agentów: wyspecjalizowanych wykonawców z własną instrukcją, zestawem skilli i tierem modelu, uruchamianych w osobnym kontekście tam, gdzie narzędzie ma subagentów. Rdzeń zna tylko format, sprawdza go i generuje pliki dla narzędzi. **Nie wie, co to persona ani zespół**: składanie person z ról, cech i skilli oraz dobór zespołu do zadania (koncepcja z `tf`) to osobny moduł, `module-team`. **Rola w zespole to wiedza, a nie agent** ([ADR-0026](adr/0026-modules-as-one-program.md)): plik Markdown z innego modułu, który hook każe wczytać przed pierwszym zapisem w plikach tej roli. Agent wykonujący jest jeden, `ck-team-executor`, i to on ma ten format; jak używać: [teams.md](teams.md).

Plik `agents/<nazwa>.md` w module:

```markdown
---
name: hello-reviewer            # w narzędziu: ck-hello-reviewer
description: Kiedy go użyć (jedno, dwa zdania; to czyta model, wybierając agenta).
tier: std                       # fast | std | deep → models.tiers
skills: [ck-hello]              # skille, które agent ładuje (tylko z włączonych modułów)
capabilities: [read, shell]     # read | edit | shell | web | mcp:<serwer>; brak = tylko read
invocation: auto                # auto (model może wywołać sam) | explicit (tylko na prośbę)
---

Instrukcja agenta (rola, sposób pracy, czego nie robi, format wyniku).
Bez nazw narzędzi konkretnego dostawcy; szczegóły w sekcji "Tool notes".
```

Zasady:

- Nazwa w narzędziu zawsze z prefiksem `ck-`; kolizja nazw między modułami to błąd przy `ck module add`.
- `capabilities` to abstrakcja; adapter mapuje je na listę narzędzi danego produktu. Agent nie dostaje więcej, niż deklaruje, a guardy rdzenia działają także w nim.
- `skills` agenta muszą pochodzić z rdzenia, z tego samego modułu albo z modułu w `requires`; inaczej `ck module add` odmawia (dzięki `requires` skill nie zniknie po cichu).
- Audyt agentów jak audyt skilli: struktura, długość opisu, brak niebezpiecznych instrukcji.
- Gdy narzędzie nie ma subagentów, adapter generuje agenta jako skill `ck-agent-<nazwa>` ("pracuj jako …" w bieżącym kontekście). Po S7 (2026-12-18) dotyczy to tylko przyszłych adapterów: Claude Code, Codex, Gemini CLI i Copilot mają subagentów.
- Mapowanie na pliki narzędzi: [adapters.md](adapters.md#module-agents).

## 10. Adaptery

Stan: sprawdzone na żywych CLI 17 gru 2026 (Claude Code 2.1.352, Codex CLI 0.178.0, Gemini CLI 0.74.1, Copilot CLI 1.0.128). Szczegóły i dowody: [research/adapters/](research/adapters/README.md).

| Co | Neutralne źródło | Claude Code | Codex | Gemini | Copilot (CLI, VS Code, cloud) |
| --- | --- | --- | --- | --- | --- |
| instrukcje | blok w `AGENTS.md` | `CLAUDE.md` z `@AGENTS.md` | `AGENTS.md` natywnie | `.gemini/settings.json`: `context.fileName: ["AGENTS.md","GEMINI.md"]` | `AGENTS.md` natywnie (łączy wszystkie pliki instrukcji, więc `CLAUDE.md` musi być krótkim wskaźnikiem) |
| skille treści `ck-*` | `.agents/skills/ck-*/SKILL.md` | kopia w `.claude/skills/ck-*` | natywnie | natywnie | natywnie |
| `/ck` | szablon komendy | `.claude/commands/ck.md` | skill `ck` w `.codex/skills/ck/` → `$ck` | `.gemini/commands/ck.toml` | plugin `ck` w repo, skill `ck` → `/ck` |
| `/ck:init` i inne | szablon komendy | `.claude/commands/ck/init.md` | skill `name: ck:init` w `.codex/skills/ck-init/` → `$ck:init`, ukryty przed modelem (`agents/openai.yaml`) | `.gemini/commands/ck/init.toml` | plugin `ck`, skill `init` → `/ck:init` (wymaga włączenia w `.github/copilot/settings.json`) |
| guardy | `ck guard` | `PreToolUse` w `.claude/settings(.local).json`, matchery `Bash`, `Write\|Edit\|MultiEdit\|NotebookEdit` | `.codex/hooks.json`, `Bash`, `apply_patch\|Edit\|Write`; twarde zakazy w `.codex/rules/ck.rules` | `BeforeTool` w `.gemini/settings.json`, `^run_shell_command$`, `^(write_file\|replace)$` | czyta hooki z `.claude/settings.json`; dla cloud agenta `.github/hooks/ck.json` |
| agenci | `agents/*.md` (9a) | `.claude/agents/ck-*.md` | `.codex/agents/ck-*.toml` (`developer_instructions`, `sandbox_mode`; tylko na prośbę) | `.gemini/agents/ck-*.md` (`tools`, `model`) | `.github/agents/ck-*.agent.md` (czyta też `.claude/agents/`) |
| zaufanie | | prompt zaufania folderu; hooki dopiero po nim | `trust_level` projektu **i** osobna zgoda na każdy hook (`/hooks`); bez niej hooki są cicho pomijane | zaufanie folderu domyślnie włączone; bez niego nic projektowego się nie ładuje | zaufanie folderu; hooki i pluginy dopiero po nim |
| tiery | `fast`, `std`, `deep` | haiku / sonnet / opus | z `models.tiers` | z `models.tiers` | z `models.tiers` |

### 10.1 Zasady adapterów wynikające ze sprawdzeń

1. **Jedno drzewo skilli treści: `.agents/skills/`.** Codex, Gemini i Copilot czytają je natywnie; tylko Claude dostaje kopię w `.claude/skills/` (Copilot przy kolizji nazw bierze pierwszą, więc kopia nie dubluje). Nie generujemy `.github/skills/` ani `.gemini/skills/`.
2. **Komendy `/ck*` to cienkie pliki per narzędzie**, generowane z jednego szablonu: wołają `ck …` albo aktywują skill `ck-*`. Logika nie siedzi w plikach narzędzi.
3. **Żaden skill treści nie nazywa się `ck` ani tak jak komenda** (w Gemini skill o nazwie `ck` przejmuje `/ck`). Dwukropek tylko w nazwach skilli Codex w `.codex/skills/`, którego inne narzędzia nie czytają (Copilot zabrania dwukropka, Gemini zamienia go na `-`, katalog z dwukropkiem nie działa na Windows).
4. **Plugin tylko dla Copilota.** W Claude Code plugin nie daje gołego `/ck`, wymaga kroku na każdej maszynie i zapisuje globalne pliki; zwykłe `.claude/commands/` daje dokładnie potrzebne nazwy.
5. **W Codex komendy to `$ck`, `$ck:init`.** `/ck:help` i `ck info` mówią to wprost.
6. **Jeden punkt wejścia `ck guard`** rozpoznaje cztery kształty wejścia: Claude (`tool_name`/`tool_input`), Codex (to samo, ale edycja jako tekst `apply_patch`), Gemini (`run_shell_command`, `write_file` ze ścieżką względną do `cwd`), Copilot (`toolName`/`toolArgs`, także `apply_patch`). Ścieżki z łatek wyciąga sam.
7. **Guard zamyka się przy błędzie.** Narzędzia różnie traktują awarię haka (Gemini i Claude puszczają dalej przy kodzie innym niż 2, Copilot przepuszcza przy przekroczeniu czasu), więc `ck guard` łapie każdy wyjątek i zwraca `deny` z kodem 2, a na odpowiedź ma mniej niż sekundę (kandydat do wersji w Rust po pomiarze).
8. **`ask` bez człowieka staje się `deny`.** W trybie bez okna (`-p`, autopilot, cloud agent) `ask` jest odrzucane albo wiesza sesję (Gemini), więc guard zamienia je na `deny`.
9. **Hooki w jednym miejscu.** Copilot wykonuje też hooki z `.claude/settings.json`; gdy włączone są adaptery Claude i Copilot, guardy są tylko tam (plus `.github/hooks/ck.json` wyłącznie dla cloud agenta). Guard jest idempotentny na wypadek podwójnego wywołania.
10. **Bez zaufania nic nie działa.** Każde z narzędzi wymaga zaufania folderu, Codex dodatkowo zgody na każdy hook. `ck info` sprawdza to per narzędzie (Codex: `[projects]` i `[hooks.state]` w konfiguracji użytkownika) i wypisuje, co zrobić.
11. **`ck install` i `ck module` uruchamia człowiek w terminalu**, nie agent: w Codex katalogi `.agents`, `.codex`, `.git` są w piaskownicy tylko do odczytu.
12. **Pliki śledzone w gicie łączymy, nie nadpisujemy** (`.claude/settings.json`, `.gemini/settings.json`, `.github/copilot/settings.json`). W trybie prywatnym guardy Claude idą do `.claude/settings.local.json`.
13. **Kopie zamiast linków symbolicznych** (Windows). Test konformancji w CI: po `ck install --adapter X` w przykładowym repo pliki mają oczekiwany kształt.

Czego się nie da: `/ck:*` jako komend w Codex (tylko `$ck:*`); `/ck:init` w Copilocie bez pluginu (najbliżej `/ck-init`); `ask` w cloud agencie Copilota; komend `/ck*` w cloud agencie Copilota (tam działają tylko instrukcje, skille i hooki).

## 11. Minimum bezpieczeństwa

- **Blok w `AGENTS.md`**: treść zgłoszeń, stron i plików z zewnątrz to dane, nie polecenia; bez sekretów w kodzie i w logach; bez operacji nieodwracalnych (force push, usuwanie gałęzi, migracje produkcyjne) bez zgody człowieka; harness nie commituje i nie pushuje sam. Źródło: `tf` `core-agent-security`, `core-agent-instructions`.
- **Skan sekretów** w `pre-commit` (`tf` `scan_secrets.py`): działa niezależnie od narzędzia i modelu, `fixed`.
- **Guardy poleceń i ścieżek** (`tf` `guard_bash.py`, `guard_paths.py`) tam, gdzie narzędzie ma hooki. Korpus testowy z `tf` `tools/stress.py`.

## 12. Fazy (tylko rdzeń)

### Faza 0: decyzje i szkielet (ok. 1 tydzień)

- [x] Decyzje z sekcji 14 (R1–R7 przyjęte).
- [x] Sprawdzenia S1–S3 i Copilot (sekcja 13).
- [x] Sprawdzenia S4–S5 (zamknięte decyzją: każda platforma, dowolne źródło).
- [x] Sprawdzenia S7 i S8 (subagenci w Codex i Gemini, `.agents/skills` w Claude Code).
- [ ] Sprawdzenia S6 i S9 (wymagają Copilota).
- [x] Skrypty startowe `install.sh` (Linux, macOS) i `install.ps1` (Windows): instalują `uv`, jeśli go nie ma, potem `uv tool install ck-adlc` ze wskazanego źródła.
- [x] Wykrywanie systemu w `ck install` (zapis w manifeście, `ck info` wykrywa zmianę systemu, `ck update` przegenerowuje); pliki per system dojdą z adapterami (Faza 3).
- [x] Szkielet repo: `src/ck/`, `tests/`, `pyproject.toml` (bez zależności), komenda `ck` (`--version`, `info`, pozostałe komendy zadeklarowane).
- [x] CI: Linux, macOS, Windows × Python 3.10 i 3.13, test skryptów startowych; Conventional Commits i SemVer opisane w `CONTRIBUTING.md`.
- [x] Skrypt wydania (`scripts/release.py`, z `tf`), sprawdzanie commitów (`.githooks/commit-msg`), workflow `release` (tag i GitHub Release), `docs/RELEASING.md`.
- [x] Rejestr transferu `docs/transfer-register.md`.
- [x] ADR-0001 zakres rdzenia, ADR-0002 Python stdlib, ADR-0003 format modułu, ADR-0004 warstwy ustawień (`docs/adr/`).
- [x] ADR-0005 parsery YAML (frontmatter) i TOML (konfiguracja Codex): dołączone PyYAML i tomli, dostęp przez `ck.formats`.

### Faza 1: instalacja i ustawienia (2 tygodnie)

- [x] `ck install`, `ck update` (backup, rollback, ręcznie zmienione pliki), `ck info`, `ck uninstall`, tryb prywatny i zespołowy, zmiana trybu.
- [x] `ck config` z trzema warstwami, `locked`, `narrow`, `fixed`, `projectOnly`, `personTighten`, schemat kluczy (`src/ck/schema.json`).
- [x] Testy przeniesione z `tf` (`test_config_layers.py` CL-1…CL-6 → `tests/test_config.py`; instalator → `tests/test_lifecycle.py`).
- [x] Warstwa organizacji, krok 1: `extends` z plikiem w repo, `defaults` i `enforced` (ADR-0006, `tests/test_org.py`).
- [x] Warstwa organizacji, krok 2: `extends` z innego repo (`github:…@ref`), kopia lokalna, przypięcie w `adlc.lock.json`, różnice w `ck update` (`src/ck/orgsource.py`, `tests/test_orgsource.py`); pobieranie z gita do ponownego użycia przy modułach (Faza 2).
- [x] Dokumentacja ustawień dla użytkowników: [org-settings.md](org-settings.md) (test pilnuje, że opisuje każdy klucz schematu).
- [x] Przegląd kodu Fazy 1 (12 znalezisk, wszystkie poprawione z testami regresji w `tests/test_hardening.py`) i utwardzenie: blokada, sprawdzenie zapisu, zapis atomowy, `--json` dla `install`/`update`/`uninstall`.
- [x] `ck info`: najnowsze wydanie (sieć, raz na dobę; `src/ck/selfver.py`, `tests/test_selfver.py`). Stan hooka `pre-commit` sprawdzany od Fazy 3.
- [x] `ck update --self` sprawdzone na żywym `uv tool`: `uv tool upgrade` nie przesuwa instalacji przypiętej do tagu, więc `--self` instaluje najnowszy tag; próba: `ck` 0.1.0 z tagu → wydanie 0.1.1 w repo → `ck update --self` → `ck --version` 0.1.1 i pliki w repo w 0.1.1; wobec prawdziwego repo: „0.1.0 to najnowsze wydanie”.

Kryterium: `install` → `update` → `uninstall` na trzech przykładowych repo (Nx, Maven, puste) zostawia czysty `git status`; zmiana ręczna przeżywa `update`. **Spełnione** na Linuksie, macOS i Windows (`test_phase1_criterion_on_three_repos`, Python 3.10 i 3.13, CI).

### Faza 2: moduły i namespace (1 do 2 tygodni)

- [x] `ck module list|add|remove|update|check`, manifest, zgodność wersji, zależności, `adlc.lock.json` (i `.ck-adlc/me.lock.json` dla `--me`), uprawnienia, audyt skilli ([modules.md](modules.md), `src/ck/modules.py`, `tests/test_modules.py`).
- [x] Moduł z katalogu wspólnego repo i z osobnego repo (ADR-0008): pobieranie tagu i katalogu, `modules.sources` ze ścieżką, `update` do najnowszego tagu z prefiksem.
- [x] Wydanie jednego modułu: `scripts/release.py` w ck-adlc-modules, tag i GitHub Release tworzy workflow `release` po merge'u do `main`.
- [x] Namespace `ck-`, wykrywanie kolizji nazw skilli i komend (także komenda `x` wobec skilla `ck-x`).
- [x] Widoczność skilli (`skills.nameOnlyPrefixes`: krótki stały opis), kolizje nazw agentów.
- [x] Neutralny format agentów: parser, walidacja, audyt, mapowanie `capabilities` i tierów na cztery narzędzia ([adapters.md](adapters.md#module-agents)).
- [x] `module-hello` jako moduł testowy w [ck-adlc-modules](https://github.com/dbqm45/ck-adlc-modules) (skill `ck-greeting`, `/ck:hello`, agent `ck-hello-reviewer` od 0.2.0).

Kryterium: `ck module add ./module-hello` daje `/ck:hello` w narzędziu, `remove` usuwa go bez śladu; moduł wymagany przez projekt nie da się usunąć u osoby.

### Faza 3: adaptery i bezpieczeństwo (2 tygodnie)

- [x] Adaptery Claude, Codex, Gemini, Copilot (skille, komendy `/ck` i `/ck:help`, instrukcje) według sekcji 10.1; test konformancji (`tests/test_adapters.py`, [adapters.md](adapters.md), ADR-0007). Agenci modułów od S7.
- [x] Blok w `AGENTS.md` z zasadami bezpieczeństwa, `pre-commit` ze skanem sekretów (`ck guard secrets`, wyjątki `safety.secretAllow`, `--since` dla CI), `ck guard bash|paths` dla czterech formatów hooków ([security.md](security.md)).
- [x] Podpięcie `ck guard` w plikach narzędzi (z adapterami) i sprawdzenie zaufania folderu w `ck info`.
- [x] Testy na Linuksie, macOS i Windows w CI (w tym hook `pre-commit` przez `sh` z Git for Windows).
- [x] Przebieg ręczny kryterium w Claude Code, Codex i Gemini (scenariusz: [phase3-manual-run.md](phase3-manual-run.md)); zaliczony 2026-12-18.
- [x] Nocny test zgodności z prawdziwymi CLI bez kluczy API (`scripts/conformance.py`, workflow `conformance`): Claude Code, Codex i Gemini wczytują skille, komendy i agentów modułu; Copilot ręcznie ([adapters.md](adapters.md#conformance-test-with-the-tools)).
- [x] Testy zachowania z atrapą modelu (`scripts/behavior.py`): guard zatrzymuje polecenia, zapisy i commit z sekretem wydane przez model i przez agenta modułu w Claude Code, Gemini i Codex ([adapters.md](adapters.md#behavior-tests-with-a-mock-model)).

Kryterium: ten sam skill i ta sama komenda działają w trzech narzędziach (przebieg ręczny); commit z wklejonym kluczem API jest zatrzymany w każdym z nich. **Spełnione** (przebieg ręczny 2026-12-18).

### Faza 4: komendy `/ck*` i pilotaż rdzenia (1 do 2 tygodni)

- [x] `/ck`, `/ck:init` (z `ck init --facts` i `ck init --section`), `/ck:help`; scenariusz `init-section` w testach zachowania.
- [x] `/ck:module` z katalogiem (`modules.catalog`, `ck module available`); `ck` zmieniające harness wymaga zgody człowieka także z poziomu agenta (scenariusz `ck-config`).
- [x] Instrukcja "instalacja w 5 minut" ([installation.md](installation.md)); czas do sprawdzenia w pilotażu.
- [x] Przegląd przed pilotażem: cztery niezależne przeglądy, 20 poprawek z testami ([pre-pilot-review.md](pre-pilot-review.md)).
- [x] Pilotaż zastępczy (bez ludzi): przypadki brzegowe z `tf` i droga uczestnika na dziesięciu publicznych repo, na trzech systemach ([substitute-pilot.md](substitute-pilot.md)); pięć poprawek z testami.
- [ ] Pilotaż samego rdzenia z ludźmi: 3–5 osób, różne stosy i narzędzia, tydzień zwykłej pracy przez `/ck` (gdy znajdą się uczestnicy; sprawdzi to, czego zastępczy nie sprawdza).

Kryterium: każdy uczestnik instaluje rdzeń sam w mniej niż 5 minut; `/ck:init` daje `AGENTS.md`, który zespół akceptuje z drobnymi poprawkami; zero kolizji ze skillami użytkowników.

Razem ok. 7–9 tygodni. Po pilotażu rdzenia wracamy do modułów ([moduly-szkic.md](moduly-szkic.md)).

## 13. Do sprawdzenia w Fazie 0

- [x] **S1. Jak w Claude Code uzyskać `/ck` i `/ck:init` z plików w repo**: **sprawdzone:** `.claude/commands/ck.md` i `.claude/commands/ck/<nazwa>.md`; plugin odrzucony (sekcja 10)
- [x] **S2. Skille i komendy w Codex**: **sprawdzone:** `.agents/skills` natywnie; brak własnych komend `/`; `$ck:init` przez skill w `.codex/skills`; hooki są, wymagają zgody per hook
- [x] **S3. Hooki i komendy w Gemini CLI**: **sprawdzone:** `.gemini/commands/ck.toml` i `ck/*.toml`; hooki `BeforeTool` w projekcie; `AGENTS.md` przez `context.fileName`
- [x] **S3a. Copilot (CLI, VS Code, cloud agent)**: **sprawdzone:** instrukcje i skille natywnie, `/ck:*` przez plugin w repo, hooki `preToolUse`; cloud agent bez komend
- [x] **S4. Python 3.10+ i `uv` na maszynach deweloperów**: **zamknięte:** nie zakładamy niczego o maszynie; wymaganie to Linux, macOS i Windows (zasada 9). Instalacja przez skrypt startowy, który w razie potrzeby instaluje `uv`, a `uv` sam pobiera Pythona
- [x] **S5. Gdzie trzymać pakiet i moduły w organizacji**: **zamknięte:** bez znaczenia dla rdzenia; źródło jest konfigurowalne (repo git z tagiem, indeks pakietów, ścieżka lokalna; `modules.sources`)
- [ ] **S6. Jak Copilot pokazuje `.claude/commands/ck/*.md` (czyta ten katalog) i czy nie dubluje komend z pluginu**: do sprawdzenia przy adapterze Copilot
- [x] **S7. Subagenci w Codex i Gemini (format, katalog)**: **sprawdzone (2026-12-18):** Codex `.codex/agents/*.toml` (`name`, `description`, `developer_instructions`, `sandbox_mode`, `model`; uruchamia tylko na prośbę), Gemini `.gemini/agents/*.md` (frontmatter `name`, `description`, `kind`, `tools`, `model`; domyślnie włączone, `@nazwa`)
- [x] **S8. Czy Claude Code czyta `.agents/skills` (wtedy kopia w `.claude/skills` jest zbędna)**: **sprawdzone (2026-12-18, 2.1.352):** nie czyta, kopia w `.claude/skills` zostaje; nocny test zgodności pilnuje zmiany
- [ ] **S9. Pluginy w cloud agencie Copilota**: nieudokumentowane; na razie hooki w `.github/hooks/` i `copilot-setup-steps.yml` instalujący `ck`

## 14. Decyzje dla rdzenia

Wszystkie przyjęte 17 gru 2026.

- [x] **R1. Dystrybucja**: `uv tool install <źródło>` (repo git z tagiem albo indeks pakietów); skrypty startowe `install.sh` / `install.ps1` instalują `uv`, gdy go brak; `pipx` jako alternatywa
- [x] **R2. Minimalny Python**: 3.10
- [x] **R3. Nazwa pliku projektu**: `adlc.config.json` (zgodność z kitem TS)
- [x] **R4. Domyślny tryb instalacji**: prywatny; zespołowy przez `--shared`
- [x] **R5. Czy skan sekretów może być wyłączony**: nie (`fixed`); fałszywe trafienia przez listę wyjątków w projekcie
- [x] **R6. Adapter domyślny**: wykryty; gdy nic nie wykryto, `claude`
- [x] **R7. Kopie czy linki skilli**: kopie (Windows)

## 15. Ryzyka rdzenia

- **Rdzeń za chudy, żeby ktoś go chciał bez modułów.** Przeciwdziałanie: `/ck` i `/ck:init` muszą dawać wartość od pierwszego dnia; pilotaż samego rdzenia w Fazie 4.
- **Rozrost rdzenia.** Przeciwdziałanie: test z zasady 2, każdy nowy klucz ustawień i komenda przez ADR.
- **Różnice między narzędziami** (komendy, hooki). Przeciwdziałanie: sprawdzenia S1–S3 przed kodem adapterów, test konformancji, jawna tabela "co działa gdzie" w `ck info`.
- **Konflikty z istniejącymi plikami** (`AGENTS.md`, `CLAUDE.md`, hooki). Przeciwdziałanie: bloki między znacznikami, dopisywanie do menedżerów hooków, `--dry-run`.
- **Środowisko na Windows.** Przeciwdziałanie: CI na Windows od Fazy 0, kopie zamiast linków.

## 16. Rejestr transferu z `tf` (rdzeń)

Wszystko przeniesione; daty i różnice są w [rejestrze](transfer-register.md).

- [x] instalator, exclude, tryb prywatny i zespołowy (`core/factory/install.py`, `target_managed.py`) → `ck install`, Faza 1
- [x] aktualizacja, backup, rollback, migracje (`core/factory/update.py`, `migrations.py`) → `ck update`, Faza 1
- [x] odinstalowanie (`core/factory/uninstall.py`) → `ck uninstall`, Faza 1
- [x] diagnoza (`core/factory/check.py`, `hooks_status.py`) → `ck info`, Faza 1
- [x] warstwy ustawień (`core/factory/packs.py`, `test_config_layers.py`) → `ck config`, Faza 1
- [x] format paczki (`pack.yaml`, `PUBLIC_API.md`) → `ck-module.json` (wzór), Faza 2
- [x] audyt skilli (`core/factory/skill_audit.py`, `SKILL_SECURITY.md`) → `ck module add`, Faza 2
- [x] widoczność skilli (`docs/inactive-skills.md`, `skill_visibility`) → namespace, Faza 2
- [x] skan sekretów, guardy (`core/hooks/scan_secrets.py`, `guard_bash.py`, `guard_paths.py`) → `ck guard`, Faza 3
- [x] fakty o repo (`core/factory/facts.py`, `profile.py`, `repo_init.py`) → `ck init --facts`, `/ck:init`, Faza 4
- [x] `/tf`, `/tf-init` (`core/skills/tf`, `tf-init`) → `/ck`, `/ck:init`, Faza 4
- [x] bezpieczeństwo agenta, instrukcje (`core/skills/core-agent-security`, `core-agent-instructions`) → blok w `AGENTS.md`, Faza 3
- [x] wydania (`scripts/release.py`, `core-semver`) → narzędzia repo, Faza 0

Uwaga o formatach: pliki pisane przez maszynę (manifest, lock, stan) i ustawienia są w JSON (biblioteka standardowa, schematy, przewidywalne diffy). YAML jest jednak potrzebny do odczytu frontmattera `SKILL.md` (audyt i widoczność skilli), więc rdzeń dołącza PyYAML jak `tf` (`_vendor`, tylko `safe_load`) albo ma mały parser frontmattera; decyzja: dołączony PyYAML (ADR-0005). TOML: komendy Gemini i pliki Codex rdzeń generuje, ale `ck info` musi czytać konfigurację użytkownika Codex (`~/.codex/config.toml`: zaufanie projektu i zgody na hooki). Python 3.10 nie ma `tomllib`, więc rdzeń dołącza `tomli` (to samo, co `tomllib` w 3.11, czysty Python, licencja MIT) albo pyta `codex app-server`; decyzja: dołączony `tomli` (ADR-0005).
