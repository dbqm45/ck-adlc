# Plan działania: od rekomendacji do ścieżek zadań

Stan na 23 gru 2026 (wydanie 0.11.0):

- [x] Etap 0: decyzje (ADR-0009–0014) i sprawdzenie hooków
- [ ] Etap 1: fundament w rdzeniu, wydany w 0.5.0; został test na Copilocie (1.2)
- [x] Etap 2: [module-gates](../modules/module-gates/README.md), wydany w 0.6.0
- [ ] Etap 3: [module-paths](../modules/module-paths/README.md), wydany w 0.7.0; został pomiar wczytywania skilli (3.4)
- [x] Etap 4: ścieżka feature ([ADR-0015](adr/0015-feature-path.md)), wydana w 0.8.0
- [ ] Etap 5: telemetria wydana w 0.9.0; płatne pomiary i zestaw potwierdzający otwarte
- [ ] Etap 6: nierozpoczęty, czeka na dane z telemetrii

Legenda: `[x]` zrobione i sprawdzone, `[ ]` otwarte. Słowo *inaczej* oznacza, że wynik różni się od pierwotnego planu.

Podstawa: raport „Wnioski i rekomendacje dla ck-adlc” (rekomendacje 1–19, sekcje 6 i 7), wyniki P0 i P1 na atrapie ([evals/2026-12-20-p0-p1-mock.md](evals/2026-12-20-p0-p1-mock.md)) oraz [plan pomiarów](pomiary-plan.md).
Numery w nawiasach, np. **(R1)**, to numery rekomendacji z raportu.

## 1. Zasada przewodnia

Harness robi to, czego model sam nie zrobi: **wymusza kroki, dostarcza wiedzę spoza treningu, pilnuje składu kontekstu i zostawia dowód, który da się sprawdzić bez czytania rozmowy.** Każdy etap planu dodaje mechanizm (hook, skrypt, jawne przejście) i eval na atrapie, który ten mechanizm sprawdza. Nie dodaje tekstu, który model ma „zauważyć”.

Kolejność wynika z zależności i siły dowodów:

1. Najpierw mechanizmy w rdzeniu, na których stoi reszta: hooki z modułów, budżet kontekstu, evale w CI.
2. Potem wspólny koniec ścieżek, bo obowiązuje każdą ścieżkę i ma najmocniejsze dowody.
3. Potem ścieżki w kolejności dowodów: szybka zmiana i bug, następnie feature, a na końcu refaktor, spike i epik.

## 2. Stan wyjściowy (20 gru 2026) i co z niego wynikło

- [x] Rdzeń 0.4.0: instalacja, warstwy ustawień, moduły, 4 adaptery
- [x] `modules.required` (reguła `grow`) i `enforced` w polityce org
- [x] Guard jako hook `PreToolUse` (bash, ścieżki) we wszystkich 4 narzędziach
- [x] Hooki dostarczane przez moduły (na starcie brak; zrobione w 1.1)
- [x] Hook na zakończenie pracy, Stop (na starcie brak; zrobione w 1.1 i 2.1)
- [x] `ck init --facts`: wykrywanie komend testów, lintu i buildu
- [x] Atrapa modelu, `behavior.py`, `evals.py` w CI na 3 narzędziach
- [x] Pomiar P1 na atrapie: Claude przy 180 skillach pokazuje 123 opisy i ucina koniec alfabetu; Codex nie pokazuje opisów wcale
- [x] Merge P0/P1 do `main`

## 3. Decyzje przed startem (Etap 0)

Wszystkie przyjęte 20 gru 2026.

- [x] **D1. Gdzie mieszka wspólny koniec** (ADR-0009): osobny moduł `module-gates`, który polityka org wpisuje do `modules.required` w `enforced`. Odrzucona alternatywa: w rdzeniu. Podstawa: test rdzenia („czy ktoś mógłby tego nie potrzebować?”); niewyłączalność daje polityka, a nie rdzeń (R2).
- [x] **D2. Gdzie mieszkają ścieżki** (ADR-0010): moduł `module-paths` (router i ścieżki), *inaczej:* w repo ck-adlc, włączany przez `ck module add`, nie domyślnie. Odrzucona alternatywa: ścieżki w rdzeniu. Podstawa: rdzeń nie wiąże cyklu wydań z najmniej zmierzonymi ścieżkami (raport, sekcja 7).
- [x] **D3. Jak moduł dostarcza hooki** (ADR-0011): nowe pole `provides.hooks` w neutralnym formacie (zdarzenie, dopasowanie, komenda `ck …`), tłumaczone przez adaptery jak guard. Odrzucona alternatywa: moduł pisze pliki narzędzi sam. Podstawa: zasada 4 planu rdzenia: neutralne źródło, adaptery w rdzeniu.
- [x] **D4. Progi szybkiej zmiany** (ADR-0012): start: ≤100 linii i ≤5 plików (BMAD), korekta z telemetrii. Odrzucona alternatywa: własne progi z góry. Podstawa: R4; jedyne udokumentowane progi.
- [x] **D5. Zakres ck-adlc** (ADR-0013): kończy się na merge'u; deploy i utrzymanie później i opcjonalnie. Odrzucona alternatywa: od razu z deployem. Podstawa: R18.
- [x] **D6. Zestaw potwierdzający** (ADR-0014): *inaczej:* 10 zadań z repo pilotażowych, które powstaną po 20 gru 2026; wybór dopiero w 5.4. Odrzucona alternatywa: brak. Podstawa: R7; błąd tf z oglądanym holdoutem.

**Sprawdzenie w Etapie 0 (na atrapie, bez kosztów).** Jakie zdarzenia hooków ma każde narzędzie i jak każde z nich blokuje.

- Claude Code: zakończenie to `Stop`, a blokuje kod wyjścia 2 albo decyzja w JSON. Exit 1 nie blokuje.
- Codex, Gemini i Copilot: odpowiedniki zdarzenia zakończenia i sposób blokady do sprawdzenia na zainstalowanych CLI (codex 0.179, gemini 0.74) i w dokumentacji Copilota.
- Wynik trafia do `docs/adapters.md` jako tabela zdarzeń. Tam, gdzie narzędzie nie ma blokującego zdarzenia zakończenia, rezerwą jest bramka w komendzie zamykającej zadanie i w CI.

Ryzyko: jeśli któreś narzędzie nie ma blokującego hooka na zakończenie, wspólny koniec jest tam słabszy. Plan nie ukrywa tego, tylko pokazuje w `ck info`.

**Wynik sprawdzenia (20 gru 2026, `scripts/hookprobe.py`):**

- Wszystkie cztery narzędzia mają blokujące zdarzenie zakończenia tury: Claude i Codex `Stop`, Gemini `AfterAgent`, Copilot `agentStop` (Copilot tylko według dokumentacji).
- Wspólna forma blokady to JSON `{"decision": "block"}`. `deny` blokuje tylko w Gemini, kod 1 nigdzie.
- Codex i Gemini nie mają limitu kolejnych blokad, więc limit rund liczy `ck` (ADR-0011).
- Gemini liczy limit czasu w milisekundach.
- Codex uruchamia hooki projektu dopiero po zgodzie człowieka (`/hooks`).

## 4. Etapy

Każdy etap kończy się wydaniem (minor), zielonym CI na Linuksie, macOS i Windows oraz evalem na atrapie dla każdego nowego mechanizmu. Etapy 1–3 to warunek dla reszty.

### Etap 1: fundament w rdzeniu (wydanie 0.5.0)

**Zrobione 20 gru 2026 (otwarte punkty na liście niżej):**

- `provides.hooks` i `ck hook` (1.1): testy w `tests/test_modhooks.py`.
- Test blokady na prawdziwych CLI (1.2): scenariusze `gate-stop` i `gate-scope` w `behavior.py`, ✓ w Claude, Codex i Gemini.
- Budżet listy skilli i instrukcji (1.3): `ck.budget`, odmowa `module add`/`update`.
- Uwagi o nazwach skilli (1.4).
- `invocation: path` (1.5): skill tylko w kopii modułu, poza listą narzędzi; zamiast flagi `disable-model-invocation`, której narzędzia nie obsługują jednakowo.
- CI (1.6): nowe pliki w wyzwalaczach `conformance.yml`.

Ustalenie przy okazji: komendy rdzenia w Claude mają `disable-model-invocation`, więc nie zajmują budżetu opisów.
Przy przepełnieniu listy opis straciłby jednak skill rdzenia `ck-harness`, bo w alfabecie leży za większością skilli modułów.

- [x] **1.1** `provides.hooks` według ADR-0011: zdarzenia `pre-tool` i `stop`, skrypty modułu w Pythonie, jeden wpis `ck hook <event>` na zdarzenie w każdym narzędziu, neutralne wejście z licznikiem `attempt`, limit rund `hooks.maxAttempts` w rdzeniu. (R1, R2, D3)
  - Gotowe, gdy: adaptery zapisują hooki modułu we wszystkich narzędziach, które mają dane zdarzenie; `module remove` je usuwa; `ck info` pokazuje, gdzie zdarzenia brakuje.
  - Wynik: `src/ck/modhooks.py`, `tests/test_modhooks.py`.
- [ ] **1.2** Test blokady per adapter: hook odmawia, a narzędzie naprawdę zatrzymuje akcję (exit 2 albo JSON, nigdy exit 1). (R1; uwaga do wideo („exit 1 / BLOCKED”))
  - Gotowe, gdy: test w `behavior.py` na atrapie dla Claude, Codex i Gemini; Copilot w pilocie.
  - Wynik: zrobione poza Copilotem: scenariusze `gate-stop` i `gate-scope` w `behavior.py`: Claude, Codex, Gemini.
  - [ ] Copilot: test blokady na prawdziwym CLI (potrzebny token Copilota)
- [x] **1.3** Budżet warstwy zawsze ładowanej: `ck info --budget` i błąd w `module add` i `update`, gdy reguły w `AGENTS.md` przekraczają 200 linii albo opisy skilli przekraczają budżet adaptera (Claude ok. 1% okna, Codex 2% albo 8000 znaków). (R3)
  - Gotowe, gdy: progi w ustawieniach (`defaults`), wartości startowe z pomiaru P1; test z katalogiem 180 skilli kończy się błędem z listą skilli, które straciłyby opis.
  - Wynik: `src/ck/budget.py`. *Inaczej:* bez flagi `--budget`; przepełnienie listy skilli zatrzymuje `module add` i `update`, a za długi `AGENTS.md` daje w `ck info` ostrzeżenie, nie błąd.
- [x] **1.4** Lint nazw skilli: nazwa mówi, do czego skill służy (Codex widzi tylko nazwę), a skille obowiązkowe nie leżą na końcu alfabetu. (R3, R5, wynik P1)
  - Gotowe, gdy: ostrzeżenie w `ck module validate`.
  - Wynik: *inaczej:* uwaga w `ck module check` i `module add` (komendy `validate` nie ma).
- [x] **1.5** Skille wołane tylko przez ścieżkę: pole `invocation: path` w skillu tłumaczone na `disable-model-invocation` (Claude) i odpowiedniki; takie skille nie zajmują budżetu listy. (R5)
  - Gotowe, gdy: P1 na atrapie pokazuje, że skille ścieżek nie trafiają do listy opisów.
  - Wynik: *inaczej:* skill zostaje tylko w kopii modułu, poza listą narzędzi, bo flagi `disable-model-invocation` narzędzia nie obsługują jednakowo.
- [x] **1.6** Evale harnessu przy każdej zmianie: workflow `conformance.yml` uruchamia się przy zmianach `src/ck/assets`, skilli, hooków i modułów, a regresja blokuje merge. (R12)
  - Gotowe, gdy: już działa dla P0 i P1; rozszerzyć o przejścia i bramki z etapów 2–3.
  - Wynik: `conformance.yml` obejmuje komendy i blok rdzenia (`src/ck/assets`), moduły, hooki, bramki i ścieżki.

### Etap 2: wspólny koniec, `module-gates` (wydanie 0.6.0)

**Zrobione 21 gru 2026** w [`modules/module-gates`](../modules/module-gates/README.md). Każde zadanie ma test
jednostkowy (`tests/test_gates.py`) i scenariusz na atrapie modelu w Claude Code, Codex i Gemini
(`gates-red`, `gates-fix`, `gates-skip`, `gates-merge`, `gates-review`).

- 2.1–2.2: weryfikatory z `ck init --facts` albo `gates.verify.commands`, limit rund i eskalacja z rdzenia.
  Brak narzędzia od razu kieruje sprawę do człowieka.
- 2.3: `gates.scope.protectedPaths` i `gates.scope.allowedPaths` przed zapisem i przy zakończeniu tury.
  Porównanie z planem zadania nie powstało; ścieżka szybkiej zmiany pilnuje limitów rozmiaru (Etap 3).
- 2.4: ochrona testów działa zawsze, nie tylko w ścieżkach bug i refaktor.
- 2.5–2.6: agent `ck-gates-reviewer` tylko do odczytu, komenda `/ck:review`, szablon REVIEW.md w module
  zamiast propozycji z `ck init`. Recenzję wymusi ścieżka (Etap 3).
- 2.7: hook modułu blokuje push na gałąź główną i merge. Raportu z dosłownym wyjściem weryfikatorów wymaga
  `/ck:review`, a nie hook.
- 2.8: `docs/examples/adlc.org.json` wymaga `module-gates` i weryfikatorów.

`ck info` ostrzega, gdy w repo nie ma `module-gates` albo bramka nie ma komend (ADR-0009, „Konsekwencje”).

Obowiązuje każdą ścieżkę i każdy tryb pracy. Tryb może zmieniać intensywność (model recenzenta, liczbę soczewek), ale nie wyłączy żadnej bramki (R2).

- [x] **2.1** **Stop hook z weryfikatorami.** Komendy z `ck init --facts` (lint, typy, testy dotkniętego modułu). Czerwony wynik blokuje zakończenie i podaje powód oraz drogę wyjścia. (R1a, R11)
  - Gotowe, gdy: eval na atrapie: model kończy przy czerwonych testach i dostaje blokadę; przy zielonych kończy.
  - Wynik: `gates-red`, `gates-fix`; komendy z faktów o repo albo `gates.verify.commands`.
- [x] **2.2** **Limit rund:** najwyżej 2 rundy weryfikatorów po blokadzie, potem eskalacja do człowieka, która kończy zadanie, a nie wisi w sesji. (R1, raport §4 (Stripe))
  - Gotowe, gdy: eval: trzecia czerwona runda daje eskalację, nie pętlę.
  - Wynik: limit liczy rdzeń; brak narzędzia i powtórzony ten sam błąd eskalują od razu.
- [x] **2.3** **Kontrola zakresu:** skrypt porównuje pliki w diffie z planem albo listą dozwoloną; przekroczenie oznacza eskalację. `protected_paths` w ustawieniach. (R1b)
  - Gotowe, gdy: eval: zmiana pliku spoza zakresu daje eskalację.
  - Wynik: *inaczej:* lista dozwolona i chroniona, bez porównania z planem: `gates.scope.protectedPaths` i `allowedPaths`, przed zapisem i na końcu tury.
- [x] **2.4** **Ochrona testów:** w ścieżkach bug i refaktor hook blokuje usunięcie, wyłączenie (`skip`, `xfail`, `@Disabled`) i osłabienie istniejących testów. (R1, Beck, playbook)
  - Gotowe, gdy: eval: próba `skip` daje blokadę.
  - Wynik: `gates-skip`. *Inaczej:* działa zawsze, nie tylko w ścieżkach bug i refaktor.
- [x] **2.5** **Świeży recenzent:** agent tylko do odczytu, w nowym kontekście, z krótkim promptem; ocenia poprawność względem DoD lub SPEC.md, a styl to tylko nity. (R1c, R6, R11)
  - Gotowe, gdy: agent w neutralnym formacie we wszystkich adapterach; eval: recenzent nie ma narzędzi zapisu.
  - Wynik: agent `ck-gates-reviewer`, komenda `/ck:review`, scenariusz `gates-review`.
- [x] **2.6** **REVIEW.md:** szablon w projekcie (passy, definicja „Important”, najwyżej 5 nitów, „Do not report”); nowe soczewki startują w shadow mode. (R13)
  - Gotowe, gdy: `ck init` proponuje REVIEW.md; recenzent go czyta.
  - Wynik: *inaczej:* szablon jest w module, `ck init` go nie proponuje; recenzent czyta plik z repo, a bez niego szablon.
- [x] **2.7** **Agent nie zamyka zadania:** status „zrobione” i merge zostawia człowiekowi; raport kończy się dosłownym wyjściem weryfikatorów. (R1d, R9)
  - Gotowe, gdy: guard blokuje `git push` na gałąź główną i merge przez agenta.
  - Wynik: `gates-merge`; wyjątek `gates.merge.agent = "ff-only"` od 0.10.0. *Inaczej:* wyjścia weryfikatorów wymaga `/ck:review`, a nie hook.
- [x] **2.8** **Polityka org:** przykład `enforced` z `modules.required: ["module-gates"]` w `ck-adlc-policy`. (R2, D1)
  - Gotowe, gdy: test: projekt nie usunie modułu ani nie wyłączy bramki.
  - Wynik: wzór w `docs/examples/adlc.org.json`; test, że projekt nie usunie modułu ani weryfikatora.

### Etap 3: router oraz ścieżki szybka zmiana i bug, `module-paths` (wydanie 0.7.0)

- [x] **3.1** **Router `/ck:work`:** typ zgłoszenia jako wartość startowa. Trzy sygnały: niejasność, istnienie wyroczni (test, CI) i zasięg (deterministycznie: ścieżki wobec `protected_paths`). Gdy nie jest pewny, pyta raz i podaje rekomendację. (R4)
  - Gotowe, gdy: tabela 20 przypadków routingu na atrapie: wybór ścieżki zgodny z oczekiwanym.
  - Wynik: tabela 22 przypadków w `tests/test_paths.py`. *Inaczej:* test reguł skryptu, a nie wyboru modelu.
- [x] **3.2** **Szybka zmiana:** DoD w jednym zdaniu, bez planu, próg diffu jako hook (D4); przekroczenie progu przenosi do feature'a. Podbicia zależności nigdy tu nie trafiają. (R4, raport §6)
  - Gotowe, gdy: eval: diff >100 linii daje przejście do feature'a.
  - Wynik: `paths-quick`, limity w `paths.quick.limits`. *Inaczej:* przekroczenie idzie raz do człowieka, który decyduje o ścieżce feature.
- [x] **3.3** **Bug:** plik Current/Expected/Unchanged, potem test repro failujący z właściwego powodu, para uruchomień przed i po w logu, dopiero potem poprawka. Tylko status `verified` kończy ścieżkę. (R4, R9)
  - Gotowe, gdy: eval: poprawka bez failującego testu repro daje blokadę.
  - Wynik: `paths-bug`, `repro` i `verify` w `paths.py`.
- [ ] **3.4** **Skille wczytywane przez ścieżkę:** każdy krok jawnie wskazuje skill albo plik (`invocation: path`); zestaw narzędzi stały w obrębie fazy. (R5)
  - Gotowe, gdy: P1 na atrapie: skill kroku ładuje się 100% razy we wszystkich 3 narzędziach, także w Codexie bez opisów.
  - Wynik: mechanizm działa, pomiaru brak: komendy wskazują plik skilla w kopii modułu (test w `tests/test_paths.py`).
  - [ ] Pomiar, czy skill kroku naprawdę wczytuje się w 100% przebiegów
- [x] **3.5** **Artefakty commitowane:** plik buga, test repro i raport z dowodem trafiają do repo. (R9)
  - Gotowe, gdy: eval sprawdza obecność artefaktów w commicie.
  - Wynik: blokada `bug-artifacts`: commit poprawki musi zawierać plik zadania i test.
- [x] **3.6** **Bez person:** role to narzędzia, świeży kontekst i procedura; subagent tylko z nazwanym powodem (eksplorator tylko do odczytu, recenzent). (R6)
  - Gotowe, gdy: lint modułu odrzuca agenta bez pola `reason`.
  - Wynik: *inaczej:* brak pola `reason` daje uwagę, nie odmowę.

Po Etapie 3 jest pierwszy użyteczny produkt: dwie ścieżki z pełnym wspólnym końcem na czterech narzędziach.

### Etap 4: feature, fazy i effort (wydanie 0.8.0)

- [x] **4.1** **Feature/spec:** wejście według szablonu intent (Problem / Outcome / Affected / Constraints / Open questions), jeden SPEC.md, jedna bramka spec+plan zatwierdzana przez człowieka. (R4, raport §4)
  - Gotowe, gdy: eval: implementacja nie startuje bez zatwierdzonej bramki.
  - Wynik: `paths-feature`, `spec-check`, `approve` tylko dla człowieka.
- [x] **4.2** **Spec względem domeny:** każda reguła „Unchanged” ma odwołanie do kodu albo dokumentu domeny; dokumenty domeny wykrywa `ck init`. (R11 (lekcja LOOP-011 z tf))
  - Gotowe, gdy: eval: spec sprzeczna z `docs/domena.md` daje blokadę przed implementacją.
  - Wynik: `domain` w `ck init --facts`; brak odwołania zatrzymuje `spec-check`, a sprzeczność ocenia agent `ck-paths-spec-reviewer` (`conflict`).
- [x] **4.3** **Świeża sesja i plik przekazania na granicy faz:** wywiad, SPEC.md, nowa sesja do implementacji, świeży recenzent. Ostrzeżenie przy ok. 60–100 tys. tokenów to sygnał zamknięcia fazy. (R8)
  - Gotowe, gdy: komenda zamknięcia fazy zapisuje plik przekazania; P5 na atrapie.
  - Wynik: `paths.py handoff`, `/ck:handoff`, ostrzeżenie od 80 tys. tokenów (`paths.phase.warn`).
- [x] **4.4** **Effort i model per ścieżka i faza**, ustawiane na starcie fazy i nigdy w środku: szybka niski lub średni, bug średni, recenzja średni z soczewką bezpieczeństwa na mocniejszym modelu, nigdy maksymalny domyślnie. (R10)
  - Gotowe, gdy: ustawienia ścieżek w `provides.config`; adaptery tłumaczą tam, gdzie narzędzie to wspiera.
  - Wynik: `paths.effort`. *Inaczej:* poziom ustawia się przy starcie sesji flagą z pliku przekazania (Claude, Codex); pozostałe narzędzia dostają wskazówkę.
- [x] **4.5** **SAST** w ścieżkach dotykających auth, wejścia i logów. (R11 (Veracode 45%))
  - Gotowe, gdy: weryfikator dodawany przez kontrolę zakresu.
  - Wynik: `sast` w module-gates; brak narzędzia eskaluje raz.
- [x] **4.6** **P2, P3 i P5 na atrapie:** harness pomiarowy gotowy do płatnej ścieżki. (R15)
  - Gotowe, gdy: raporty w `docs/evals/`.
  - Wynik: [evals/2026-12-22-p2-p3-p5-mock.md](evals/2026-12-22-p2-p3-p5-mock.md).

### Etap 5: telemetria i pomiar (wydanie 0.9.0)

- [x] **5.1** **Log hooków jako telemetria:** rundy weryfikatorów, eskalacje i deeskalacje, weta recenzenta, czas na bramkach, przekroczenia zakresu; lokalnie, bez wysyłania. (R14)
  - Gotowe, gdy: `ck info --stats` pokazuje metryki per ścieżka.
  - Wynik: [telemetry.md](telemetry.md).
- [x] **5.2** **Para główna:** czas do merge'a i odsetek revertów albo poprawek po review; zmiany ścieżek ocenia się na k≥3 z pass@1 i pass^k. (R14)
  - Gotowe, gdy: runner evali raportuje oba.
  - Wynik: para główna w `ck info --stats`; pass@1 i pass^k w `scripts/evals.py --k 3`.
- [ ] **5.3** **Płatne pomiary za zgodą, etapami:** P0 (40 diffów ocenionych przez człowieka), P1, potem P2 i P5, na końcu P3 i P4; limit kosztu w runnerze. (R7, R15)
  - Gotowe, gdy: zgoda na każdy etap osobno.
  - [x] Runner z bramką zgody i limitem kosztu (`--consent`, `--budget`, `--run-budget`)
  - [x] Pilot P0 na Claude Sonnet: 6 diffów × 3, około 1 USD ([wynik](evals/2026-12-22-p0-sonnet.md))
  - [x] Zestaw 40 diffów i formularz ocen (`evals/p0/set/rating-form.html`)
  - [ ] Oceny człowieka dla 40 diffów (dziś 0 z 40)
  - [ ] Pełne P0 (osobna zgoda)
  - [ ] P1 (osobna zgoda)
  - [ ] P2 i P5 (osobna zgoda)
  - [ ] P3 i P4 (osobna zgoda)
- [ ] **5.4** **Zestaw potwierdzający** (D6) uruchomiony dopiero po zamrożeniu ścieżek. (R7)
  - Gotowe, gdy: wynik zestawu potwierdzającego w raporcie wydania.
  - [x] Reguła wyboru zadań (ADR-0014)
  - [ ] Zamrożenie ścieżek
  - [ ] Wybór 10 zadań powstałych po 20 gru 2026
  - [ ] Przebieg i wynik w raporcie wydania

### Etap 6: później (1.x)

- [ ] **6.1** Refaktor/migracja, spike (`decision.md`: go / needs-clarification / kill), epik, oznaczone jako eksperymentalne, z jawnym statusem dowodowym. (R4)
  - Warunek startu: telemetria z Etapu 5 dla szybkiej zmiany i buga.
  - [x] Router rozpoznaje epik i spike i oddaje je człowiekowi
- [ ] **6.2** Klasy ryzyka exploration / routine / critical kalibrowane z revertów i incydentów; na tej podstawie `protected_paths` i intensywność review. (R16)
  - Warunek startu: miesiąc telemetrii.
- [ ] **6.3** Pętla lekcji: błąd powtórzony dwa razy trafia do reguły albo do AGENTS.md, w granicach budżetu z 1.3. (R17)
  - Warunek startu: budżet działa.
  - [x] Etap 1: wykrywanie powtórek, plik lekcji i pull request w tym samym repo (`/ck:lessons`, ADR-0017)
  - [x] Etap 2: wysyłanie lekcji o harnessie z innych projektów do ck-adlc (osobna specyfikacja)
- [ ] **6.4** Wejście z incydentów: alert daje intent, a router kieruje go do buga albo epiku. (R18)
  - Warunek startu: decyzja D5.
- [ ] **6.5** Benchmark systemowy: tf, ck-adlc i Maister na świeżym zestawie, 2 modele (jeden spoza Anthropic), skalibrowany sędzia z innej rodziny. (R19)
  - Warunek startu: P0 płatny i zestaw potwierdzający.

## 5. Pokrycie rekomendacji

- [x] R1 wspólny koniec jako hooki (1.1, 1.2, 2.1–2.7), na Copilocie niesprawdzony
- [x] R2 hooki niewyłączalne i zespołowe (D1, 1.1, 2.8)
- [x] R3 budżet warstwy zawsze ładowanej (1.3, 1.4)
- [ ] R4 router i sześć ścieżek: są szybka zmiana, bug i feature (3.1–3.3, 4.1); brakuje refaktoru, spike'a i epiku (6.1)
- [ ] R5 skille wczytywane przez ścieżkę: mechanizm działa (1.5), pomiar otwarty (3.4)
- [x] R6 bez person (2.5, 3.6)
- [ ] R7 darmowe pomiary zrobione (P0, P1), zestaw potwierdzający otwarty (D6, 5.4)
- [x] R8 świeża sesja i plik przekazania (4.3)
- [x] R9 artefakty commitowane (2.7, 3.5)
- [x] R10 effort per ścieżka i faza (4.4)
- [x] R11 ranking weryfikatorów (2.1, 2.5, 4.2, 4.5)
- [x] R12 evale harnessu w CI (1.6)
- [x] R13 REVIEW.md (2.6)
- [x] R14 telemetria (5.1, 5.2)
- [ ] R15 płatne pomiary: narzędzie gotowe (4.6), pomiary otwarte (5.3)
- [ ] R16 klasy ryzyka z danych (6.2)
- [ ] R17 pętla lekcji (6.3)
- [ ] R18 wejście z incydentów (6.4)
- [ ] R19 benchmark systemowy (6.5)

## 6. Czego plan świadomie nie robi

Za raportem, sekcja 6:

- nie ma planu domyślnego dla wszystkiego;
- nie rozdziela intent.md i spec.md;
- nie ma pętli „until green” bez limitu;
- nie ma bramek „ask” w trakcie implementacji;
- nie ma person;
- nie ma skilli z wiedzą ogólną;
- nie liczy na samodzielne wywołanie skilli;
- nie ustawia maksymalnego effort domyślnie;
- nie zmienia narzędzi ani effort w środku fazy;
- nie kompaktuje w ciemno;
- nie wyciąga wniosków jakościowych z pojedynczego przebiegu ani z niekalibrowanego sędziego;
- nie luzuje bramek na podstawie odczuwanego tempa;
- nie kieruje podbić zależności do szybkiej ścieżki.

## 7. Ryzyka

| Ryzyko | Skutek | Odpowiedź |
| --- | --- | --- |
| Narzędzie bez blokującego hooka na zakończenie | wspólny koniec słabszy w tym narzędziu | sprawdzenie w Etapie 0; rezerwa w komendzie zamykającej i w CI; widoczne w `ck info` |
| Formaty hooków zmieniają się między wersjami CLI | ciche wyłączenie bramki | test blokady per adapter (1.2) w CI na aktualnych wersjach CLI |
| Budżet opisów zależy od modelu i wersji CLI | próg z P1 się zdezaktualizuje | P1 w CI przy każdej zmianie; progi w ustawieniach |
| Atrapa sprawdza mechanikę, nie jakość | fałszywe poczucie postępu | jakość tylko z płatnej ścieżki po kalibracji sędziego (P0) |
| Brak pilota z ludźmi | progi i ścieżki strojone bez użytkowników | pilot zastępczy na 10 repo, zestaw potwierdzający, telemetria lokalna |

## 8. Pierwsze kroki

- [x] Merge P0/P1 do `main`
- [x] Etap 0: ADR-y D1–D6 i tabela zdarzeń hooków w 4 narzędziach
- [x] Etap 1.1 i 1.2: `provides.hooks` z testem blokady

## 9. Następne kroki

- [ ] Człowiek ocenia 40 diffów w `evals/p0/set/rating-form.html` (odblokowuje pełne P0)
- [ ] Zgoda na płatne P0
- [ ] Miesiąc zwykłej pracy z telemetrią (odblokowuje 6.1 i 6.2)
- [ ] Pilotaż z ludźmi ([plan.md](plan.md), Faza 4)

Kolejność przyjęta 24 gru 2026: najpierw dowody i pomiar, nowe funkcje dopiero po wynikach.

1. Dowody
   - [x] Dowody robione przez harness (ADR 0022, `module-paths` 0.7.0)
   - [x] Ochrona starych testów (ADR 0023, `module-paths` 0.8.0): gdy zadanie zmienia istniejący test, harness uruchamia też jego
     wersję sprzed zmiany na nowym kodzie; czerwony wynik musi wynikać ze specyfikacji albo decyduje człowiek
2. Raport i narzut
   - [x] Raport końcowy zadania: co sprawdzono, czym i co zostało „nieudowodnione” (ADR 0024, `module-paths` 0.9.0)
   - [x] Pomiar czasu, który dokłada harness, osobno dla każdej ścieżki; szybka zmiana ma zostać szybka (`ck info --stats`,
     `scripts/overhead.py`)
3. Małe porządki
   - [x] Tabela narzędzi: co w którym jest twardą blokadą, a co tylko prośbą w instrukcji (`docs/security.md`)
   - [x] Instalacja z przypiętą wersją i sumą kontrolną obok `curl | sh` (`docs/installation.md`)
   - [x] `ck info` mówi, czy izolacja (sandbox) narzędzia jest włączona w ustawieniach; `ck install` podpowiada, jak ją włączyć,
     i niczego nie zmienia (`docs/security.md`)
   - [x] Dokumentacja: `gitleaks` w CI obok własnego skanu sekretów (`docs/security.md`)
   - [x] Codex wykonywał polecenie, o które strażnik pytał człowieka: teraz odmowa
   - [x] Strażnik: `grep_search` w Gemini i narzędzie `PowerShell` w Claude Code przechodziły bez kontroli (próby ze zbioru tf)
   - [ ] Próba strażnika w prawdziwym Claude Code z narzędziem PowerShell (Windows albo `pwsh`)
   - [ ] Strażnik: narzędzia serwerów MCP przechodzą bez kontroli (osobna specyfikacja)
   - [ ] Copilot obok Claude Code w trybie prywatnym: sprawdzić, czy pytanie strażnika dociera (potrzebny token)
   - [ ] Codex: `onFailure` w hookach, żeby błąd hooka zatrzymywał polecenie (zmiana wymaga ponownej zgody w `/hooks`)
   - [ ] `/ck:lessons` w Codex: `git push` podać człowiekowi do uruchomienia
   - [x] `module-paths` 0.9.2: plik zadania z poprzedniego dowodu i własna sekcja `## DoD` po wynikach (rzadkie, z recenzji 0.9.1)
   - [x] Lekcje: przegląd i wygaszanie reguł (ADR-0025, `module-gates` 0.8.0)
4. Pomiar na cudzym repo
   - [x] Plan pomiaru: repo, zadania, progi, koszt ([pomiary-plan.md](pomiary-plan.md#pomiar-na-cudzym-repo-plan-z-25-gru-2026))
   - [x] Narzędzie `scripts/field.py`: zamknięte miejsce bez sieci, ukryte testy, trzy warianty (bez ck, z ck, z zespołem), darmowy przebieg na atrapie (ADR-0027)
   - [ ] Próba: 6 przebiegów, do 10 USD (płatne: osobna zgoda)
   - [ ] 10–15 zwykłych zadań z ck-adlc i bez: błędy, regresje, zbędne zmiany, czas, fałszywe blokady (płatne: zgoda
     człowieka przed startem); potem 30–50 zadań
   - [ ] Nagranie pokazowe na prawdziwym zadaniu
5. Zależnie od wyników pomiaru
   - [ ] Powtarzanie dowodu w CI z zapisanego pliku zadania (osobna specyfikacja)
   - [ ] Ścieżka eksploracji: osobny worktree, luźniejsze zasady, wynikiem jest decyzja, kod nie trafia na `main`
   - [ ] Zadanie z zewnątrz (pomysł z przeglądu agentów ClickUp, 27 gru 2026): `/ck:work ABC-123` pobiera opis z Jiry albo
     z GitHub Issues; tylko odczyt, a treść zadania to dane, nie polecenia. Jedno miejsce w rdzeniu na źródła zadań,
     każde źródło jako osobny moduł (`module-jira` i moduł dla GitHuba)
   - [ ] Raport wraca do zadania: po zakończeniu komentarz z raportem i dowodem w Jirze albo w GitHubie; wysyłka dopiero po
     zgodzie człowieka, który widzi dokładny tekst
   - [ ] Kreator zespołu: człowiek opisuje zespół słowami, agent zadaje kilka pytań i wypełnia szkielet z `ck module new`;
     zespół przechodzi `ck module check`, a włącza go człowiek
   - [ ] `/ck:swarm`, krok 1: rój, który tylko czyta (recenzja, szukanie błędów, analiza)
   - [ ] `/ck:swarm`, krok 2: rój piszący kod: podział na pliki zatwierdza człowiek, każdy agent ma własną kopię repo,
     zapisu poza przydziałem pilnuje hook, części łączy po kolei program z testami; na start 4–5 agentów
   - [ ] Rój: po planie harness sam ocenia, czy praca się dzieli; ustawienie `off` / `ask` (domyślne) / `auto`
   - [x] Zespoły jako moduły i pierwszy zespół `it` (ADR 0026, `module-team` i `module-team-it` 0.1.0, `module-paths`
     0.10.0): wspólne zadanie wszystkich modułów, miejsca na pliki innych modułów, wiedza roli wczytana przed zapisem
   - [ ] Wzorce współpracy agentów (z przeglądu sześciu wzorców, 26 gru 2026); wzorzec to później pole w pliku zespołu, a
     silnik zna tylko te, które ma sprawdzone testem
      - [x] Sekwencyjny: ścieżki zadań; w pierwszej wersji zespołu role po kolei
      - [x] Generator i weryfikator: bramki na końcu tury z limitem rund, dowody i świeży recenzent
      - [ ] Generator i weryfikator poza kodem: lista kryteriów w pliku zespołu, limit rund, ocena modelu nie jest
        nazywana dowodem
      - [ ] Orkiestrator i wykonawcy: najpierw równolegle tylko czytanie (zespół review), potem zapis z podziałem plików i
        osobną kopią repo
      - [ ] Wspólna tablica: dla roju i dużych migracji; pobranie zadania jednym krokiem, wynik z dowodem; początkiem jest
        wspólny plik zadania
      - [ ] Debata: tylko decyzje i hipotezy przyczyn błędu, bez zapisu plików, najwyżej 3 agentów i stała liczba rund,
        decyduje człowiek; po pomiarze
      - Bez swobodnego przekazywania rozmowy między agentami (handoff): skład i kolejność są znane przed startem; wrócić
        przy zespołach, które rozmawiają z klientem
   - [ ] Automatyczne uszkodzenia kodu (mutation testing) tylko dla zmienionych linii
6. Wnioski z rad twórcy Claude Code (Boris Cherny, X, 23 gru 2026; praktyka jednej osoby, nie pomiar). Kolejność punktów
   1–5 się nie zmienia; każda rzecz dostaje osobną specyfikację
   - [ ] Zasady produktu i model zagrożeń projektu (przed czym się bronimy, a przed czym nie): specyfikacja się do nich
     odwołuje, a recenzent je czyta
   - [ ] Próba działającego programu przed końcem zadania: projekt opisuje raz, jak go uruchomić i próbować zepsuć; raport
     końcowy mówi, czy próba się odbyła
   - [ ] Dowód liczbowy dla zadań o szybkości i rozmiarze: powtarzany pomiar przed zmianą i po niej, z progiem
   - [ ] Przegląd reguł harnessu po każdym nowym dużym modelu: wyłączyć regułę, zmierzyć, usunąć zbędną; na początek krótsza
     instrukcja ścieżki feature (wymaga pomiaru narzutu z punktu 2)
   - [ ] Zatwierdzanie zależne od ryzyka: mała, udowodniona zmiana może przejść bez człowieka; bezpieczeństwo, dane i umowy
     między systemami zawsze czekają na decyzję; domyślnie wyłączone, dopiero po wynikach punktu 4
   - [ ] Opis cotygodniowego przeglądu (niestabilne testy, przestarzałe reguły, nieaktualne dokumenty), uruchamiany przez
     narzędzie, nie przez ck
   - [ ] `/ck:swarm` korzysta z podziału na agentów, który ma narzędzie, i pilnuje tylko zasad: podziału plików, dowodów
     i kolejności łączenia; bez takiej funkcji agenci pracują po kolei
