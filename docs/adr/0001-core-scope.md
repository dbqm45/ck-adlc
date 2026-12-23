# ADR-0001: Zakres rdzenia

Stan: przyjęte, 17 gru 2026.

## Kontekst

Harness ma być instalowany przez każdego w organizacji, a sposób pracy (fazy, specyfikacje, review, trackery) różni się między ludźmi i zespołami. Wcześniejsze wersje planu trzymały w rdzeniu silnik etapów, zgody, dowody i ryzyko.

## Decyzja

Rdzeń zawiera tylko: instalację i cykl życia (`ck install`, `update`, `info`, `uninstall`), ustawienia w trzech warstwach (`ck config`), menedżer modułów (`ck module`), namespace i widoczność skilli, neutralny format agentów, adaptery Claude Code, Codex, Gemini i Copilot, minimum bezpieczeństwa (`ck guard`, skan sekretów, blok w `AGENTS.md`) oraz komendy `/ck`, `/ck:init`, `/ck:module`, `/ck:help`. Wszystko inne to moduły `module-*`. Test: "czy ktoś w organizacji mógłby tego nie potrzebować?".

## Konsekwencje

- Rdzeń jest użyteczny bez modułów (`/ck`, `/ck:init`), ale nie prowadzi zadań.
- Minimum, którego nie da się obejść, egzekwują blokady projektu (`locked`, `modules.required`), a później warstwa organizacji.
- Szczegóły: [plan](../plan.md), sekcje 3–11.
