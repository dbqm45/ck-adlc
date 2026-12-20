# Plan pomiarów przed projektem ścieżek zadań

Stan: plan, nic nie uruchomione. Decyzja o płatnym pomiarze: później (20 gru 2026).
Podstawa: raport „Skille, persony i subagenci w harnessie” (20 gru 2026) i jego sekcja „Weryfikacja w źródłach
pierwotnych”. Wzór narzędzia: `tf` `tools/bench.py` i `tools/bench/persona_ab.py` (przeniesienie do rejestru
transferu jako T16, gdy narzędzie powstanie).

## Po co

Literatura i pomiary `tf` mówią, co zwykle działa, ale trzy pytania ważne dla ścieżek zadań nie mają odpowiedzi
w źródłach albo mają ją tylko dla jednego modelu:

| # | Pytanie | Co rozstrzyga w projekcie |
| --- | --- | --- |
| P1 | Czy model sam sięga po skill przy 20, 60 i 180 widocznych skillach, i ile dają komenda albo hook | czy moduły mogą liczyć na samodzielne wczytanie skilli, czy ścieżki wczytują je jawnie |
| P2 | Ile błędów znajduje recenzent: bez review, autorecenzja w tym samym kontekście, świeży recenzent tylko do odczytu | kształt stałego review w ścieżkach |
| P3 | Cecha jako persona czy jako jawny krok („zapytaj, zanim założysz”, TDD) | jak pisać kroki ścieżek |
| P4 | Jeden agent czy subagenci na ścieżce dev (później, najdroższy) | czy ścieżka dev deleguje |

## Zadania pomiarowe (wspólne dla obu ścieżek)

- **P1:** katalog sztucznych skilli o rozłącznych tematach (20 / 60 / 180), dla każdego rozmiaru ten sam zestaw
  ok. 30 próśb: „powinien się włączyć” (wskazany skill) i „nie powinien” (bliskie, ale obce). Warianty wczytania:
  samodzielne, przez komendę `/ck:…`, przez hook z podpowiedzią. Wynik: wywołanie narzędzia Skill i jego nazwa
  (zapis `stream-json`), oraz czy opisy zmieściły się w budżecie listy (`/doctor`, log `--debug`).
- **P2:** ok. 12 zmian w małym projekcie (fixture jak w `tf` bench) z podłożonym błędem (logika, brzeg, bezpieczeństwo,
  niezgodność ze specyfikacją) i 3 zmiany czyste. Recenzent dostaje diff i specyfikację. Wynik: trafienia,
  fałszywe alarmy, koszt.
- **P3:** zadania celowo niejasne (czy agent pyta przed zmianą) i zadania z testami (czy test powstał przed kodem:
  kolejność commitów i zapis przebiegów testów). Warianty: bez niczego, persona z cechą, jawny krok ścieżki.

Każdy przebieg: świeże repo z `git init`, `ck install` z tego commita, zadanie bez nadzoru, ukryte sprawdzenie
wyniku, ślepa ocena (warianty przemieszane, oceniający nie zna wariantu), koszt, tury, czas. Warianty na przemian
(A, B, C, A, B, C…), żeby wszystkie widziały ten sam stan usługi.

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

## Ścieżka B: płatny pomiar na prawdziwych modelach

Warunek: ścieżka A zielona i zgoda człowieka na koszt (data i limit wpisane w raporcie, jak w `tf`).

- Modele: co najmniej dwa, Claude i jeden spoza Anthropic (Codex albo Gemini), bo efekty person różnią się między
  modelami (arXiv 2607.17420: Opus i GPT-5.5). Klucze przez formularz środowiska, nigdy w czacie ani w repo.
- Najpierw pilot: po 2 przebiegi każdego wariantu, żeby urealnić koszt i odrzucić złe zadania.
- Szacunek kosztu na jeden model (przed pilotem):

  | Pomiar | Sesje | Szacunek |
  | --- | --- | --- |
  | P1 | ok. 270 krótkich | ok. 15 USD |
  | P2 | ok. 180 | ok. 27 USD |
  | P3 | ok. 90 | ok. 36 USD |
  | razem | | ok. 80 USD (limit proponowany: 100 USD) |

- Bezpieczniki: `--max-budget-usd` na przebieg, limit całości z zatrzymaniem, czysty katalog konfiguracji
  narzędzia na każdą sesję (bez wtyczek i skilli użytkownika).
- Wyniki: `docs/evals/<data>-<pomiar>.md` z danymi surowymi obok; każdy wniosek z liczbą przebiegów i oznaczeniem,
  że małe n to wskazówka, nie dowód.

## Kolejność

1. Ścieżka A dla P1 (najprostsza mechanika), potem P2 i P3.
2. Decyzja człowieka o ścieżce B (koszt, modele).
3. Pilot, potem pełny pomiar P1–P3; P4 osobno, po projekcie ścieżki dev.
