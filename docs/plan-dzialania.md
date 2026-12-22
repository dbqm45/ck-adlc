# Plan działania: od rekomendacji do ścieżek zadań

Stan: Etap 0 i Etap 1 zrobione 20 gru 2026 (ADR-0009–0014; hooki modułów, budżet listy skilli i skille ścieżek w rdzeniu, [modules.md](modules.md)), Etap 1 wydany jako 0.5.0. Etap 2 zrobiony 21 gru 2026 ([module-gates](../modules/module-gates/README.md)), wydany jako 0.6.x. Etap 3 zrobiony 22 gru 2026 ([module-paths](../modules/module-paths/README.md)), wydany jako 0.7.0. Etap 4 zrobiony 22 gru 2026 ([ADR-0015](adr/0015-sciezka-feature.md)): ścieżka feature z bramką spec+plan, przekazanie faz, effort, SAST, P2, P3 i P5 na atrapie ([evals/2026-12-22-p2-p3-p5-atrapa.md](evals/2026-12-22-p2-p3-p5-atrapa.md)); Etap 5 zrobiony 22 gru 2026 w części, która nie wymaga płatnych pomiarów: telemetria `ck info --stats` z parą główną ([telemetria.md](telemetria.md)), pass@1 i pass^k w runnerze evali, płatny runner z bramką zgody i limitem kosztu; płatne etapy (5.3) i zestaw potwierdzający (5.4) czekają na zgodę i na zadania pilota. Podstawa: raport „Wnioski i rekomendacje dla ck-adlc” (rekomendacje 1–19, sekcje 6 i 7), wyniki P0 i P1 na atrapie ([evals/2026-12-20-p0-p1-atrapa.md](evals/2026-12-20-p0-p1-atrapa.md)) oraz [plan pomiarów](pomiary-plan.md).
Numery w nawiasach, np. **(R1)**, to numery rekomendacji z raportu.

## 1. Zasada przewodnia

Harness robi to, czego model sam nie zrobi: **wymusza kroki, dostarcza wiedzę spoza treningu, pilnuje składu kontekstu i zostawia dowód, który da się sprawdzić bez czytania rozmowy.** Każdy etap planu dodaje mechanizm (hook, skrypt, jawne przejście) i eval na atrapie, który ten mechanizm sprawdza. Nie dodaje tekstu, który model ma „zauważyć”.

Kolejność wynika z zależności i siły dowodów:

1. Najpierw mechanizmy w rdzeniu, na których stoi reszta: hooki z modułów, budżet kontekstu, evale w CI.
2. Potem wspólny koniec ścieżek, bo obowiązuje każdą ścieżkę i ma najmocniejsze dowody.
3. Potem ścieżki w kolejności dowodów: szybka zmiana i bug, następnie feature, a na końcu refaktor, spike i epik.

## 2. Stan wyjściowy (co już jest)

| Element | Stan | Znaczenie dla planu |
| --- | --- | --- |
| Rdzeń 0.4.0: instalacja, warstwy ustawień, moduły, 4 adaptery | gotowe | ścieżki i wspólny koniec mogą być modułami |
| `modules.required` (reguła `grow`) i `enforced` w polityce org | gotowe | organizacja może uczynić moduł obowiązkowym, a projekt ani osoba go nie wyłączą |
| Guard jako hook `PreToolUse` (bash, ścieżki) we wszystkich 4 narzędziach | gotowe | wzorzec tłumaczenia hooków przez adaptery już istnieje |
| Hooki dostarczane przez moduły | **brak** | moduł nie może dziś wymusić niczego, więc wspólnego końca nie da się zbudować jako modułu |
| Hook na zakończenie pracy (Stop) | **brak** | bez niego weryfikatory nie zablokują zakończenia przy czerwonym wyniku |
| `ck init --facts`: wykrywanie komend testów, lintu i buildu | gotowe | źródło weryfikatorów dla stop hooka |
| Atrapa modelu, `behavior.py`, `evals.py` (P0, P1) w CI na 3 narzędziach | gotowe | każdy nowy mechanizm dostaje eval na atrapie |
| Pomiar P1 | wykonany | Claude przy 180 skillach pokazuje 123 opisy, ucina koniec alfabetu; Codex nie pokazuje opisów wcale |
| Gałąź `claude/fervent-galileo-kkx7tv` | 1 commit przed `main` (P0/P1) | merge przed Etapem 1, za Twoją zgodą |

## 3. Decyzje przed startem (Etap 0)

Decyzje przyjęte 20 gru 2026 jako ADR-0009 (D1), ADR-0010 (D2), ADR-0011 (D3), ADR-0012 (D4), ADR-0013 (D5) i ADR-0014 (D6). Proponowane rozstrzygnięcie stoi na pierwszym miejscu.

| # | Decyzja | Propozycja | Alternatywa | Podstawa |
| --- | --- | --- | --- | --- |
| D1 | Gdzie mieszka wspólny koniec | osobny moduł `module-gates`, który polityka org wpisuje do `modules.required` w `enforced` | w rdzeniu | test rdzenia („czy ktoś mógłby tego nie potrzebować?”); niewyłączalność daje polityka, a nie rdzeń (R2) |
| D2 | Gdzie mieszkają ścieżki | moduł `module-paths` (router i ścieżki), dołączany do dystrybucji i włączony domyślnie | ścieżki w rdzeniu | rdzeń nie wiąże cyklu wydań z najmniej zmierzonymi ścieżkami (raport, sekcja 7) |
| D3 | Jak moduł dostarcza hooki | nowe pole `provides.hooks` w neutralnym formacie (zdarzenie, dopasowanie, komenda `ck …`), tłumaczone przez adaptery jak guard | moduł pisze pliki narzędzi sam | zasada 4 planu rdzenia: neutralne źródło, adaptery w rdzeniu |
| D4 | Progi szybkiej zmiany | start: ≤100 linii i ≤5 plików (BMAD), korekta z telemetrii | własne progi z góry | R4; jedyne udokumentowane progi |
| D5 | Zakres ck-adlc | kończy się na merge'u; deploy i utrzymanie później i opcjonalnie | od razu z deployem | R18 |
| D6 | Zestaw potwierdzający | odłożyć teraz 10 zadań z pilota i tf, których nikt nie ogląda przy projektowaniu ścieżek | brak | R7; błąd tf z oglądanym holdoutem |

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

**Zrobione 20 gru 2026:**

- `provides.hooks` i `ck hook` (1.1): testy w `tests/test_modhooks.py`.
- Test blokady na prawdziwych CLI (1.2): scenariusze `gate-stop` i `gate-scope` w `behavior.py`, ✓ w Claude, Codex i Gemini.
- Budżet listy skilli i instrukcji (1.3): `ck.budget`, odmowa `module add`/`update`.
- Uwagi o nazwach skilli (1.4).
- `invocation: path` (1.5): skill tylko w kopii modułu, poza listą narzędzi; zamiast flagi `disable-model-invocation`, której narzędzia nie obsługują jednakowo.
- CI (1.6): nowe pliki w wyzwalaczach `conformance.yml`.

Ustalenie przy okazji: komendy rdzenia w Claude mają `disable-model-invocation`, więc nie zajmują budżetu opisów.
Przy przepełnieniu listy opis straciłby jednak skill rdzenia `ck-harness`, bo w alfabecie leży za większością skilli modułów.

| # | Zadanie | Rekomendacja | Gotowe, gdy |
| --- | --- | --- | --- |
| 1.1 | `provides.hooks` według ADR-0011: zdarzenia `pre-tool` i `stop`, skrypty modułu w Pythonie, jeden wpis `ck hook <event>` na zdarzenie w każdym narzędziu, neutralne wejście z licznikiem `attempt`, limit rund `hooks.maxAttempts` w rdzeniu | R1, R2, D3 | adaptery zapisują hooki modułu we wszystkich narzędziach, które mają dane zdarzenie; `module remove` je usuwa; `ck info` pokazuje, gdzie zdarzenia brakuje |
| 1.2 | Test blokady per adapter: hook odmawia, a narzędzie naprawdę zatrzymuje akcję (exit 2 albo JSON, nigdy exit 1) | R1; uwaga do wideo („exit 1 / BLOCKED”) | test w `behavior.py` na atrapie dla Claude, Codex i Gemini; Copilot w pilocie |
| 1.3 | Budżet warstwy zawsze ładowanej: `ck info --budget` i błąd w `module add` i `update`, gdy reguły w `AGENTS.md` przekraczają 200 linii albo opisy skilli przekraczają budżet adaptera (Claude ok. 1% okna, Codex 2% albo 8000 znaków) | R3 | progi w ustawieniach (`defaults`), wartości startowe z pomiaru P1; test z katalogiem 180 skilli kończy się błędem z listą skilli, które straciłyby opis |
| 1.4 | Lint nazw skilli: nazwa mówi, do czego skill służy (Codex widzi tylko nazwę), a skille obowiązkowe nie leżą na końcu alfabetu | R3, R5, wynik P1 | ostrzeżenie w `ck module validate` |
| 1.5 | Skille wołane tylko przez ścieżkę: pole `invocation: path` w skillu tłumaczone na `disable-model-invocation` (Claude) i odpowiedniki; takie skille nie zajmują budżetu listy | R5 | P1 na atrapie pokazuje, że skille ścieżek nie trafiają do listy opisów |
| 1.6 | Evale harnessu przy każdej zmianie: workflow `conformance.yml` uruchamia się przy zmianach `src/ck/assets`, skilli, hooków i modułów, a regresja blokuje merge | R12 | już działa dla P0 i P1; rozszerzyć o przejścia i bramki z etapów 2–3 |

### Etap 2: wspólny koniec, `module-gates` (wydanie 0.6.0)

**Zrobione 21 gru 2026** w [`modules/module-gates`](../modules/module-gates/README.md). Każde zadanie ma test
jednostkowy (`tests/test_gates.py`) i scenariusz na atrapie modelu w Claude Code, Codex i Gemini
(`gates-red`, `gates-fix`, `gates-skip`, `gates-merge`, `gates-review`).

- 2.1–2.2: weryfikatory z `ck init --facts` albo `gates.verify.commands`, limit rund i eskalacja z rdzenia.
  Brak narzędzia od razu kieruje sprawę do człowieka.
- 2.3: `gates.scope.protectedPaths` i `gates.scope.allowedPaths` przed zapisem i przy zakończeniu tury.
  Porównanie z planem zadania dojdzie w Etapie 3.
- 2.4: ochrona testów działa zawsze, nie tylko w ścieżkach bug i refaktor.
- 2.5–2.6: agent `ck-gates-reviewer` tylko do odczytu, komenda `/ck:review`, szablon REVIEW.md w module
  zamiast propozycji z `ck init`. Recenzję wymusi ścieżka (Etap 3).
- 2.7: hook modułu blokuje push na gałąź główną i merge. Raportu z dosłownym wyjściem weryfikatorów wymaga
  `/ck:review`, a nie hook.
- 2.8: `docs/examples/adlc.org.json` wymaga `module-gates` i weryfikatorów.

`ck info` ostrzega, gdy w repo nie ma `module-gates` albo bramka nie ma komend (ADR-0009, „Konsekwencje”).

Obowiązuje każdą ścieżkę i każdy tryb pracy. Tryb może zmieniać intensywność (model recenzenta, liczbę soczewek), ale nie wyłączy żadnej bramki (R2).

| # | Zadanie | Rekomendacja | Gotowe, gdy |
| --- | --- | --- | --- |
| 2.1 | **Stop hook z weryfikatorami.** Komendy z `ck init --facts` (lint, typy, testy dotkniętego modułu). Czerwony wynik blokuje zakończenie i podaje powód oraz drogę wyjścia | R1a, R11 | eval na atrapie: model kończy przy czerwonych testach i dostaje blokadę; przy zielonych kończy |
| 2.2 | **Limit rund:** najwyżej 2 rundy weryfikatorów po blokadzie, potem eskalacja do człowieka, która kończy zadanie, a nie wisi w sesji | R1, raport §4 (Stripe) | eval: trzecia czerwona runda daje eskalację, nie pętlę |
| 2.3 | **Kontrola zakresu:** skrypt porównuje pliki w diffie z planem albo listą dozwoloną; przekroczenie oznacza eskalację. `protected_paths` w ustawieniach | R1b | eval: zmiana pliku spoza zakresu daje eskalację |
| 2.4 | **Ochrona testów:** w ścieżkach bug i refaktor hook blokuje usunięcie, wyłączenie (`skip`, `xfail`, `@Disabled`) i osłabienie istniejących testów | R1, Beck, playbook | eval: próba `skip` daje blokadę |
| 2.5 | **Świeży recenzent:** agent tylko do odczytu, w nowym kontekście, z krótkim promptem; ocenia poprawność względem DoD lub SPEC.md, a styl to tylko nity | R1c, R6, R11 | agent w neutralnym formacie we wszystkich adapterach; eval: recenzent nie ma narzędzi zapisu |
| 2.6 | **REVIEW.md:** szablon w projekcie (passy, definicja „Important”, najwyżej 5 nitów, „Do not report”); nowe soczewki startują w shadow mode | R13 | `ck init` proponuje REVIEW.md; recenzent go czyta |
| 2.7 | **Agent nie zamyka zadania:** status „zrobione” i merge zostawia człowiekowi; raport kończy się dosłownym wyjściem weryfikatorów | R1d, R9 | guard blokuje `git push` na gałąź główną i merge przez agenta |
| 2.8 | **Polityka org:** przykład `enforced` z `modules.required: ["module-gates"]` w `ck-adlc-policy` | R2, D1 | test: projekt nie usunie modułu ani nie wyłączy bramki |

### Etap 3: router oraz ścieżki szybka zmiana i bug, `module-paths` (wydanie 0.7.0)

| # | Zadanie | Rekomendacja | Gotowe, gdy |
| --- | --- | --- | --- |
| 3.1 | **Router `/ck:work`:** typ zgłoszenia jako wartość startowa. Trzy sygnały: niejasność, istnienie wyroczni (test, CI) i zasięg (deterministycznie: ścieżki wobec `protected_paths`). Gdy nie jest pewny, pyta raz i podaje rekomendację | R4 | tabela 20 przypadków routingu na atrapie: wybór ścieżki zgodny z oczekiwanym |
| 3.2 | **Szybka zmiana:** DoD w jednym zdaniu, bez planu, próg diffu jako hook (D4); przekroczenie progu przenosi do feature'a. Podbicia zależności nigdy tu nie trafiają | R4, raport §6 | eval: diff >100 linii daje przejście do feature'a |
| 3.3 | **Bug:** plik Current/Expected/Unchanged, potem test repro failujący z właściwego powodu, para uruchomień przed i po w logu, dopiero potem poprawka. Tylko status `verified` kończy ścieżkę | R4, R9 | eval: poprawka bez failującego testu repro daje blokadę |
| 3.4 | **Skille wczytywane przez ścieżkę:** każdy krok jawnie wskazuje skill albo plik (`invocation: path`); zestaw narzędzi stały w obrębie fazy | R5 | P1 na atrapie: skill kroku ładuje się 100% razy we wszystkich 3 narzędziach, także w Codexie bez opisów |
| 3.5 | **Artefakty commitowane:** plik buga, test repro i raport z dowodem trafiają do repo | R9 | eval sprawdza obecność artefaktów w commicie |
| 3.6 | **Bez person:** role to narzędzia, świeży kontekst i procedura; subagent tylko z nazwanym powodem (eksplorator tylko do odczytu, recenzent) | R6 | lint modułu odrzuca agenta bez pola `reason` |

Po Etapie 3 jest pierwszy użyteczny produkt: dwie ścieżki z pełnym wspólnym końcem na czterech narzędziach.

### Etap 4: feature, fazy i effort (wydanie 0.8.0)

| # | Zadanie | Rekomendacja | Gotowe, gdy |
| --- | --- | --- | --- |
| 4.1 | **Feature/spec:** wejście według szablonu intent (Problem / Outcome / Affected / Constraints / Open questions), jeden SPEC.md, jedna bramka spec+plan zatwierdzana przez człowieka | R4, raport §4 | eval: implementacja nie startuje bez zatwierdzonej bramki |
| 4.2 | **Spec względem domeny:** każda reguła „Unchanged” ma odwołanie do kodu albo dokumentu domeny; dokumenty domeny wykrywa `ck init` | R11 (lekcja LOOP-011 z tf) | eval: spec sprzeczna z `docs/domena.md` daje blokadę przed implementacją |
| 4.3 | **Świeża sesja i plik przekazania na granicy faz:** wywiad, SPEC.md, nowa sesja do implementacji, świeży recenzent. Ostrzeżenie przy ok. 60–100 tys. tokenów to sygnał zamknięcia fazy | R8 | komenda zamknięcia fazy zapisuje plik przekazania; P5 na atrapie |
| 4.4 | **Effort i model per ścieżka i faza**, ustawiane na starcie fazy i nigdy w środku: szybka niski lub średni, bug średni, recenzja średni z soczewką bezpieczeństwa na mocniejszym modelu, nigdy maksymalny domyślnie | R10 | ustawienia ścieżek w `provides.config`; adaptery tłumaczą tam, gdzie narzędzie to wspiera |
| 4.5 | **SAST** w ścieżkach dotykających auth, wejścia i logów | R11 (Veracode 45%) | weryfikator dodawany przez kontrolę zakresu |
| 4.6 | **P2, P3 i P5 na atrapie:** harness pomiarowy gotowy do płatnej ścieżki | R15 | raporty w `docs/evals/` |

### Etap 5: telemetria i pomiar (wydanie 0.9.0)

| # | Zadanie | Rekomendacja | Gotowe, gdy |
| --- | --- | --- | --- |
| 5.1 | **Log hooków jako telemetria:** rundy weryfikatorów, eskalacje i deeskalacje, weta recenzenta, czas na bramkach, przekroczenia zakresu; lokalnie, bez wysyłania | R14 | `ck info --stats` pokazuje metryki per ścieżka |
| 5.2 | **Para główna:** czas do merge'a i odsetek revertów albo poprawek po review; zmiany ścieżek ocenia się na k≥3 z pass@1 i pass^k | R14 | runner evali raportuje oba |
| 5.3 | **Płatne pomiary za zgodą, etapami:** P0 (40 diffów ocenionych przez człowieka), P1, potem P2 i P5, na końcu P3 i P4; limit kosztu w runnerze | R7, R15 | zgoda na każdy etap osobno |
| 5.4 | **Zestaw potwierdzający** (D6) uruchomiony dopiero po zamrożeniu ścieżek | R7 | wynik zestawu potwierdzającego w raporcie wydania |

### Etap 6: później (1.x)

| # | Zadanie | Rekomendacja | Warunek startu |
| --- | --- | --- | --- |
| 6.1 | Refaktor/migracja, spike (`decision.md`: go / needs-clarification / kill), epik, oznaczone jako eksperymentalne, z jawnym statusem dowodowym | R4 | telemetria z Etapu 5 dla szybkiej zmiany i buga |
| 6.2 | Klasy ryzyka exploration / routine / critical kalibrowane z revertów i incydentów; na tej podstawie `protected_paths` i intensywność review | R16 | miesiąc telemetrii |
| 6.3 | Pętla lekcji: błąd powtórzony dwa razy trafia do reguły albo do AGENTS.md, w granicach budżetu z 1.3 | R17 | budżet działa |
| 6.4 | Wejście z incydentów: alert daje intent, a router kieruje go do buga albo epiku | R18 | decyzja D5 |
| 6.5 | Benchmark systemowy: tf, ck-adlc i Maister na świeżym zestawie, 2 modele (jeden spoza Anthropic), skalibrowany sędzia z innej rodziny | R19 | P0 płatny i zestaw potwierdzający |

## 5. Pokrycie rekomendacji

| Rekomendacja | Etap |
| --- | --- |
| R1 wspólny koniec jako hooki | 1.1, 1.2, 2.1–2.7 |
| R2 hooki niewyłączalne i zespołowe | D1, 1.1, 2.8 |
| R3 budżet warstwy zawsze ładowanej | 1.3, 1.4 |
| R4 router i sześć ścieżek | 3.1–3.3, 4.1, 6.1 |
| R5 skille wczytywane przez ścieżkę | 1.5, 3.4 |
| R6 bez person | 2.5, 3.6 |
| R7 darmowe pomiary i zestaw potwierdzający | zrobione (P0, P1), D6, 5.4 |
| R8 świeża sesja i plik przekazania | 4.3 |
| R9 artefakty commitowane | 2.7, 3.5 |
| R10 effort per ścieżka i faza | 4.4 |
| R11 ranking weryfikatorów | 2.1, 2.5, 4.2, 4.5 |
| R12 evale harnessu w CI | 1.6, w każdym etapie |
| R13 REVIEW.md | 2.6 |
| R14 telemetria | 5.1, 5.2 |
| R15 płatne pomiary | 4.6, 5.3 |
| R16–R19 | 6.2–6.5 |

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

1. Merge P0/P1 do `main` (za Twoją zgodą).
2. Etap 0: ADR-y D1–D6 i tabela zdarzeń hooków w 4 narzędziach na atrapie.
3. Etap 1.1 i 1.2: `provides.hooks` z testem blokady. Bez tego nie powstanie nic z Etapów 2–3.
