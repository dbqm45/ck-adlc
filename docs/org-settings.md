# Ustawienia ck-adlc: warstwy, polityka organizacji i klucze

Ten dokument opisuje, jak ustawić ck-adlc na poziomie organizacji, projektu i osoby, jak działa polityka organizacji (`extends`) i jakie klucze ustawień istnieją. Decyzje projektowe są w [ADR-0004](adr/0004-warstwy-ustawien.md) i [ADR-0006](adr/0006-warstwa-organizacji.md).

## W skrócie

- Ustawienia są w czterech warstwach: **rdzeń → organizacja → projekt → osoba**. Niższa warstwa zmienia wyższą, chyba że wyższa to zablokowała.
- **Organizacja** publikuje plik polityki, a projekt wskazuje go kluczem `extends` w `adlc.config.json`, np. `"extends": "github:acme/ck-adlc-policy/org.json@v1"`.
- Polityka ma dwie sekcje: **`defaults`** (zalecenia, które projekt i osoba mogą zmienić) i **`enforced`** (granice, których projekt ani osoba nie obejdą).
- `ck config` pokazuje każdą wartość i warstwę, z której pochodzi; `ck info` zgłasza naruszenia (kod `1`, nadaje się na check w CI).
- Polityka z GitHuba jest pobierana tylko w `ck install` i `ck update`, przypinana w `adlc.lock.json` i czytana z kopii lokalnej. Codzienna praca nie czeka na sieć.
- Plik polityki w repo projektu można edytować (na czas przygotowania). Polityki z repo organizacji nie da się lokalnie zmienić ani odłączyć; ręczne obejścia wykrywa `ck info --verify-org` / `--require-org` w CI.

## 1. Warstwy i pliki

| # | Warstwa | Plik | Kto ustawia | W gicie |
| --- | --- | --- | --- | --- |
| 1 | rdzeń | `schema.json` w pakiecie `ck` | autorzy ck-adlc | - |
| 2 | organizacja | plik polityki wskazany przez `extends` (sekcje `defaults` i `enforced`) | zespół platformy | w repo polityki albo w repo projektu |
| 3 | projekt | `adlc.config.json` w korzeniu repo | zespół projektu | tak, w trybie zespołowym |
| 4 | osoba | `~/.ck-adlc/config.json` (wszystkie repo), potem `.ck-adlc/me.json` (tylko to repo) | programista | nie |

Wartość końcowa klucza powstaje przez nałożenie warstw od 1 do 4. Obiekty są scalane głęboko, a wartości proste i listy są zastępowane, z wyjątkami opisanymi w sekcji 3 (reguły kluczy) i w sekcji 4 (`enforced`).

## 2. Jak ustawić wartość

### Komendą `ck config`

```bash
ck config                                  # wszystkie klucze: wartość, warstwa, oznaczenia
ck config safety                           # klucze zaczynające się od "safety."
ck config --json                           # to samo jako JSON (np. do skryptów)
```

```bash
ck config set language en                  # osoba, wszystkie repo (~/.ck-adlc/config.json)
ck config set language en --me             # osoba, tylko to repo (.ck-adlc/me.json)
ck config set models.allowed "claude-*,gpt-*" --project   # projekt (adlc.config.json)
ck config unset language --me              # usuwa wartość z warstwy
```

Wartość jest czytana jako JSON, a gdy to się nie uda, jako tekst. Listy można podać po przecinku (`a,b,c`) albo jako JSON (`'["a","b"]'`), obiekty jako JSON (`'{"claude": {"deep": "opus"}}'`).

`ck config set` sprawdza zapis tymi samymi regułami co odczyt. Jeśli wartość zostałaby pominięta (klucz zablokowany, lista poszerzona, guard poluzowany), zapis jest odrzucany z wyjaśnieniem, np.:

```
✗ safety.guards.bash: minimum organizacji to 'ask'; dozwolone: ['ask', 'deny']
```

Warstwy organizacji nie ustawia się komendą: plik polityki edytuje zespół platformy w swoim repo.

### Edycją pliku

Pliki ustawień to zwykły JSON z kluczami zagnieżdżonymi według kropek. `safety.guards.bash` to:

```json
{ "safety": { "guards": { "bash": "deny" } } }
```

Przykład `adlc.config.json`:

```json
{
  "extends": "github:acme/ck-adlc-policy/org.json@v1",
  "adapters": ["claude", "codex"],
  "language": "pl",
  "modules": { "enabled": ["module-review"], "required": ["module-review"] },
  "models": { "allowed": ["claude-*"] },
  "locked": ["models.allowed", "safety"]
}
```

Po ręcznej edycji uruchom `ck config` albo `ck info`, żeby zobaczyć wynik i ewentualne naruszenia.

## 3. Reguły kluczy

Każdy klucz w schemacie ma typ i może mieć jedną z reguł:

| Reguła | Co znaczy | Klucze |
| --- | --- | --- |
| `fixed` | klucz stały rdzenia (minimum bezpieczeństwa); nie zmienia go żadna warstwa, także organizacja | `safety.secretScan` |
| `narrow` | lista wzorców, która może się tylko zwężać. Wartość domyślna (rdzeń, `defaults` organizacji) niczego nie ogranicza. Pierwsza warstwa ponad osobą, która ją ustawi (`enforced` organizacji albo projekt), wyznacza listę; każda niższa tylko ją zawęża. Osoba zawsze tylko zawęża | `models.allowed`, `modules.sources` |
| `tighten` | wybór z uporządkowanej listy (od najluźniejszej do najostrzejszej). Osoba wybiera tylko wartość ostrzejszą niż bieżąca; wartość z `enforced` organizacji to minimum także dla projektu | `safety.guards.bash`, `safety.guards.paths` |
| `grow` | po `enforced` organizacji niższe warstwy mogą tylko dopisać elementy | `modules.required`, `modules.catalog` |
| `projectOnly` | klucza nie ustawia osoba (tylko organizacja albo projekt) | `modules.required`, `locked` |

Wzorce w listach `narrow` używają `*` (dowolny ciąg), `?` (jeden znak) i `[...]`. Pojedyncze `*` znaczy "wszystko". Wzorzec w niższej warstwie przechodzi tylko wtedy, gdy jest dosłownie taki sam jak w wyższej: `claude-sonnet-4-*` nie poszerza `claude-sonnet-4-?`. Zwykła nazwa przechodzi, gdy pasuje do wzorca wyższej warstwy (`claude-opus` mieści się w `claude-*`).

**Blokady projektu (`locked`).** Projekt wpisuje do `locked` klucze albo prefiksy kluczy, których osoba nie zmienia: `"locked": ["language", "safety"]` blokuje `language` i wszystkie klucze `safety.*`. W kluczu-obiekcie można zablokować część: `"locked": ["models.tiers.claude"]`.

## 4. Polityka organizacji (`extends`)

### Plik polityki

```json
{
  "name": "Acme",
  "description": "Polityka ck-adlc dla zespołów Acme.",
  "defaults": {
    "language": "pl",
    "models": { "tiers": { "claude": { "fast": "haiku", "std": "sonnet", "deep": "opus" } } }
  },
  "enforced": {
    "models": { "allowed": ["claude-*", "gpt-*", "gemini-*"] },
    "modules": { "sources": ["git:github.com/acme/*"], "required": ["module-security"] },
    "safety": { "guards": { "bash": "ask", "paths": "deny-outside-repo" } }
  }
}
```

Dozwolone sekcje: `name`, `description`, `$schema`, `defaults`, `enforced`. Inna sekcja to ostrzeżenie w `ck info`. Wzór: [examples/adlc.org.json](examples/adlc.org.json).

- **`defaults`**: wartości zalecane. Zastępują wartości domyślne rdzenia; projekt i osoba mogą je zmienić. Listy `narrow` z `defaults` niczego nie ograniczają.
- **`enforced`**: granice. Co dokładnie znaczy wymuszenie, zależy od reguły klucza:

| Klucz w `enforced` | Skutek dla projektu i osoby |
| --- | --- |
| lista `narrow` (`models.allowed`, `modules.sources`) | mogą ją tylko zawęzić |
| `tighten` (`safety.guards.*`) | wartość organizacji to minimum; można wybrać ostrzejszą |
| `grow` (`modules.required`) | mogą tylko dopisać moduły |
| obiekt (`models.tiers`) | podane części są zablokowane; resztę można ustawić |
| każdy inny klucz | wartość zablokowana |

Organizacja nie zmienia kluczy `fixed` i nie używa `locked` (blokuje przez `enforced`). Plik polityki nie może mieć własnego `extends`.

Gdy projekt albo osoba próbuje obejść `enforced`, ich wartość jest pomijana i obowiązuje wartość organizacji, więc praca toczy się dalej. Naruszenie jest zgłaszane jako problem: `ck info` kończy się kodem `1`, a `ck config set` odmawia zapisu.

### Skąd brać politykę

**Plik w repo projektu** (na start, do wypróbowania):

```json
{ "extends": "./adlc.org.json" }
```

Ścieżka jest względna do korzenia repo i musi w nim zostać (`../` poza repo jest odrzucane).

**Plik w innym repo na GitHubie** (docelowo):

```json
{ "extends": "github:<właściciel>/<repo>/<ścieżka do pliku>@<wersja>" }
{ "extends": "github:acme/ck-adlc-policy/org.json@v1" }
{ "extends": "github:acme/ck-adlc-policy/teams/payments.json@3f2c9a1d0e4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d" }
```

`<wersja>` to tag, gałąź albo pełny SHA commita. Zalecany jest tag albo SHA. Gałąź (`@main`) albo brak `@wersja` działa, ale `ck info` ostrzega, że wersja nie jest przypięta: zmiana w repo polityki trafi do projektu przy najbliższym `ck update` bez zmiany odwołania.

Tag głównej wersji (`@v1`) jest ruchomy, jak w GitHub Actions: repo polityki przesuwa go na najnowsze wydanie `v1.x.y`. Projekt dostaje wtedy nowe wydania tej linii przy `ck update` (z różnicami do review), a na `v2`, czyli zmianę zawężającą granice, przechodzi świadomie. Tag pełnej wersji (`@v1.2.0`) się nie przesuwa.

Inne źródła (`https:`, `git:`) nie są obsługiwane; `ck info` mówi to wprost.

### Jak działa pobieranie

1. **`ck install`** czyta `extends`. Jeśli `adlc.lock.json` ma już przypięcie dla tego odwołania, używa go:
   - jest kopia lokalna o tej sumie: nic nie pobiera;
   - nie ma kopii (nowa maszyna, CI): pobiera **przypięty commit**, nawet jeśli tag albo gałąź poszły dalej, i sprawdza sumę.

   Bez przypięcia pobiera wskazaną wersję i ją przypina.
2. **`ck update`** zawsze sprawdza wersję ponownie. Gdy treść się zmieniła, pokazuje różnice i zapisuje nowe przypięcie:

   ```
   polityka organizacji: nowa wersja github:acme/ck-adlc-policy/org.json@v2 @ 2b1042c554b9
       --- org.json (przypięta)
       +++ org.json (nowa)
       @@ -4,7 +4,8 @@
              "allowed": [
       -        "claude-*"
       +        "claude-*",
       +        "gemini-*"
              ]
   ```

   `ck update --dry-run` pokazuje różnice bez zapisu; `ck update --rollback` przywraca poprzednie przypięcie.
3. **Przypięcie** jest w `adlc.lock.json`:

   ```json
   { "lockVersion": 1, "modules": {}, "org": { "extends": "github:acme/ck-adlc-policy/org.json@v1",
     "commit": "<sha commita>", "sha256": "<suma treści>" } }
   ```

   W trybie zespołowym ten plik jest w gicie, więc zmiana polityki w projekcie przechodzi przez PR. W trybie prywatnym jest lokalny (w `.git/info/exclude`).
4. **Kopia lokalna** leży w `~/.ck-adlc/cache/org/<sha256>.json`. `ck config`, `ck info` i guardy czytają tylko ją, bez sieci. Kopia o niezgodnej sumie jest ignorowana (`ck install` pobierze ją ponownie).
5. **Błąd sieci albo dostępu** nie przerywa `ck install` ani `ck update`: komenda wypisuje powód, zostaje poprzednie przypięcie, a `ck info` zgłasza brak polityki, dopóki nie uda się jej pobrać.

Pobieranie używa `git` (płytkie pobranie jednego commita) i Twoich zwykłych poświadczeń gita. Prywatne repo polityki działa, jeśli działa `git ls-remote` na to repo, np. po `gh auth setup-git` albo z kluczem SSH.

| Zmienna | Co zmienia | Przykład |
| --- | --- | --- |
| `CK_GIT_BASE` | adres, do którego dokleja się `<właściciel>/<repo>.git` (domyślnie `https://github.com/`) | SSH: `git@github.com:`; GitHub Enterprise: `https://github.acme.com/` |
| `CK_HOME` | katalog osoby (domyślnie `~/.ck-adlc`): ustawienia osoby i kopia polityki | `/tmp/ck-test` |

### Ochrona polityki: co da się zmienić lokalnie

Dwa źródła polityki działają różnie, celowo:

- **Plik w repo (`./adlc.org.json`) jest edytowalny.** To tryb na czas przygotowania: dopóki projekt nie trafi do docelowego repo, a organizacja nie ma repo polityki, zmieniasz plik jak każdy inny. `ck info` oznacza go jako `[plik w repo, edytowalny]`. Można go też odłączyć albo zamienić na `github:…`.
- **Polityka z repo organizacji (`github:…`) jest jednokierunkowa.** Po przypięciu w `adlc.lock.json` nie da się jej zmienić z poziomu projektu ani maszyny developera:

| Próba | Co się dzieje |
| --- | --- |
| zmiana treści kopii w `~/.ck-adlc/cache/org/` | kopia o niezgodnej sumie jest ignorowana; `ck install` pobiera przypiętą wersję ponownie |
| obejście `enforced` w projekcie albo u osoby | wartość pomijana, obowiązuje organizacja; `ck info` kod `1`, `ck config set` odmawia |
| `extends` zmienione na plik w repo, na inne repo albo usunięte | nadal obowiązuje przypięta polityka; `ck info` zgłasza problem `org-detached`, `ck install` i `ck update` odmawiają |
| inna wersja albo ścieżka w **tym samym** repo organizacji (`@v1` → `@v2`) | dozwolone: `ck update` pobiera ją, pokazuje różnice i przypina; zmiana locka idzie do review |
| ręczna zmiana commita albo sumy w `adlc.lock.json` (razem z kopią) | lokalnie bez sieci nie do odróżnienia; wykrywa to `ck info --verify-org` w CI |
| usunięcie `extends` **i** przypięcia z locka | projekt wygląda jak projekt bez polityki; wykrywa to `ck info --require-org` w workflow organizacji |

Odłączenie albo przeniesienie polityki (np. organizacja zmienia repo polityki) jest możliwe tylko jawnie: `ck update --detach-org`. Zmiana `adlc.config.json` i `adlc.lock.json` i tak przechodzi przez review.

Nic, co działa na maszynie developera, nie jest twardą blokadą: ma on dostęp do plików i może je zmienić. `ck` sprawia, że lokalne obejście nie działa po cichu. Gwarancję daje dopiero repo: review i wymagane checki poniżej.

### Jak wymusić politykę w repo

1. **CODEOWNERS:** zmiany `extends` i przypięcia zatwierdza zespół platformy.

   ```
   /adlc.config.json  @<organizacja>/<zespół-platformy>
   /adlc.lock.json    @<organizacja>/<zespół-platformy>
   ```

2. **Check w CI projektu:** `ck info --verify-org` kończy się kodem `1`, gdy polityki brakuje, projekt ją narusza albo przypięcie w locku nie zgadza się z repo organizacji: inna suma, commit spoza wskazanej wersji (dla tagu pełnej wersji i SHA commit musi być dokładnie tym, na który wskazuje wersja; dla gałęzi i ruchomego tagu głównej wersji `@v1` musi należeć do jej historii, a nowszy commit to ostrzeżenie). Tylko `--verify-org` i `--require-org` łączą się z siecią; zwykłe `ck info` działa offline.

   ```yaml
   - name: ck-adlc
     run: |
       curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
       ck install --yes
       ck info --verify-org
   ```

3. **Workflow organizacji:** `ck info --require-org github:<organizacja>/<repo>/<plik>[@<wersja>]` dodatkowo wymaga, żeby projekt dziedziczył dokładnie tę politykę (to samo repo i plik; z `@wersja` także tę wersję). Ten krok powinien żyć w repo organizacji, nie w repo projektu, żeby projekt nie mógł go zmienić. W GitHub służy do tego ruleset organizacji z regułą wymaganego workflow (dostępność zależy od planu GitHub).

Poświadczenia gita w CI muszą mieć dostęp do repo polityki, jeśli jest prywatne. W CI nie ustawiaj `CK_GIT_BASE` z repo projektu: adres repo organizacji powinien pochodzić z konfiguracji organizacji.

## 5. Klucze ustawień

| Klucz | Typ | Domyślnie | Reguła | Kto ustawia | Do czego | Działa od |
| --- | --- | --- | --- | --- | --- | --- |
| `adapters` | lista: `claude`, `codex`, `gemini`, `copilot` | `["claude"]` | | wszyscy | narzędzia agentowe, dla których `ck` generuje pliki | `ck install` bez `--adapter` bierze listę z ustawień (projektu, organizacji, osoby), potem wykryte narzędzia; tryb zespołowy zapisuje wybór w `adlc.config.json`, więc klon repo dostaje te same narzędzia |
| `language` | tekst | `"pl"` | | wszyscy | język odpowiedzi w komendach `/ck*` | Faza 4 |
| `modules.enabled` | lista nazw modułów | `[]` | | wszyscy | włączone moduły (`ck module add` dopisuje) | działa ([modules.md](modules.md)) |
| `modules.required` | lista nazw modułów | `[]` | `projectOnly`, `grow` | organizacja, projekt | moduły, których osoba nie wyłączy; `ck info` zgłasza brakujące | działa |
| `modules.catalog` | lista `github:<właściciel>/<repo>` | `[]` | `grow` | wszyscy | repo z modułami, które `ck module available` i `/ck:module` pokazują do włączenia (zwykle wspólne repo modułów organizacji); nie daje prawa instalacji, to robi `modules.sources` | działa ([modules.md](modules.md#katalog-modułów)) |
| `modules.sources` | lista wzorców źródeł | `["git:github.com/circlek-global/*"]` | `narrow` | wszyscy | skąd wolno instalować moduły; wzorzec obejmuje też ścieżkę w repo, np. `git:github.com/<org>/ck-adlc-modules/*` tylko dla wspólnego repo modułów ([ADR-0008](adr/0008-wspolne-repo-modulow.md)); ścieżka lokalna to `path:…` | działa |
| `skills.nameOnlyPrefixes` | lista prefiksów | `[]` | | wszyscy | skille widoczne dla modelu tylko z nazwy (krótki stały opis w katalogu; [modules.md](modules.md#skille-widoczne-tylko-z-nazwy)) | Faza 2 |
| `models.tiers` | obiekt `{adapter: {fast, std, deep}}` | `{}` | części można zablokować | wszyscy | które modele odpowiadają poziomom `fast`, `std`, `deep` w każdym narzędziu; adapter wpisuje je agentom modułów (`tier`) | działa (agenci) |
| `models.allowed` | lista wzorców nazw modeli | `["*"]` | `narrow` | wszyscy | dozwolone modele (np. tylko zatwierdzeni dostawcy); model agenta spoza listy jest pomijany z uwagą | działa (agenci) |
| `safety.secretScan` | `true` / `false` | `true` | `fixed` | nikt | skan sekretów w `pre-commit`; fałszywe trafienia przez `safety.secretAllow`, nie przez wyłączenie ([security.md](security.md)) | działa |
| `safety.secretAllow` | lista: odcisk `sha256:…` albo wzorzec ścieżki | `[]` | `projectOnly` | organizacja, projekt | wyjątki skanu sekretów (fałszywe trafienia); zmiana idzie do review | działa |
| `safety.guards.bash` | `allow` < `ask` < `deny` | `"ask"` | `tighten` | wszyscy (osoba tylko zaostrza) | co `ck guard bash` robi z ryzykownym poleceniem powłoki (niebezpieczne są odrzucane zawsze) | `ck guard` działa; podpięcie do narzędzi z adapterami |
| `safety.guards.paths` | `allow` < `deny-outside-repo` | `"deny-outside-repo"` | `tighten` | wszyscy (osoba tylko zaostrza) | czy agent może pisać poza repo (pliki z sekretami są chronione zawsze) | `ck guard` działa; podpięcie do narzędzi z adapterami |
| `context.budget` | obiekt `{rulesLines, skillChars: {narzędzie: znaki}}` | `{"rulesLines": 200, "skillChars": {"claude": 8000, "codex": 8000}}` | obiekt (scalany) | wszyscy | budżet warstwy zawsze ładowanej: linie `AGENTS.md` i znaki listy skilli; `module add` odmawia, gdy zmiana go przekracza | teraz (plan działania 1.3) |
| `hooks.maxAttempts` | `"3"` < `"2"` < `"1"` | `"2"` | `tighten` | wszyscy (osoba tylko zaostrza) | ile razy z rzędu hook modułu blokuje zakończenie tury, zanim sprawa trafi do człowieka | `ck hook` (ADR-0011) |
| `locked` | lista kluczy albo prefiksów | `[]` | `projectOnly` | projekt | klucze, których osoba nie zmienia | teraz |

"Działa od" mówi, kiedy klucz zaczyna sterować zachowaniem. Wszystkie klucze już dziś są sprawdzane (typ, reguły, blokady) i widoczne w `ck config`, więc politykę można przygotować wcześniej.

Zainstalowane moduły dokładają własne klucze w swojej przestrzeni (`module-workflow` → `workflow.*`, [modules.md](modules.md#ustawienia-modułu)); organizacja może je ustawiać w `defaults` i `enforced` jak klucze rdzenia. Klucz spoza schematu rdzenia i modułów to ostrzeżenie `nieznany klucz (pomijam)`; klucz w przestrzeni modułu, którego nie ma w repo, dostaje podpowiedź `ck update`.

## 6. Diagnoza

| Komunikat (`ck info`, `ck config`) | Znaczenie | Co zrobić |
| --- | --- | --- |
| `extends: polityka … nie jest jeszcze pobrana; uruchom ck update` | nowe albo zmienione odwołanie | `ck update` |
| `extends: brak lokalnej kopii polityki … uruchom ck install` | lock jest, kopii nie ma (nowa maszyna, CI) | `ck install --yes` |
| `nie pobrałem …` | brak dostępu albo zła wersja | `git ls-remote <adres>`; sprawdź `@wersja` i `CK_GIT_BASE` |
| `polityka organizacji … jest przypięta …, a odwołanie zostało …` (`org-detached`) | `extends` odłączone od repo organizacji; nadal obowiązuje przypięta polityka | przywróć `extends`; przeniesienie polityki: `ck update --detach-org` i review |
| `suma w adlc.lock.json nie zgadza się …` (`--verify-org`) | przypięcie zmienione ręcznie | `ck update` i commit locka |
| `… przypina commit …, a … wskazuje …` / `nie należy do historii` (`--verify-org`) | commit spoza wskazanej wersji | `ck update` i commit locka |
| `jest nowsza wersja polityki` (ostrzeżenie, `--verify-org`) | gałąź polityki poszła do przodu | `ck update` |
| `projekt musi dziedziczyć …` / `wymagana wersja …` (`--require-org`) | projekt bez wymaganej polityki | ustaw `extends` i `ck update` |
| `wersja polityki nieprzypięta` (ostrzeżenie) | `@main` albo brak wersji | użyj tagu albo SHA |
| `… ustawione przez organizację (enforced w pliku polityki)` | projekt albo osoba obchodzi `enforced` | usuń wartość albo uzgodnij zmianę polityki |
| `lista może się tylko zwężać; poza listą wyższej warstwy (…)` | wartość spoza listy wyższej warstwy | zawęź listę |
| `minimum organizacji to …` / `osoba może tylko zaostrzyć` | poluzowany guard | wybierz wartość ostrzejszą |
| `klucz zablokowany przez projekt (locked)` | osoba zmienia klucz z `locked` | zmiana przez projekt |
| `klucz stały rdzenia` | próba zmiany `safety.secretScan` | nie da się; wyjątki dla fałszywych trafień przez listę wyjątków |

Kody wyjścia: `0` OK, `1` problem do naprawy (naruszenie, brak polityki, brak wymaganego modułu), `2` błąd użycia.
