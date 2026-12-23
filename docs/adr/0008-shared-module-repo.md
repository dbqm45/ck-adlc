# ADR-0008: Moduły organizacji we wspólnym repo, wersje per moduł

Stan: przyjęte, 18 gru 2026. Uzupełnia ADR-0003 (format modułu).

## Kontekst

Moduł to katalog z `ck-module.json` (ADR-0003). Trzeba zdecydować, gdzie żyją moduły organizacji: każdy we
własnym repo czy wszystkie w jednym. Osobne repo to osobne CI, CODEOWNERS i ochrona gałęzi dla każdego modułu;
odwołanie `github:właściciel/repo/ścieżka@wersja` (ADR-0006) wskazuje już katalog w repo, nie całe repo.

## Decyzja

1. **Moduły organizacji są w jednym repo** `<org>/ck-adlc-modules`, każdy w katalogu `module-<nazwa>/`.
2. **Wersje per moduł**: tagi `module-<nazwa>/vX.Y.Z` i `CHANGELOG.md` w katalogu modułu. Wydanie jednego modułu
   nie zmienia wersji pozostałych; skrypt wydań dostaje tryb dla jednego katalogu.
3. **Odwołanie**: `ck module add github:<org>/ck-adlc-modules/module-sdd@module-sdd/v1.2.0`, a w `adlc.lock.json`
   przypięty commit i suma treści katalogu (jak przy polityce organizacji).
4. **`ck module add` obsługuje oba układy**: katalog we wspólnym repo i osobne repo (moduły zespołów i zewnętrzne).
5. **`modules.sources` dopasowuje także ścieżkę w repo**: `git:github.com/<org>/*` obejmuje całą organizację,
   `git:github.com/<org>/ck-adlc-modules/*` tylko wspólne repo.
6. **Polityka organizacji zostaje w osobnym repo** (`<org>/ck-adlc-policy`): inni właściciele, inny rytm zmian,
   a `ck info --require-org` sprawdza dokładnie repo i plik.

## Konsekwencje

- DevOps zakłada jedno repo z jednym CI; testy konformancji idą na wszystkich modułach naraz, zmiana kilku modułów
  to jeden PR.
- GitHub nadaje zapis do całego repo: właścicieli modułów wyznacza CODEOWNERS per katalog i wymagane review,
  nie uprawnienia repo.
- `ck` pobiera tylko wskazany tag i katalog (`git fetch --depth 1`), więc rozmiar repo nie spowalnia instalacji.
