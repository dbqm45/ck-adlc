# Moduły

Moduł dokłada do harnessu skille, komendy i agentów (później ustawienia). Rdzeń go pobiera, sprawdza, przypina
i generuje jego pliki we wszystkich narzędziach; niczego z modułu nie uruchamia. Decyzje:
[ADR-0003](adr/0003-format-modulu.md) (format), [ADR-0008](adr/0008-wspolne-repo-modulow.md) (wspólne repo).
Moduły organizacji: [dbqm45/ck-adlc-modules](https://github.com/dbqm45/ck-adlc-modules) (docelowo `<org>/ck-adlc-modules`).

## Komendy

| Komenda | Co robi |
| --- | --- |
| `ck module list` | moduły z wersją, zakresem, źródłem i stanem (kod `1`, gdy coś trzeba doinstalować) |
| `ck module available` | moduły z katalogu (`modules.catalog`): najnowsza wersja, opis, stan w tym repo, zgoda `modules.sources` i gotowe `ck module add` (sieć) |
| `ck module add <źródło>` | pobiera, sprawdza, pokazuje audyt i uprawnienia, przypina i generuje pliki |
| `ck module remove <nazwa>` | wyłącza moduł i usuwa jego pliki (z kopią; `ck update --rollback` cofa) |
| `ck module update [<nazwa>]` | przechodzi na najnowszy tag z tym samym prefiksem (`module-hello/v*`) albo nową treść gałęzi |
| `ck module check <katalog>` | sprawdzenie modułu bez instalacji (CI repo modułów) |

Flagi: `--project` (domyślnie: `adlc.config.json` i `adlc.lock.json`), `--me` (tylko Ty w tym repo:
`.ck-adlc/me.json` i `.ck-adlc/me.lock.json`), `--yes` (zgoda na uprawnienia i ostrzeżenia audytu),
`--dry-run`, `--json`.

## Źródła

| Źródło | Przykład | Kiedy |
| --- | --- | --- |
| katalog w repo git | `github:dbqm45/ck-adlc-modules/module-hello@module-hello/v0.1.0` | moduły organizacji i zespołów |
| osobne repo modułu | `github:zespol/module-x/.@v1.0.0` | moduł z własnym repo |
| ścieżka w repo projektu | `./tools/module-x` | moduł żyje razem z projektem |
| ścieżka poza repo | `../module-x` z `--me` | praca nad modułem u siebie |

- Adres repo: `CK_GIT_BASE` (jak przy polityce organizacji), domyślnie `https://github.com/`.
- `modules.sources` ogranicza źródła, gdy ustawi je organizacja albo projekt (lista `narrow`), np.
  `git:github.com/<org>/ck-adlc-modules/*`. Ścieżka lokalna to `path:<ścieżka bezwzględna>`.
- Projekt przyjmuje tylko źródło, które zespół zobaczy: repo git albo ścieżkę w repo projektu.

## Przypięcie i zespół

`ck module add` zapisuje w locku źródło, wersję, commit i sumę treści:

```json
{"modules": {"module-hello": {"source": "github:…/module-hello@module-hello/v0.1.0", "version": "0.1.0",
                              "sha256": "05a7…", "commit": "0ac8…"}}}
```

- Treść leży w `~/.ck-adlc/cache/modules/<suma>.json` i w `.ck-adlc/modules/<nazwa>/` (poza gitem).
- Członek zespołu po `git pull` widzi w `ck info` „nieaktualny (ck update)”; `ck install` albo `ck update` pobiera
  dokładnie przypięty commit i sprawdza sumę. Inna treść pod tą samą wersją to błąd, nie cicha zmiana.
- `ck module update` zmienia przypięcie tylko po sprawdzeniu nowej wersji (audyt, uprawnienia).
- Moduł z `modules.required` (projekt albo organizacja) jest problemem w `ck info`, dopóki go nie ma, i nie da się
  go wyłączyć.

## Sprawdzenia przy dodaniu

1. **Manifest** `ck-module.json`: `name` (`module-…`), `version` (SemVer), `type`, `core` (zakres wersji rdzenia,
   np. `>=0.1 <1.0`), `requires`, `provides.skills` (wzorce katalogów z `SKILL.md`), `provides.commands`,
   `provides.agents` (wzorce plików, np. `agents/*.md`), `permissions` (`network`, `env`, `timeoutSec`).
2. **Skille**: nazwa z prefiksem `ck-`, `name` równe nazwie katalogu, `description` do 1024 znaków.
   **Agenci** (format: [plan, sekcja 9a](plan.md); pliki narzędzi: [adapters.md](adapters.md#agenci-modułów)):
   `name` bez prefiksu i równe nazwie pliku (w narzędziu `ck-<name>`), `description` do 1024 znaków, `tier`
   (`fast`, `std`, `deep`), `skills` (`ck-…`), `capabilities` (`read`, `edit`, `shell`, `web`, `mcp:<serwer>`;
   `read` jest zawsze), `invocation` (`auto`, `explicit`), niepusta instrukcja. Inne pola są pomijane z uwagą.
3. **Komendy**: `commands/<nazwa>.md` z `description`; nazwa nie może być komendą rdzenia (`ck`, `help`, `init`,
   `module`). W narzędziu: `/ck:<nazwa>` (Codex `$ck:<nazwa>`, Copilot `/ck-<nazwa>`).
4. **Kolizje**: ten sam skill albo komenda w dwóch modułach, komenda `x` i skill `ck-x` (Codex i Copilot dostają
   komendę jako skill `ck-x`), ten sam agent w dwóch modułach, brak modułu z `requires`, skill agenta spoza
   rdzenia, modułu i jego `requires`.
5. **Audyt** (z `tf` `skill_audit.py`): `high` to odmowa (instrukcje omijające zasady, pobranie kodu z sieci do
   powłoki, dostęp do kluczy, niewidoczne znaki, sieć w skrypcie bez `permissions.network`); `medium` (plik
   binarny, wykonanie kodu w locie, długi base64, hooki we frontmatterze, szerokie `allowed-tools`, agent z powłoką
   i siecią) wymaga zgody.
6. **Uprawnienia**: `permissions.network` i `permissions.env` człowiek zatwierdza (`--yes` albo pytanie).

## Katalog modułów

`modules.catalog` wskazuje repo z modułami, zwykle wspólne repo organizacji ([ADR-0008](adr/0008-wspolne-repo-modulow.md)):

```json
{ "modules": { "catalog": ["github:<org>/ck-adlc-modules"] } }
```

`ck module available` czyta tagi `module-<nazwa>/vX.Y.Z` (`git ls-remote`), pobiera manifest najnowszej wersji
każdego modułu i pokazuje go z gotową komendą `ck module add`. Katalog tylko pokazuje: o tym, skąd wolno
instalować, decyduje `modules.sources`, a moduł spoza niej jest oznaczony. Z tego korzysta `/ck:module` w
narzędziu agentowym: lista, opis wybranego modułu i włączenie na prośbę użytkownika.

Agent nie zmienia modułów bez człowieka: `ck module add|remove|update`, `ck config set|unset`, `ck install`,
`ck update` i `ck uninstall` uruchomione przez agenta zawsze wymagają zgody człowieka w narzędziu
([security.md](security.md)); podgląd z `--dry-run` przechodzi.

## Skille widoczne tylko z nazwy

Narzędzia wczytują opisy wszystkich skilli do kontekstu modelu. Gdy moduł ma dużo skilli wywoływanych tylko
z komend albo z innych skilli, `skills.nameOnlyPrefixes` skraca ich opisy:

```json
{ "skills": { "nameOnlyPrefixes": ["sdd-"] } }
```

Skill `ck-sdd-plan` (prefiks pasuje z `ck-` albo bez) dostaje wtedy krótki, stały opis ("wywołuj tylko z
nazwy"), a pełny opis przechodzi na początek treści skilla. Model nie sięgnie po taki skill sam z siebie, ale
użyje go, gdy wskaże go użytkownik, komenda albo inny skill. Zmiana działa po `ck update`.

## Ustawienia modułu

Moduł deklaruje swoje ustawienia schematem w tym samym formacie co schemat rdzenia:

```json
// ck-module.json
{ "provides": { "config": { "schema": "config.schema.json" } } }
```

```json
// config.schema.json
{
  "ticketPrefix": { "type": "string", "default": "ABC", "help": "prefiks numerów zadań" },
  "review.mode": {
    "type": "string", "choices": ["off", "light", "full"], "default": "light", "tighten": true,
    "help": "przegląd zmian; osoba może tylko zaostrzyć"
  },
  "labels": { "type": "list", "default": ["bug", "story"], "narrow": true, "help": "dozwolone typy zadań" }
}
```

- Klucze modułu leżą w jego przestrzeni: nazwa bez `module-`. `module-workflow` daje `workflow.ticketPrefix`,
  `workflow.review.mode`, `workflow.labels`. Moduł, którego przestrzeń to klucz rdzenia (`module-safety`,
  `module-modules`…), z ustawieniami jest odrzucany.
- Pola klucza: `type` (`list`, `string`, `bool`, `object`), `default`, `help` (wymagane) oraz `choices`,
  `items`, `narrow`, `tighten`, `grow`, `projectOnly` z tym samym znaczeniem co w rdzeniu
  ([org-settings.md](org-settings.md)). `fixed` ma tylko rdzeń: minimum bezpieczeństwa nie pochodzi z modułu.
  Wartości domyślne są w schemacie; osobnego pliku `defaults` nie ma.
- Klucze modułu przechodzą przez te same warstwy co klucze rdzenia: organizacja (`defaults`, `enforced`),
  projekt (w tym `locked`), osoba. `ck config set workflow.ticketPrefix SHOP --project` sprawdza je tak samo.
  Wartość domyślna ma w `ck config` źródło `moduł module-workflow`.
- `ck` czyta schematy z kopii modułów w repo (`.ck-adlc/modules/<nazwa>/`), bez sieci. Po `ck module remove`
  klucze modułu znikają, a wpisy, które zostały w ustawieniach, są ostrzeżeniem z podpowiedzią.
- Moduł czyta swoje ustawienia w czasie działania: `ck config workflow --json` (skill albo komenda może to
  polecić agentowi). Pole `value` każdego klucza to wartość po scaleniu warstw.
- `ck module check <katalog>` sprawdza schemat: znane pola, typ wartości domyślnej, `choices` przy `tighten`,
  nazwy kluczy (człony z małej litery rozdzielone kropkami).
