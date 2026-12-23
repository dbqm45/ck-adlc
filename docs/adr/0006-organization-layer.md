# ADR-0006: Warstwa organizacji w rdzeniu, wskazywana przez `extends`

Stan: przyjęte, 18 gru 2026; krok 1, krok 2 i ochrona polityki zrealizowane 18 gru 2026. Zmienia ADR-0004 (warstwy ustawień) i ADR-0003 (`type: org` w formacie modułu).

## Kontekst

ADR-0004 odkładał warstwę organizacji do modułu `type: org`. Moduł włącza jednak projekt albo osoba, więc
o tym, czy zainstalować ograniczenia, decydowałby sam ograniczany: `ck module remove` usuwałby granice
organizacji. Bez warstwy organizacji projekt może dziś poluzować guardy i listę modeli; organizacja niczego
nie wymusza. Potrzebne są ustawienia, które organizacja uznaje za konieczne (dostawcy i modele, źródła modułów,
minimum guardów), a które nie spowalniają codziennej pracy.

## Decyzja

1. **Warstwa organizacji jest w rdzeniu**, między rdzeniem a projektem: rdzeń → organizacja → projekt → osoba.
2. **Projekt wskazuje plik polityki kluczem `extends`** w `adlc.config.json` (wzór: `extends` w tsconfig i ESLint,
   presety Renovate, `uses` w GitHub Actions). Ten sam format pliku na starcie i docelowo; zmienia się tylko
   odwołanie:
   - krok 1: ścieżka w repo, np. `"extends": "./adlc.org.json"`;
   - krok 2: inne repo z przypiętą wersją, np. `"extends": "github:circlek-global/ck-adlc-policy/org.json@v1"`.
3. **Plik polityki** ma sekcje `defaults` (zalecenia, projekt i osoba mogą zmienić) i `enforced` (granice):
   - listy `narrow` (`models.allowed`, `modules.sources`): niższe warstwy tylko zawężają;
   - `tighten` (`safety.guards.*`): wartość to minimum także dla projektu;
   - `grow` (`modules.required`): niższe warstwy mogą tylko dopisać;
   - obiekty (`models.tiers`): podane części są zablokowane;
   - pozostałe klucze: zablokowane dla projektu i osoby;
   - klucze `fixed` rdzenia są poza zasięgiem także organizacji; `locked` nie jest kluczem organizacji.
4. **Naruszenie `enforced` to problem** (`ck info` kod 1, `ck config set` odmawia z wyjaśnieniem); wartość
   z niższej warstwy jest pomijana, więc praca toczy się dalej z wartością organizacji.
5. **Wymuszanie przez zarządzanie repo, nie przez maszynę.** Odwołanie siedzi w repo, więc projekt może je usunąć.
   Zalecany sposób: CODEOWNERS na `adlc.config.json` (zmianę `extends` zatwierdza zespół platformy) i wymagany
   check w CI z `ck info` (kod 1 przy braku polityki albo naruszeniu). Plik zarządzany na maszynach (MDM) może
   później wskazywać to samo odwołanie, bez zmiany formatu.
6. **Krok 2 (zdalne źródło):** pobieranie tylko w `ck install` i `ck update` (git, płytkie pobranie jednego
   commita, istniejące poświadczenia; adres z `CK_GIT_BASE`, domyślnie GitHub), kopia w `~/.ck-adlc/cache/org/`,
   przypięcie `{extends, commit, sha256}` w `adlc.lock.json`. `ck install` honoruje przypięcie (pobiera przypięty
   commit, gdy brak kopii), `ck update` sprawdza wersję ponownie i pokazuje różnice. Błąd sieci nie przerywa komendy. Komendy i guardy czytają tylko kopię lokalną: działają offline i nie zwalniają pracy.
   Moduły (Faza 2) używają tego samego zapisu źródła, `CK_GIT_BASE` i locka; katalog pobierają przez `src/ck/modules.py`.
7. **Ochrona polityki zdalnej.** Plik w repo zostaje edytowalny (tryb przygotowania). Polityka `github:` jest
   jednokierunkowa: gdy lock ją przypina, a `extends` jej nie wskazuje (plik w repo, inne repo, brak), obowiązuje
   dalej przypięta polityka, `ck info` zgłasza problem `org-detached`, a `install`/`update` odmawiają bez
   `--detach-org`. Zmiana wersji albo ścieżki w tym samym repo organizacji przechodzi zwykłym `ck update`.
   Ręczne zmiany locka i kopii wykrywa w CI `ck info --verify-org` (sieć: suma, commit zgodny z wersją, dla
   gałęzi przynależność do historii). Usunięcie polityki razem z przypięciem wykrywa `ck info --require-org`
   uruchamiane z workflow organizacji, którego projekt nie edytuje. Maszyna developera nie jest granicą
   zaufania; jest nią repo (review, wymagane checki).

## Konsekwencje

- `type: org` znika z formatu modułu i ze szkicu modułów (`module-org`). Treść organizacji (firmowe skille,
  szablony) to zwykły moduł; polityka może go wymagać przez `modules.required`.
- `ck config` i `ck info` pokazują warstwę `organizacja`, plik polityki i klucze wymuszone.
- Wzór pliku: [docs/examples/adlc.org.json](../examples/adlc.org.json). Opis dla użytkowników: [docs/org-settings.md](../org-settings.md).
