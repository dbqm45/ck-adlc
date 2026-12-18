# Ustawienia ck-adlc: warstwy, polityka organizacji i klucze

Ten dokument opisuje, jak ustawić ck-adlc na poziomie organizacji, projektu i osoby, jak działa polityka organizacji (`extends`) i jakie klucze ustawień istnieją. Decyzje projektowe są w [ADR-0004](adr/0004-warstwy-ustawien.md) i [ADR-0006](adr/0006-warstwa-organizacji.md).

## W skrócie

- Ustawienia są w czterech warstwach: **rdzeń → organizacja → projekt → osoba**. Niższa warstwa zmienia wyższą, chyba że wyższa to zablokowała.
- **Organizacja** publikuje plik polityki, a projekt wskazuje go kluczem `extends` w `adlc.config.json`, np. `"extends": "github:acme/ck-adlc-policy/org.json@v1"`.
- Polityka ma dwie sekcje: **`defaults`** (zalecenia, które projekt i osoba mogą zmienić) i **`enforced`** (granice, których projekt ani osoba nie obejdą).
- `ck config` pokazuje każdą wartość i warstwę, z której pochodzi; `ck info` zgłasza naruszenia (kod `1`, nadaje się na check w CI).
- Polityka z GitHuba jest pobierana tylko w `ck install` i `ck update`, przypinana w `adlc.lock.json` i czytana z kopii lokalnej. Codzienna praca nie czeka na sieć.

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
| `grow` | po `enforced` organizacji niższe warstwy mogą tylko dopisać elementy | `modules.required` |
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

### Jak wymusić, że projekt używa polityki

Odwołanie `extends` jest w repo projektu, więc projekt technicznie może je usunąć. Zamiast blokować maszyny developerów, wymuszaj to zasadami repo:

1. **CODEOWNERS:** zmiany `extends` i przypięcia zatwierdza zespół platformy.

   ```
   /adlc.config.json  @<organizacja>/<zespół-platformy>
   /adlc.lock.json    @<organizacja>/<zespół-platformy>
   ```

2. **Wymagany check w CI:** `ck info` kończy się kodem `1`, gdy polityki brakuje, nie jest pobrana albo projekt ją narusza. Przykład kroku GitHub Actions:

   ```yaml
   - name: ck-adlc
     run: |
       curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
       ck install --yes
       ck info
   ```

   Poświadczenia gita w CI muszą mieć dostęp do repo polityki, jeśli jest prywatne.

## 5. Klucze ustawień

| Klucz | Typ | Domyślnie | Reguła | Kto ustawia | Do czego | Działa od |
| --- | --- | --- | --- | --- | --- | --- |
| `adapters` | lista: `claude`, `codex`, `gemini`, `copilot` | `["claude"]` | | wszyscy | narzędzia agentowe, dla których `ck` generuje pliki | zapis w manifeście teraz; pliki narzędzi w Fazie 3 |
| `language` | tekst | `"pl"` | | wszyscy | język odpowiedzi w komendach `/ck*` | Faza 4 |
| `modules.enabled` | lista nazw modułów | `[]` | | wszyscy | włączone moduły | Faza 2 |
| `modules.required` | lista nazw modułów | `[]` | `projectOnly`, `grow` | organizacja, projekt | moduły, których osoba nie wyłączy; `ck info` zgłasza brakujące | sprawdzanie w `ck info` teraz; instalacja modułów w Fazie 2 |
| `modules.sources` | lista wzorców źródeł | `["git:github.com/circlek-global/*"]` | `narrow` | wszyscy | skąd wolno instalować moduły | Faza 2 |
| `skills.nameOnlyPrefixes` | lista prefiksów | `[]` | | wszyscy | skille widoczne dla modelu tylko z nazwy (bez opisu w katalogu) | Faza 2 |
| `models.tiers` | obiekt `{adapter: {fast, std, deep}}` | `{}` | części można zablokować | wszyscy | które modele odpowiadają poziomom `fast`, `std`, `deep` w każdym narzędziu | Faza 3 |
| `models.allowed` | lista wzorców nazw modeli | `["*"]` | `narrow` | wszyscy | dozwolone modele (np. tylko zatwierdzeni dostawcy) | Faza 3 |
| `safety.secretScan` | `true` / `false` | `true` | `fixed` | nikt | skan sekretów w `pre-commit`; fałszywe trafienia przez listę wyjątków, nie przez wyłączenie | Faza 3 |
| `safety.guards.bash` | `allow` < `ask` < `deny` | `"ask"` | `tighten` | wszyscy (osoba tylko zaostrza) | co guard robi z ryzykownym poleceniem powłoki | Faza 3 |
| `safety.guards.paths` | `allow` < `deny-outside-repo` | `"deny-outside-repo"` | `tighten` | wszyscy (osoba tylko zaostrza) | czy agent może pisać poza repo | Faza 3 |
| `locked` | lista kluczy albo prefiksów | `[]` | `projectOnly` | projekt | klucze, których osoba nie zmienia | teraz |

"Działa od" mówi, kiedy klucz zaczyna sterować zachowaniem. Wszystkie klucze już dziś są sprawdzane (typ, reguły, blokady) i widoczne w `ck config`, więc politykę można przygotować wcześniej.

Klucz spoza tej tabeli to ostrzeżenie `nieznany klucz (pomijam)`. Moduły (Faza 2) dołożą własne klucze przez swój schemat.

## 6. Diagnoza

| Komunikat (`ck info`, `ck config`) | Znaczenie | Co zrobić |
| --- | --- | --- |
| `extends: polityka … nie jest jeszcze pobrana; uruchom ck update` | nowe albo zmienione odwołanie | `ck update` |
| `extends: brak lokalnej kopii polityki … uruchom ck install` | lock jest, kopii nie ma (nowa maszyna, CI) | `ck install --yes` |
| `nie pobrałem …` | brak dostępu albo zła wersja | `git ls-remote <adres>`; sprawdź `@wersja` i `CK_GIT_BASE` |
| `wersja polityki nieprzypięta` (ostrzeżenie) | `@main` albo brak wersji | użyj tagu albo SHA |
| `… ustawione przez organizację (enforced w pliku polityki)` | projekt albo osoba obchodzi `enforced` | usuń wartość albo uzgodnij zmianę polityki |
| `lista może się tylko zwężać; poza listą wyższej warstwy (…)` | wartość spoza listy wyższej warstwy | zawęź listę |
| `minimum organizacji to …` / `osoba może tylko zaostrzyć` | poluzowany guard | wybierz wartość ostrzejszą |
| `klucz zablokowany przez projekt (locked)` | osoba zmienia klucz z `locked` | zmiana przez projekt |
| `klucz stały rdzenia` | próba zmiany `safety.secretScan` | nie da się; wyjątki dla fałszywych trafień przez listę wyjątków |

Kody wyjścia: `0` OK, `1` problem do naprawy (naruszenie, brak polityki, brak wymaganego modułu), `2` błąd użycia.
