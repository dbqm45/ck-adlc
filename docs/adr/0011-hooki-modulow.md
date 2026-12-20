# ADR-0011: Hooki dostarczane przez moduły (`provides.hooks`)

Stan: przyjęte, 20 gru 2026. Uzupełnia ADR-0003 (format modułu) i ADR-0007 (adaptery).
Podstawa: [plan-dzialania.md](../plan-dzialania.md) (D3), pomiar „Hooki zakończenia tury” w [adapters.md](../adapters.md).

## Kontekst

Dziś hooki ma tylko rdzeń: `ck guard` na zdarzeniu przed użyciem narzędzia, tłumaczony przez adaptery na cztery
narzędzia. Moduł nie może niczego wymusić, więc wspólny koniec (ADR-0009) nie powstanie bez punktu rozszerzenia.

Pomiar na atrapie (20 gru 2026) pokazał różnice między narzędziami:

- nazwy zdarzeń: `Stop`, `AfterAgent`, `agentStop`;
- jednostki limitu czasu: Gemini liczy w milisekundach;
- sposoby blokady: `deny` blokuje tylko w Gemini, kod 1 nigdzie;
- limit pętli: Codex i Gemini nie mają żadnego;
- zgoda na hooki: Codex wymaga `/hooks`.

Moduł nie powinien znać żadnej z tych różnic.

## Decyzja

### Manifest

```json
"provides": {
  "hooks": [
    {"event": "stop", "run": "hooks/stop.py", "timeoutSec": 120},
    {"event": "pre-tool", "tools": ["write", "shell"], "run": "hooks/scope.py", "timeoutSec": 10}
  ]
}
```

- `event`: neutralna nazwa. Na start `pre-tool` i `stop`; później `session-start` i `subagent-stop`.
- `tools` (tylko `pre-tool`): neutralne rodzaje narzędzi `shell`, `write`, `read`, `agent`. Adapter tłumaczy je na
  dopasowania narzędzia, tak jak dziś dla guarda.
- `run`: skrypt modułu w Pythonie (stdlib), ścieżka względna wobec katalogu modułu. Bez poleceń powłoki.
- `timeoutSec`: limit w sekundach; adapter przelicza (Gemini: ×1000).

### Wywołanie

1. Adapter zapisuje w konfiguracji narzędzia **jeden wpis na zdarzenie**: `ck hook <event> --host <narzędzie>`,
   jak przy guardzie. Dodanie i usunięcie modułu nie zmienia plików narzędzi, dopóki zbiór zdarzeń jest ten sam.
2. `ck hook` czyta wejście narzędzia i zamienia je na wejście neutralne:
   - `event`, `session_id`, `cwd`, `tool` i `input` (dla `pre-tool`);
   - `last_message`;
   - `attempt`: numer kolejnej blokady w tej turze, liczony przez `ck` w pliku stanu `.git/ck-adlc/hooks/`
     kluczowanym `session_id`, bo narzędzia podają tylko `stop_hook_active`.
3. Uruchamia hooki modułów dla zdarzenia w kolejności `modules.enabled`, tym samym interpreterem co `ck`.
   Hooki działają po kolei, a pierwsza blokada wygrywa.
4. Skrypt modułu odpowiada neutralnie: `{"block": true, "reason": "…", "escalate": false}` albo `{}`.
5. `ck hook` tłumaczy odpowiedź na format narzędzia. Zawsze używa JSON `{"decision": "block", "reason": …}`
   z kodem 0, jedynej formy wspólnej dla wszystkich narzędzi. Dla `pre-tool` używa formatu decyzji, którego dziś
   używa guard.

### Zasady

- **Błąd hooka blokuje** (fail-closed), tak jak guard. Powód podaje moduł i błąd. Pętlę przerywa limit rund.
- **Limit rund w rdzeniu:** po `hooks.maxAttempts` kolejnych blokadach w turze (domyślnie 2, jak 2 rundy CI u Stripe; w `enforced` tylko
  zaostrzanie) `ck hook` przestaje blokować, zapisuje eskalację i każe modelowi zakończyć turę raportem dla
  człowieka. Codex i Gemini nie mają własnego limitu. Moduł może eskalować wcześniej (`escalate: true`).
- **Bez sieci i sekretów:** hook dostaje środowisko jak guard. `permissions.network` i `permissions.env`
  z manifestu ograniczają, co wolno.
- **Źródła:** hooki uruchamiają tylko moduły z dozwolonych `modules.sources`; przypięcie w `adlc.lock.json`
  obejmuje sumę skryptów.
- **Widoczność:** `ck info` pokazuje, w których narzędziach zdarzenie działa, a w których nie, oraz czy Codex
  ma zgodę na hooki projektu (`/hooks`). Bez tej informacji bramka mogłaby być wyłączona bez śladu.
- **Copilot:** adapter zapisuje `agentStop` w `.github/hooks/ck.json`. Zachowanie sprawdzone tylko w dokumentacji,
  dopóki test nie dostanie tokenu.

## Konsekwencje

- Rdzeń dostaje komendę `ck hook` i pole `provides.hooks`. Rdzeń nie interpretuje treści bramek, tylko je uruchamia.
- Guard zostaje osobno: jest minimum bezpieczeństwa rdzenia. Przeniesienie go na ten mechanizm można rozważyć
  po Etapie 2.
- Każde wywołanie hooka to proces Pythona. W tf hooki kosztowały 38–80 ms (ok. 1,3% czasu przebiegu); `ck hook`
  ładuje skrypty modułów bez importu reszty `ck`.
- Test blokady per adapter (`scripts/hookprobe.py`, później scenariusz w `behavior.py`) idzie do CI na aktualnych
  wersjach CLI, bo formaty hooków zmieniają się między wersjami.
