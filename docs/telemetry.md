# Telemetria lokalna (`ck info --stats`)

Etap 5, rekomendacja R14. Wszystko zostaje w repo użytkownika: nic nie jest wysyłane.

## Skąd dane

- **Dziennik hooków** `.git/ck-adlc/hooks/log.jsonl` (rdzeń, [modules.md](modules.md#hooki-modułu)): każde
  zakończenie tury z modułami, odmowy przed narzędziem i zdarzenia modułów. Moduł oznacza rekord etykietą
  `labels.path`; rekord bez etykiety należy do ostatnio rozpoczętego zadania. Rdzeń nie zna ścieżek, grupuje po
  etykietach.
- **Historia git** (para główna): plik zadania (`labels.task`) na gałęzi głównej (`origin/HEAD`, `main`,
  `master`, pierwszy rodzic) i commity po nim.

## Metryki per ścieżka

| Metryka | Skąd |
| --- | --- |
| tury, przeszły, blokady, eskalacje, błędy hooków | rekordy `stop` |
| rundy weryfikatorów, blokad na zakończoną turę | blokady rodzaju `verify` (module-gates); blokady / (przejścia + eskalacje) |
| blokady i eskalacje według rodzaju | `kind` z odpowiedzi modułu (`verify`, `verify-repeat`, `scope`, `tests`, `deps`, `sast`, `secrets`, `bug-order`, `bug-verify`, `bug-artifacts`, `quick-limit`, `feature-gate`, `feature-wait`, `feature-conflict`, `feature-artifacts`, `context`) |
| odmowy przed narzędziem | rekordy `pre-tool` według rodzaju (`scope`, `merge`, `tests`, `feature-gate`, `feature-approve`, `bug-order`) |
| czas hooków przy końcu tury | mediana `ms` rekordów `stop` |
| przydziały routera, rozpoczęte zadania, deeskalacje | `route`, `start` (deeskalacja: start lżejszej ścieżki niż przydział routera w ciągu godziny) |
| porzucone zadania | `abandon` (`paths.py clear` albo `start --replace` na niezakończonym zadaniu); porzucone zadanie nie wchodzi do pary głównej |
| eskalacje ścieżki | szybka zmiana przekroczyła limity (`quick-limit`) |
| konflikty specyfikacji, czekanie na bramce | `spec-review` z `conflict`; od recenzji `ok` do `approve` (feature) albo od `repro` do `verify` (bug), mediana w minutach |
| recenzje i weta recenzenta | `/ck:review` zapisuje werdykt (`scope.py review --verdict ok|important`) |
| przekazania faz | `handoff` |
| **para główna:** czas do merge'a | od startu zadania do commita gałęzi głównej, który wniósł plik zadania (mediana, godziny) |
| **para główna:** revert albo poprawka | zmiana, po której w ciągu 14 dni na gałęzi głównej przyszedł revert albo commit `fix:` w tych samych plikach (bez `docs/ck/`) |

Para główna mówi, czy ścieżka daje zmiany, które szybko trafiają do main i nie wracają. Reszta tłumaczy dlaczego.
Zmiana w ostatnich 14 dniach jest jeszcze „w oknie”: raport podaje ich liczbę.

## Ograniczenia

- Czasy bramek liczą się od zdarzeń w tym klonie; zadanie zaczęte w innym klonie nie ma startu.
- `fix:` w tych samych plikach nie musi poprawiać tej zmiany; to wskaźnik, nie dowód. Repo bez Conventional
  Commits liczy tylko reverty.
- Recenzja jest liczona, gdy agent wykona krok zapisu werdyktu z `/ck:review`; pominięty krok jej nie liczy.

## Pomiary modeli

Zmiany ścieżek ocenia się na pomiarach z k≥3 przebiegami: `scripts/evals.py paths --k 3` raportuje pass@1
(średnia skuteczność przebiegu) i pass^k (szansa, że k przebiegów z rzędu się uda). Płatny pomiar na prawdziwym
modelu: [pomiary-plan.md](pomiary-plan.md#ścieżka-b-płatny-pomiar-na-prawdziwych-modelach).
