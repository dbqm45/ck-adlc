# ADR-0013: Zakres ck-adlc kończy się na merge'u

Stan: przyjęte, 20 gru 2026. Podstawa: [plan-dzialania.md](../plan-dzialania.md) (D5), raport (R18).

## Kontekst

Playbook Anthropic obejmuje też Deploy (bramka produkcyjna, rollback) i Maintain (incydent → intent). ck-adlc
nie ma jeszcze ani jednej ścieżki w użyciu ani telemetrii.

## Decyzja

1. ck-adlc kończy pracę na **merge'u zatwierdzonym przez człowieka**. Nie wdraża i nie obsługuje incydentów.
2. Wejście z utrzymania (alert, incydent, skan → intent → router) i bramka produkcyjna wracają do decyzji po Etapie 5,
   gdy będą dane z pierwszych ścieżek.

## Konsekwencje

- Mniej kodu i mniej integracji w pierwszym roku.
- Metryka jakości to reverty i poprawki po review, a nie incydenty produkcyjne.
