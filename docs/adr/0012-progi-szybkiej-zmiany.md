# ADR-0012: Progi szybkiej zmiany: start z BMAD, korekta z telemetrii

Stan: przyjęte, 20 gru 2026. Podstawa: [plan-dzialania.md](../plan-dzialania.md) (D4), raport (R4).

## Kontekst

Szybka zmiana nie ma planu ani bramki spec, więc potrzebuje twardej granicy. Jedyne udokumentowane progi to BMAD
(`bmad-build`: one-shot do 100 linii i do 5 prostych plików). Własnych danych jeszcze nie ma.

## Decyzja

1. Szybka zmiana kończy się przejściem do ścieżki feature, gdy diff przekroczy **100 zmienionych linii** albo
   **5 plików**, dotknie `protected_paths` albo zmieni manifest lub lockfile zależności.
2. Progi to klucze ustawień modułu (`paths.quick.maxLines`, `paths.quick.maxFiles`) z regułą `tighten` w `enforced`
   organizacji.
   Uwaga (Etap 3, 22 gru 2026): ustawienia modułów nie mają typu liczbowego, więc progi są jednym obiektem
   `paths.quick.limits` (`{"lines": 100, "files": 5}`), bez reguły `tighten`.
3. Sprawdza je hook (kontrola zakresu z `module-gates`), a nie model.
4. Progi zmienia się dopiero na podstawie telemetrii z Etapu 5: odsetka przejść, revertów i poprawek po review.

## Konsekwencje

- Podbicia zależności nigdy nie idą szybką ścieżką (Ronacher).
- Wartości startowe są pożyczone i mogą okazać się złe dla monorepo albo plików generowanych; pliki generowane
  wyklucza lista „Do not report” z REVIEW.md i ustawienie `paths.quick.ignore`.
