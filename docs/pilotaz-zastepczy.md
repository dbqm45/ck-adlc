# Pilotaż zastępczy

Pilotażu z ludźmi na razie nie ma (brak uczestników). Zamiast niego kryterium Fazy 4 sprawdzamy bez ludzi: przypadki brzegowe przeniesione z testów `tf` (to, co sprawdziło się tam w prawdziwym użyciu) i zautomatyzowana droga uczestnika na prawdziwych publicznych repo. Pilotaż z ludźmi zostaje w planie, gdy znajdą się uczestnicy.

## Co jest sprawdzane

**Przypadki z `tf`** ([tests/test_tf_edges.py](../tests/test_tf_edges.py), rejestr transferu T15). Przeniesione z `test_install_edges.py`, `test_install_update.py`, `test_uninstall.py` i `test_windows_paths.py`:

- ucięty, pusty albo zgubiony manifest;
- lock z konfliktem merge'a;
- pliki tylko do odczytu;
- ścieżka ze spacjami i polskimi literami;
- rollback dwa razy i przy uszkodzonej kopii;
- zabłąkane pliki w katalogu kopii;
- `ck` w podkatalogu;
- klon repo z instalacją zespołową;
- brakujący plik;
- `uninstall` bez instalacji;
- przenośność (ścieżki POSIX, zapis bajtów, linki w testach).

**Droga uczestnika** ([scripts/pilot.py](../scripts/pilot.py), workflow `pilot`). Dziesięć repo przypiętych do commitów: Node (npm, pnpm z turbo, Nx z yarn), Python (dwa), Go, Rust, Java (Maven, Gradle), .NET. Na każdym:

| Krok | Kryterium |
| --- | --- |
| instalacja skryptem startowym | poniżej 5 minut (mierzona w workflow) |
| `ck install` dla czterech narzędzi | działa, bez konfliktów i kolizji |
| `ck info` | bez problemów |
| `ck init --facts` | właściwy stos i komendy test, build, lint |
| typowe polecenia repo przez `ck guard bash` | zero fałszywych blokad |
| ryzykowne polecenia | zatrzymane (odmowa albo pytanie do człowieka) |
| commit z kluczem | zatrzymany przez `pre-commit` |
| `ck update`, `ck uninstall` | repo jak przed instalacją |
| to samo w trybie zespołowym | repo jak przed instalacją |

Uruchomienie lokalne: `python scripts/pilot.py` (ck z `src/`), `--repos express,cobra`, `--ck ck` dla zainstalowanego. Workflow działa na Linuksie, macOS i Windows po zmianach w `src/`, raz w tygodniu i na żądanie; tabela trafia do podsumowania przebiegu.

## Wynik (20 gru 2026)

Przypadki z `tf` znalazły pięć błędów, wszystkie poprawione z testami:

1. Po zgubieniu manifestu (przerwana instalacja albo usunięty uszkodzony manifest, co doradzał komunikat) `ck install` brał pliki ck za pliki człowieka, a `uninstall` zostawiał 14 plików. Teraz ck rozpoznaje swoje pliki po treści; plik w commicie zostaje plikiem zespołu.
2. Ustawienie `adapters` było w schemacie, ale `ck install` go nie czytał: klon repo zespołu dostawał tylko narzędzia wykryte u siebie. Teraz tryb zespołowy zapisuje adaptery w `adlc.config.json`, a instalacja je czyta. Klon nie dostaje też prośby o commit plików, które już są w gicie.
3. Konflikt merge'a w pliku JSON był „niepoprawnym JSON”, a `ck info` odsyłał do `ck update`, który też odmawiał. Teraz komunikat nazywa konflikt i podaje, co zrobić.
4. Uszkodzona ostatnia kopia sprawiała, że rollback po cichu wracał do starszej. Teraz rollback odmawia i nic nie zmienia, a zabłąkany plik w katalogu kopii nie kończy się już tracebackiem.
5. Własny plik ck tylko do odczytu zatrzymywał `ck update --force` (widać to dopiero na CI, bez roota).

Droga uczestnika: 10 z 10 repo bez uwag na Linuksie, macOS i Windows. Skrypt startowy instalował ck w 2–8 s, a `ck install` trwał poniżej 1 s.

Na Windows nx-examples co kilka przebiegów kończyło tryb zespołowy z `M CLAUDE.md`. To był błąd pilotażu, nie `ck`: skrypt ustawiał `core.autocrlf=false` po checkoucie z systemowym `true`, więc pliki z CRLF różniły się od commita, a git pokazywał to dopiero, gdy `ck` przepisał plik (te same bajty, nowy czas). Pilotaż zostawia teraz ustawienia gita systemu, jak u człowieka; test w `test_tf_edges.py` sprawdza, że w repo z `autocrlf=true` i `CLAUDE.md` z CRLF tryb zespołowy oddaje plik bajt w bajt.

## Czego to nie sprawdza

- Czy zespół przyjmie `AGENTS.md` z `/ck:init`. Sekcję projektu pisze model, a o tym, czy jest dobra, decyduje człowiek.
- Pracy z modelem przez tydzień: fałszywe blokady w poleceniach, których korpus nie zna, i wygoda `/ck` w codziennej pracy.
- Copilota w prawdziwym CLI (S6, S9).

Te punkty zostają dla pilotażu z ludźmi.
