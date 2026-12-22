# module-paths

Router `/ck:work` i dwie ścieżki zadań: szybka zmiana i bug ([ADR-0010](../../docs/adr/0010-sciezki-module-paths.md),
[ADR-0012](../../docs/adr/0012-progi-szybkiej-zmiany.md), plan działania, Etap 3). Wymaga `module-gates`: każda
ścieżka kończy się tymi samymi bramkami (weryfikatory, zakres, testy, recenzja, merge przez człowieka).

```
ck module add github:dbqm45/ck-adlc/modules/module-gates@vX.Y.Z --yes
ck module add github:dbqm45/ck-adlc/modules/module-paths@vX.Y.Z --yes
```

Kroki ścieżek wymuszają hooki i skrypt modułu, a nie tekst, który model ma zapamiętać. Skille ścieżek
(`ck-path-quick`, `ck-path-bug`) mają `invocation: path`: nie trafiają na listę skilli, komenda każe je przeczytać
z kopii modułu.

## Router `/ck:work`

Typ zgłoszenia (bug, story, task) to tylko wartość startowa. Agent ocenia trzy sygnały i podaje je skryptowi,
który stosuje reguły deterministycznie:

```
python .ck-adlc/modules/module-paths/hooks/paths.py route --kind bug --unclear no --oracle yes --paths calc.py --lines 10
{"path": "bug", "reason": "błąd z wyrocznią: test repro, poprawka, ten sam test zielony"}
```

| Warunek (w tej kolejności) | Ścieżka |
| --- | --- |
| epik albo spike | `human`: rozbicie albo pytanie i limit czasu uzgadnia człowiek |
| pliki w `paths.riskPaths`, `gates.scope.protectedPaths` albo pliki zależności | `plan`: plan do zatwierdzenia przez człowieka |
| nie da się napisać DoD bez pytań | `ask`: jedno pytanie z rekomendacją |
| bug z wyrocznią (test, CI) | `bug` |
| bug bez wyroczni | `plan` |
| w progach szybkiej zmiany | `quick` |
| większe | `plan` (ścieżka feature: Etap 4) |

Agent nie wybiera ścieżki łagodniejszej niż wynik `route`. Człowiek może ją zmienić (`/ck:quick`, `/ck:bug`).

## Szybka zmiana (`/ck:quick`)

1. `paths.py start quick --title … --dod "<DoD w jednym zdaniu>"`: plik zadania w `paths.dir` i stan zadania.
2. Zmiana, test, gdy zmienia się zachowanie, weryfikatory.
3. Przy zakończeniu tury hook liczy zmianę względem stanu z chwili startu (commity, drzewo, nowe pliki; bez
   plików zadań, `paths.quick.ignore` i artefaktów budowania). Ponad `paths.quick.limits` (100 linii, 5 plików),
   w ścieżkach ryzyka albo w zależnościach sprawa idzie raz do człowieka: zadanie wymaga planu.

## Bug (`/ck:bug`)

1. `paths.py start bug --title … --current … --expected … --unchanged …`: wszystkie trzy są wymagane.
2. Test repro w testach projektu. Hook `pre-tool` odrzuca zapis kodu (poza testami i plikami zadań), dopóki repro
   nie jest zapisane.
3. `paths.py repro --cmd "<komenda testu>" --expect "<fragment komunikatu>"`: odmawia, gdy kod już zmieniono, test
   przechodzi, nie uruchomił się (środowisko) albo pada z innego powodu. Wynik trafia do pliku zadania.
4. Poprawka, potem `paths.py verify`: ten sam test przechodzi, a kod się zmienił (zmiana samego testu nie
   wystarczy). Status `verified`.
5. Przy zakończeniu tury: zmiana kodu bez repro albo bez `verify` blokuje. Commit z poprawką musi zawierać plik
   zadania i test.

Tura bez zmian w kodzie (analiza, pytanie do człowieka) przechodzi.

## Stan i artefakty

| Co | Gdzie |
| --- | --- |
| plik zadania: DoD albo Current/Expected/Unchanged, repro, wynik przed i po | `paths.dir` (domyślnie `docs/ck/zadania/`), do commita |
| stan aktywnego zadania (ścieżka, baza, status, repro) | `.git/ck-adlc/paths/task.json`, lokalnie |

`paths.py status` pokazuje aktywne zadanie, `paths.py clear` je czyści (plik zadania zostaje). Nowy `start`
odmawia, dopóki poprzednie zadanie nie jest `verified` albo przekazane człowiekowi (`--replace` zastępuje).

## Ustawienia

| Klucz | Domyślnie | Znaczenie |
| --- | --- | --- |
| `paths.dir` | `docs/ck/zadania` | katalog plików zadań |
| `paths.quick.limits` | `{"lines": 100, "files": 5}` | progi szybkiej zmiany (ADR-0012) |
| `paths.quick.ignore` | `[]` | pliki pomijane w progach (np. generowane) |
| `paths.riskPaths` | auth, security, migracje, `*.sql`, infra, terraform, deploy, k8s, helm, `.github`, `.env*`, secrets | zawsze wymagają planu; lista `grow`: projekt i osoba mogą dodać, nie mogą usunąć |

## Ograniczenia

- Ścieżki feature, refaktor, spike i epik jeszcze nie istnieją: router kieruje je do planu albo do człowieka.
- Progi są liczone przy zakończeniu tury, więc agent może je przekroczyć w trakcie jednej tury; wtedy kończy
  raportem zamiast rozwijać zmianę.
- `repro` sprawdza powód błędu fragmentem komunikatu (`--expect`), a nie znaczeniem testu. Czy test sprawdza
  właściwe zachowanie, ocenia recenzent.
- Bez `ck` w `PATH` skrypt agenta używa ustawień domyślnych (hooki dostają ustawienia z `ck hook`).
