# module-paths

Router `/ck:work` i trzy ścieżki zadań: szybka zmiana, bug i feature ([ADR-0010](../../docs/adr/0010-sciezki-module-paths.md),
[ADR-0012](../../docs/adr/0012-progi-szybkiej-zmiany.md), [ADR-0015](../../docs/adr/0015-sciezka-feature.md), plan działania, Etapy 3 i 4). Wymaga `module-gates`: każda
ścieżka kończy się tymi samymi bramkami (weryfikatory, zakres, testy, recenzja, merge przez człowieka).

```
ck module add github:dbqm45/ck-adlc/modules/module-gates@vX.Y.Z --yes
ck module add github:dbqm45/ck-adlc/modules/module-paths@vX.Y.Z --yes
```

Kroki ścieżek wymuszają hooki i skrypt modułu, a nie tekst, który model ma zapamiętać. Skille ścieżek
(`ck-path-quick`, `ck-path-bug`, `ck-path-feature`) mają `invocation: path`: nie trafiają na listę skilli, komenda każe je przeczytać
z kopii modułu.

## Router `/ck:work`

Typ zgłoszenia (bug, story, task) to tylko wartość startowa. Agent ocenia trzy sygnały i podaje je skryptowi,
który stosuje reguły deterministycznie:

```
python .ck-adlc/modules/module-paths/hooks/paths.py route --kind bug --unclear no --oracle yes --paths calc.py --lines 10
{"path": "bug", "reason": "błąd z wyrocznią: test repro, poprawka, ten sam test zielony", "effort": "medium"}
```

| Warunek (w tej kolejności) | Ścieżka |
| --- | --- |
| epik albo spike | `human`: rozbicie albo pytanie i limit czasu uzgadnia człowiek |
| pliki w `paths.riskPaths`, `gates.scope.protectedPaths` albo pliki zależności | `feature`: specyfikacja i plan do zatwierdzenia przez człowieka |
| nie da się napisać DoD bez pytań | `ask`: jedno pytanie z rekomendacją |
| bug z wyrocznią (test, CI) | `bug` |
| bug bez wyroczni | `feature` |
| w progach szybkiej zmiany | `quick` |
| większe | `feature` |

Agent nie wybiera ścieżki łagodniejszej niż wynik `route`. Człowiek może ją zmienić (`/ck:quick`, `/ck:bug`,
`/ck:feature`). `effort` to poziom wysiłku fazy z `paths.effort` (niżej).

## Szybka zmiana (`/ck:quick`)

1. `paths.py start quick --title … --dod "<DoD w jednym zdaniu>"`: plik zadania w `paths.dir` i stan zadania.
2. Zmiana, test, gdy zmienia się zachowanie, weryfikatory.
3. Przy zakończeniu tury hook liczy zmianę względem stanu z chwili startu (commity, drzewo, nowe pliki; bez
   plików zadań, `paths.quick.ignore` i artefaktów budowania). Ponad `paths.quick.limits` (100 linii, 5 plików),
   w ścieżkach ryzyka albo w zależnościach sprawa idzie raz do człowieka: zadanie wymaga specyfikacji (ścieżka feature).
4. `paths.py finish` zamyka zadanie (status `done`).

Router kieruje błąd w samym teście (zgłoszenie `bug`, wszystkie pliki to testy) do szybkiej zmiany: ścieżka bug
wymaga poprawki kodu i odrzuca weryfikację, gdy zmienił się tylko test.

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

## Feature (`/ck:feature`)

Specyfikacja przed kodem i jedna bramka spec+plan, którą zatwierdza człowiek.

1. `paths.py start feature --title … --problem … --outcome … [--affected …] [--constraints …] [--questions "a; b"]`:
   plik specyfikacji z intentem i miejscem na Wymagania, Unchanged i Plan. Otwarte pytania (`- [ ]`) rozstrzyga
   człowiek.
2. Agent uzupełnia Wymagania (każde z kryterium akceptacji), Unchanged (każda reguła z odwołaniem do pliku w repo
   w odwrotnych apostrofach, np. `` `docs/domena.md#rabaty` ``) i Plan.
3. `paths.py spec-check`: kompletność, brak otwartych pytań, odwołania Unchanged do istniejących plików; gdy repo
   ma dokumenty domeny (`paths.domainDocs`, `ck init --facts` → `domain`), specyfikacja musi się do nich odwołać.
4. Recenzja agentem `ck-paths-spec-reviewer` (świeży kontekst, tylko odczyt): sprzeczność z domeną albo
   z Unchanged daje `conflict`. `paths.py spec-review --verdict ok|conflict --notes …` zapisuje wynik.
5. Koniec tury przekazuje sprawę człowiekowi: `paths.py approve` w jego terminalu (agentowi hook to odrzuca).
   Zatwierdzenie dotyczy skrótu treści; zmiana specyfikacji po nim je unieważnia. `--despite-conflict` zatwierdza
   mimo konfliktu, z wpisem w pliku.
6. `paths.py handoff --note …` (albo `/ck:handoff`): plik przekazania `<zadanie>.handoff.md` z poleceniem startu
   nowej sesji i effortem fazy. Implementacja w nowej sesji.
7. Implementacja według planu, `paths.py finish`, commit ze specyfikacją, `/ck:review`.

Do zatwierdzenia hook `pre-tool` odrzuca zapis poza plikiem specyfikacji (także testów), a koniec tury z takimi
zmianami jest blokowany. Commit z implementacją musi zawierać plik specyfikacji.

## Granica faz i effort

- `paths.py handoff` działa dla każdej ścieżki: zamyka fazę plikiem przekazania.
- Gdy narzędzie podaje zapis sesji, koniec tury raz proponuje zamknięcie fazy po przekroczeniu
  `paths.phase.warn` (80 tys. tokenów). Claude Code i Codex podają liczbę tokenów; dla pozostałych to szacunek
  z rozmiaru zapisu (zawyża).
- Effort ustawia się przy starcie sesji, nigdy w jej trakcie. Plik przekazania podaje polecenie startu:
  `claude --effort medium`, `codex -c model_reasoning_effort=medium`; Gemini CLI i Copilot nie mają takiej flagi.

## Stan i artefakty

| Co | Gdzie |
| --- | --- |
| plik zadania: DoD, Current/Expected/Unchanged z repro albo specyfikacja feature z recenzją i zatwierdzeniem | `paths.dir` (domyślnie `docs/ck/zadania/`), do commita |
| plik przekazania fazy | obok pliku zadania: `<zadanie>.handoff.md` |
| stan aktywnego zadania (ścieżka, baza, status, repro) | `.git/ck-adlc/paths/task.json`, lokalnie |

`paths.py status` pokazuje aktywne zadanie, `paths.py clear` je czyści (plik zadania zostaje; niezakończone zadanie trafia do telemetrii jako porzucone, tak samo przy `start --replace`). Nowy `start`
odmawia, dopóki poprzednie zadanie nie jest `verified`, `done` albo przekazane człowiekowi (`--replace` zastępuje).

## Telemetria

Odpowiedź hooka niesie etykietę ścieżki i zadania (`labels`) i rodzaj blokady (`kind`), a polecenia skryptu
(`route`, `start`, `repro`, `verify`, `spec-review`, `approve`, `handoff`, `finish`) dopisują zdarzenie do
lokalnego dziennika hooków rdzenia. `ck info --stats` liczy z nich metryki per ścieżka i parę główną (czas do
merge'a pliku zadania, reverty i poprawki): [docs/telemetria.md](../../docs/telemetria.md).

## Ustawienia

| Klucz | Domyślnie | Znaczenie |
| --- | --- | --- |
| `paths.dir` | `docs/ck/zadania` | katalog plików zadań |
| `paths.quick.limits` | `{"lines": 100, "files": 5}` | progi szybkiej zmiany (ADR-0012) |
| `paths.quick.ignore` | `[]` | pliki pomijane w progach (np. generowane) |
| `paths.domainDocs` | `[]` (wzorce domyślne: DOMAIN.md, CONTEXT.md, GLOSSARY.md, `docs/domena*.md`, `docs/domain*.md` …) | dokumenty domeny, do których musi się odwołać specyfikacja; lista `grow` |
| `paths.effort` | `{}` (quick low, bug medium, feature.spec high, feature.impl medium, review medium) | effort per ścieżka i faza |
| `paths.phase.warn` | `{"tokens": 80000}` | próg kontekstu, po którym koniec tury proponuje nową sesję; 0 wyłącza |
| `paths.riskPaths` | auth, security, migracje, `*.sql`, infra, terraform, deploy, k8s, helm, `.github`, `.env*`, secrets | zawsze wymagają planu; lista `grow`: projekt i osoba mogą dodać, nie mogą usunąć |

## Ograniczenia

- Ścieżki refaktor, spike i epik jeszcze nie istnieją: router kieruje je do feature albo do człowieka.
- Blokada `approve` to wzorzec na poleceniu powłoki: chroni przed skrótem, nie przed celowym obejściem; wpis
  zatwierdzenia z nazwą osoby i skrótem jest w pliku specyfikacji.
- `spec-check` nie rozumie treści; sprzeczność znaczeniową z domeną wskazuje recenzent.
- Progi są liczone przy zakończeniu tury, więc agent może je przekroczyć w trakcie jednej tury; wtedy kończy
  raportem zamiast rozwijać zmianę.
- `repro` sprawdza powód błędu fragmentem komunikatu (`--expect`), a nie znaczeniem testu. Czy test sprawdza
  właściwe zachowanie, ocenia recenzent.
- Bez `ck` w `PATH` skrypt agenta używa ustawień domyślnych (hooki dostają ustawienia z `ck hook`).
