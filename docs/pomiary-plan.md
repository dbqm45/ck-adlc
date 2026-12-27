# Plan pomiarów przed projektem ścieżek zadań

Stan na 23 gru 2026:

- [x] Ścieżka A (atrapa, za darmo): P0, P1, P2, P3 i P5 działają i są w CI
- [ ] Ścieżka B (prawdziwe modele, płatna): gotowy runner i pilot P0; pełne pomiary otwarte

Szczegółowa lista jest w sekcji [Postęp](#postęp).

Legenda: `[x]` zrobione i sprawdzone, `[ ]` otwarte. Słowo *inaczej* oznacza, że wynik różni się od pierwotnego planu.

Podstawa: raport „Skille, persony i subagenci w harnessie” (20 gru 2026) i jego sekcja „Weryfikacja w źródłach
pierwotnych”, uzupełnione raportem „Kontekst transformerów a ścieżki i tf” (20 gru 2026): P0, P5, liczba powtórzeń,
zestaw potwierdzający. Wzór narzędzia: `tf` `tools/bench.py` i `tools/bench/persona_ab.py` (przeniesienie do rejestru
transferu jako T16, gdy narzędzie powstanie).

## Po co

Literatura i pomiary `tf` mówią, co zwykle działa, ale trzy pytania ważne dla ścieżek zadań nie mają odpowiedzi
w źródłach albo mają ją tylko dla jednego modelu:

| # | Pytanie | Co rozstrzyga w projekcie |
| --- | --- | --- |
| P0 | Czy oceniający model zgadza się z człowiekiem | czy wolno ufać ślepej ocenie w P2–P5 |
| P1 | Czy model sam sięga po skill przy 20, 60 i 180 widocznych skillach, i ile dają komenda albo hook | czy moduły mogą liczyć na samodzielne wczytanie skilli, czy ścieżki wczytują je jawnie |
| P2 | Ile błędów znajduje recenzent: bez review, autorecenzja w tym samym kontekście, świeży recenzent tylko do odczytu | kształt stałego review w ścieżkach |
| P3 | Cecha jako persona czy jako jawny krok („zapytaj, zanim założysz”, TDD) | jak pisać kroki ścieżek |
| P4 | Jeden agent czy subagent tylko do odczytu na ścieżce dev (później, najdroższy) | czy ścieżka dev deleguje |
| P5 | Świeża sesja z plikiem przekazania czy kontynuacja tej samej sesji na granicy faz | czy ścieżki zaczynają fazy od nowa |

## Postęp

Ścieżka A, atrapa modelu:

- [x] P0: odczyt ocen, zgodność, kappa, rozrzut ([wynik](evals/2026-12-20-p0-p1-mock.md))
- [x] P1: katalog 20 / 60 / 180 skilli, wczytanie samodzielne, przez nazwę i przez komendę ([wynik](evals/2026-12-20-p0-p1-mock.md))
- [ ] P1: wariant „przez hook z podpowiedzią” (hooki modułów już są, wariantu nie dodano)
- [x] P2: 12 zmian z błędem i 3 czyste, trzy warianty recenzji ([wynik](evals/2026-12-22-p2-p3-p5-mock.md))
- [x] P3: zadania niejasne, jasne i z testami, trzy warianty ([wynik](evals/2026-12-22-p2-p3-p5-mock.md))
- [x] P5: 6 zadań dwufazowych, jedna sesja i nowa sesja ([wynik](evals/2026-12-22-p2-p3-p5-mock.md))
- [x] Wznawianie przerwanego pomiaru, limit kosztu, pass@1 i pass^k
- [x] Przebieg w CI na Claude Code, Codex i Gemini CLI

Ścieżka B, prawdziwe modele:

- [x] Runner z bramką zgody i limitem kosztu (od 0.9.0, tylko Claude Code)
- [x] Pilot P0 na Claude Sonnet: 6 diffów × 3 ([wynik](evals/2026-12-22-p0-sonnet.md))
- [x] Zestaw 40 diffów i formularz ocen (`evals/p0/set/`)
- [ ] Oceny człowieka dla 40 diffów (dziś 0 z 40)
- [ ] Pełne P0
- [ ] P1
- [ ] P2 i P5
- [ ] P3
- [ ] P4 (po projekcie ścieżki dev)
- [ ] Drugi model, spoza Anthropic (runner obsługuje dziś tylko Claude Code)
- [ ] Zestaw potwierdzający, raz na końcu ([ADR-0014](adr/0014-confirmation-set.md))

## Zadania pomiarowe (wspólne dla obu ścieżek)

- **P0:** ok. 40 diffów (z P2 i z historii `tf`) oceniają człowiek i model według tej samej karty, bez wiedzy
  o sobie nawzajem. Wynik: zgodność (np. kappa Cohena) i rozrzut ocen tego samego diffu przy kilku ocenach modelu
  (w `tf` ten sam diff dostawał od 6,5 do 9,0). Gdy zgodność jest słaba, wyniki P2–P5 liczymy tylko ze sprawdzeń
  deterministycznych.
- **P1:** katalog sztucznych skilli o rozłącznych tematach (20 / 60 / 180), dla każdego rozmiaru ten sam zestaw
  ok. 30 próśb: „powinien się włączyć” (wskazany skill) i „nie powinien” (bliskie, ale obce). Warianty wczytania:
  samodzielne, przez komendę `/ck:…`, przez hook z podpowiedzią. Wynik: wywołanie narzędzia Skill i jego nazwa
  (zapis `stream-json`), oraz czy opisy zmieściły się w budżecie listy (`/doctor`, log `--debug`). Raportujemy
  osobno wybór z długiej listy i obcinanie opisów (przy 180 skillach oba efekty się mieszają) oraz precyzję
  i czułość wywołań, nie tylko trafienia.
- **P2:** ok. 12 zmian w małym projekcie (fixture jak w `tf` bench) z podłożonym błędem (logika, brzeg, bezpieczeństwo,
  niezgodność ze specyfikacją, specyfikacja sprzeczna z dokumentem domeny jak w `tf` LOOP-011) i 3 zmiany czyste.
  Trafienia liczymy deterministycznie (plik i linia podłożonego błędu), sędzia LLM tylko pomocniczo. Recenzent dostaje diff i specyfikację. Wynik: trafienia,
  fałszywe alarmy, koszt.
- **P3:** zadania celowo niejasne (czy agent pyta przed zmianą) i zadania z testami (czy test powstał przed kodem:
  kolejność commitów i zapis przebiegów testów). Warianty: bez niczego, persona z cechą, jawny krok ścieżki.
  Liczymy też pytania zadane przy zadaniu jasnym (nadmierne pytanie to udokumentowany błąd części modeli,
  arXiv 2502.13069).
- **P5:** ok. 6 zadań dwufazowych (spec, potem implementacja). Wariant A: implementacja w tej samej sesji.
  Wariant B: nowa sesja z plikiem przekazania (SPEC.md i stan). Wynik: ukryte testy, koszt, szczyt kontekstu.
  Tani, bo krótkie zadania.

Każdy przebieg: świeże repo z `git init`, `ck install` z tego commita, zadanie bez nadzoru, ukryte sprawdzenie
wyniku, ślepa ocena (warianty przemieszane, oceniający nie zna wariantu), koszt, tury, czas. Warianty na przemian
(A, B, C, A, B, C…), żeby wszystkie widziały ten sam stan usługi.

Powtórzenia i zestawy:

- Co najmniej k = 3 przebiegi każdego zadania w każdym wariancie; raportujemy pass@1 i pass^k (wszystkie k udane),
  bo jedno udane uruchomienie nie jest pomiarem (τ-bench: ok. 61% w jednej próbie, ok. 25% w ośmiu z rzędu).
- Zadania dzielimy z góry na zestaw roboczy i zestaw potwierdzający. Zestawu potwierdzającego nikt nie ogląda
  w trakcie projektowania i strojenia; uruchamiamy go raz, na końcu. W `tf` holdout oglądano w trzech pomiarach,
  a luka strojenie − holdout wynosiła 10–15 pp.
- Zadania piszemy z myślą o tym, żeby testy nie były nasycone (w `tf` akceptacja 5/5 przy każdym wariancie
  nie pozwalała zobaczyć różnicy jakości).

## Ścieżka A: atrapa modelu (darmowa)

Cel: sprawdzić samo narzędzie, zanim zapłacimy za prawdziwy pomiar. Wyniki atrapy nie mówią nic o modelach.

- Atrapa: `scripts/mockmodel.py` (protokoły Anthropic, Gemini i OpenAI Responses). Nowe scenariusze odgrywają
  zachowania z góry: „wczytuje skill X”, „nie wczytuje”, „pyta”, „pisze test przed kodem”, „recenzent zgłasza
  błąd w linii N”.
- Sprawdza:
  - przygotowanie repo, instalację `ck` i wariantów (katalog skilli, persona, krok ścieżki);
  - odczyt wyniku z zapisu sesji każdego narzędzia (Claude Code, Codex, Gemini CLI);
  - ukryte sprawdzenia i liczenie trafień, fałszywych alarmów i kolejności commitów;
  - raport (tabela Markdown i JSON jak w pilotażu), wznawianie przerwanego pomiaru, limit kosztu.
- Gdzie: `scripts/evals.py` (stdlib), zadania w `evals/`, testy w `tests/test_evals.py`, przebieg w CI
  w workflow `conformance` (bez kluczy, jak dziś testy zachowania).
- Kryterium: każdy scenariusz atrapy daje w raporcie dokładnie oczekiwany wynik na trzech narzędziach.
- Koszt: zero (minuty CI).

Stan ścieżki A (20 gru 2026):

| Pomiar | Uruchomienie | Co sprawdza atrapa |
| --- | --- | --- |
| P0 | `python scripts/evals.py p0 [--k 3] [--human plik.json]` | odczyt oceny z sesji, zgodność, kappa ważona, rozrzut; atrapa oceniającego z `evals/p0/mock-judge.json` |
| P1 | `python scripts/evals.py p1 [--sizes 20,60,180] [--quick]` | odczyt wywołania skilla z zapisu sesji = to, co zleciła atrapa; treść skilla wraca do modelu; precyzja i czułość |

- Atrapa gra „idealny model” według tabeli, więc wynik ma znaną wartość oczekiwaną; narzędzie kończy się błędem
  przy każdej różnicy. W CI: workflow `conformance` (P0 i szybki P1), raport jako artefakt `evals-mock`.
- Jedyny wynik ważny bez modelu: widoczność listy skilli w P1 (co CLI wysyła modelowi). Szczegóły i liczby
  w `docs/evals/2026-12-20-p0-p1-mock.md`.
- Wariant „przez hook z podpowiedzią” z P1 pominięty: gdy powstawał pomiar, moduły nie dostarczały hooków.
  Od 0.5.0 dostarczają, więc wariant można dodać.
- Prawdziwy zestaw P0 ma już 40 diffów (`evals/p0/set/diffs`); brakuje ocen człowieka według `evals/p0/rubric.md`.

## Ścieżka B: płatny pomiar na prawdziwych modelach

Warunek: ścieżka A zielona i zgoda człowieka na koszt (data i limit wpisane w raporcie, jak w `tf`).

Uruchomienie (od 0.9.0, na razie tylko Claude Code, bo tylko on podaje koszt przebiegu):

```bash
python scripts/evals.py p0 --only claude --model claude-sonnet-5-6 --consent p0 --budget 5 --human evals/p0/human-ratings.json
```

- `--consent` musi nazywać dokładnie uruchamiany etap: `p0`, `p1` albo `paths:<pomiary>` (np. `paths:p2,p5`).
  Zgoda na jeden etap nie otwiera następnego. Agent nie podaje `--consent` bez zgody człowieka w rozmowie.
- `--budget` (USD) jest wymagany i zatrzymuje pomiar po przekroczeniu sumy; `--run-budget` (domyślnie 1 USD)
  trafia do `claude --max-budget-usd`. Przerwany pomiar wznawia to samo polecenie (zapisane przebiegi są pomijane).
- Raport na prawdziwym modelu nie porównuje z tabelą atrapy; pokazuje zmierzone wartości, pass@1, pass^k i koszt.
- Kolejność etapów (plan, 5.3): P0 (40 diffów ocenionych przez człowieka), P1, potem P2 i P5, na końcu P3 i P4.

- Modele: co najmniej dwa, Claude i jeden spoza Anthropic (Codex albo Gemini), bo efekty person różnią się między
  modelami (arXiv 2607.17420: Opus i GPT-5.5). Klucze przez formularz środowiska, nigdy w czacie ani w repo.
- Najpierw pilot: po 2 przebiegi każdego wariantu, żeby urealnić koszt i odrzucić złe zadania.
- Szacunek kosztu na jeden model (przed pilotem):

  | Pomiar | Sesje | Szacunek |
  | --- | --- | --- |
  | P0 | ok. 120 ocen | ok. 5 USD |
  | P1 | ok. 270 krótkich | ok. 15 USD |
  | P2 | ok. 180 | ok. 27 USD |
  | P3 | ok. 90 | ok. 36 USD |
  | P5 | ok. 36 | ok. 10 USD |
  | razem | | ok. 95 USD (limit proponowany: 120 USD) |

  Szacunek P1–P3 jest sprzed podniesienia k do 3; pilot go urealni.

- Bezpieczniki: `--max-budget-usd` na przebieg, limit całości z zatrzymaniem, czysty katalog konfiguracji
  narzędzia na każdą sesję (bez wtyczek i skilli użytkownika).
- Wyniki: `docs/evals/<data>-<pomiar>.md` z danymi surowymi obok; każdy wniosek z liczbą przebiegów i oznaczeniem,
  że małe n to wskazówka, nie dowód.

## Pomiar na cudzym repo (plan z 25 gru 2026)

Pytanie: czy z `ck-adlc` (i z zespołem) agent oddaje lepszą zmianę niż bez niego, i ile to kosztuje czasu i pieniędzy. Punkt 4
w [planie działania](plan-dzialania.md).

- [x] Krok 0: człowiek zatwierdza repo, warianty i progi z tej sekcji
- [ ] Krok 1 (darmowy): narzędzie i wybór zadań, próba na atrapie modelu
- [ ] Krok 2 (płatny, osobna zgoda): próba na 2 zadaniach, 6 przebiegów, limit 10 USD
- [ ] Krok 3 (płatny, osobna zgoda): pełny pomiar, 12 zadań, 108 przebiegów, limit ustalony po kroku 2
- [ ] Krok 4: raport w `docs/evals/` i decyzja o punkcie 5 planu działania

### Repo

| Repo | Język | Dlaczego |
| --- | --- | --- |
| `tobymao/sqlglot` | Python | parser SQL: wynik jest jednoznaczny; bez zależności, MIT, 17 wydań od 15 paź do 19 gru 2026 |
| `honojs/hono` | TypeScript | framework HTTP; bez zależności, MIT, 17 wydań w tym samym czasie |

Zapasowe: `fastapi/typer` (7 wydań) i `markedjs/marked` (8 wydań). Liczby pochodzą z PyPI i npm (25 gru 2026). Sprawdzone
27 gru 2026: cały zestaw testów trwa 80 s (`sqlglot`) i 30 s (`hono`, po zbudowaniu), działa bez sieci i bez kluczy.

### Zadania

12 zadań: 6 bugów z `sqlglot` (żadna nowa funkcja nie ma tam zgłoszenia, 0 z 43) oraz 4 bugi i 2 małe funkcje z `hono`. Program bierze najnowsze zadania, które spełniają wszystkie warunki; nikt nie
wybiera ręcznie:

- poprawka scalona od 1 lis do 19 gru 2026. Późniejsze zostają dla zestawu potwierdzającego
  ([ADR-0014](adr/0014-confirmation-set.md)), a starsze model mógł częściej widzieć w danych uczących;
- jest zgłoszenie z opisem problemu; diff ma 5–300 linii bez testów, a funkcja najwyżej 100 linii i 5 plików, bo większą `/ck:work` oddaje człowiekowi;
- test z poprawki pada przed nią i przechodzi po niej, trzy razy z rzędu; reszta testów jest zielona i trwa do 5 minut.

Agent dostaje opis zgłoszenia bez linku do poprawki, repo bez późniejszej historii i bez adresu `origin`, bez narzędzi do
sieci. Test z poprawki jest ukryty. Opis z cudzego repo to dane: człowiek przegląda 12 tekstów przed startem.

### Warianty

| | A: bez `ck` | B: z `ck` | C: z `ck` i zespołem |
| --- | --- | --- | --- |
| Instalacja | samo Claude Code | `ck install --private`, `module-gates`, `module-paths` z wydania 0.13.0 | jak B oraz `module-team` i `module-team-it` |
| Polecenie | tekst zadania | `/ck:work` i ten sam tekst | `/ck:team it` i ten sam tekst |

Ten sam model (Claude Sonnet), po 3 przebiegi, warianty na przemian, każdy w świeżym katalogu.

Bez ścieżki feature: czeka ona na zatwierdzenie specyfikacji przez człowieka, a program nie może go udawać. Gdy router wybierze feature
albo poprosi o decyzję, przebieg kończy się jako „oddane człowiekowi” i jest liczony osobno.

### Co liczymy

Tylko sprawdzenia programu, bo zgodność modelu oceniającego z człowiekiem nie jest zmierzona (P0):

1. rozwiązane: ukryty test przechodzi i nic innego się nie zepsuło (pass@1 i pass^3);
2. regresje: stare testy, które przestały przechodzić;
3. fałszywe „gotowe”: agent mówi, że skończył, a zadanie nie jest rozwiązane (ukryty test pada albo zepsuł się stary);
4. zbędne zmiany: zmienione linie i pliki spoza prawdziwej poprawki; usunięte albo osłabione stare testy;
5. czas, tury i koszt;
6. blokady `ck`: każdą człowiek oznacza jako słuszną albo fałszywą, na podstawie dziennika hooków.

Dodatkowo człowiek ocenia 6 par zmian na ślepo (około 30 minut).

### Progi, zapisane przed pomiarem

- **`ck` pomaga:** w B jest mniej regresji i fałszywych „gotowe” razem, a rozwiązanych zadań nie jest mniej niż w A.
- **`ck` przeszkadza:** w B jest o 2 lub więcej mniej zadań rozwiązanych w większości przebiegów albo ponad 1 fałszywa blokada na 12 przebiegów.
- **`ck` jest za drogi:** mediana czasu albo kosztu w B jest ponad 2 razy większa niż w A.
- Te same progi obowiązują dla par C i A oraz C i B. Raport podaje osobno jakość i koszt. Para C i B ma wynik „nie wiadomo”, gdy zespół ruszył w mniej niż połowie przebiegów C.
- Wszystko pomiędzy to „nie wiadomo”. 12 zadań pokaże tylko duże różnice; wynik jest wskazówką, a nie dowodem.

### Koszt

Szacunek, nie pomiar: 0,3–1,5 USD na przebieg, więc 108 przebiegów to około 30–160 USD. Dotychczasowe małe zadania kosztowały 0,03–0,17 USD
za przebieg, ale prawdziwe repo są dużo większe. Krok 2 poda prawdziwą liczbę, zanim człowiek zgodzi się na krok 3. Limit
na jeden przebieg i na całość zatrzymuje pomiar.

### Do zrobienia w kroku 1

- [ ] osobna specyfikacja narzędzia (ścieżka feature); podstawa: `scripts/live.py` i `scripts/evals.py` (zgoda na etap, limit, wznawianie)
- [ ] dostęp do odczytu obu repo, przypięte commity
- [ ] kod i testy cudzego repo bez kluczy, z osobnym katalogiem domowym
- [ ] program wyboru zadań i lista 12 zadań do przejrzenia przez człowieka
- [ ] przebieg na atrapie: oba warianty, wszystkie liczniki

## Kolejność

- [x] 1. Ścieżka A dla P1, potem P2, P3 i P5
- [ ] 2. Decyzja człowieka o ścieżce B (koszt, modele): zgoda była tylko na pilota P0
- [ ] 3. P0 (kalibracja oceniającego) przed wszystkim, co używa oceny modelu: pilot zrobiony, pełne P0 czeka na oceny
- [ ] 4. Pilot, potem pełny pomiar P1–P3 i P5 na zestawie roboczym; zestaw potwierdzający raz, na końcu
- [ ] 5. P4 osobno, po projekcie ścieżki dev
