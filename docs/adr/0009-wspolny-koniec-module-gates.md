# ADR-0009: Wspólny koniec ścieżek jako moduł `module-gates`, obowiązkowy przez politykę

Stan: przyjęte, 20 gru 2026. Podstawa: [plan-dzialania.md](../plan-dzialania.md) (D1), raport „Wnioski i rekomendacje dla ck-adlc” (R1, R2).

## Kontekst

Każda ścieżka zadania kończy się tak samo: weryfikatory, kontrola zakresu, świeży recenzent i merge przez
człowieka. To najmocniej udokumentowana część projektu (Spotify, Stripe, playbook Anthropic; w tf mechanizm 15/15
wobec 7/15 dla samej instrukcji). Wspólny koniec musi być niewyłączalny dla trybu pracy, ścieżki i osoby.

Rdzeń nie prowadzi zadań (ADR-0001, test rdzenia: „czy ktoś mógłby tego nie potrzebować?”). Repo bez testów
albo osoba, która tylko rozmawia z modelem w `/ck`, nie potrzebuje bramek.

## Decyzja

1. Wspólny koniec to moduł **`module-gates`**, a nie część rdzenia.
2. Niewyłączalność daje **polityka organizacji**: `enforced.modules.required: ["module-gates"]` (reguła `grow`,
   ADR-0004 i ADR-0006). Projekt ani osoba nie usuną modułu, a klucze bramek w `enforced` mogą tylko zaostrzać.
3. Tryb pracy i ścieżka zmieniają **intensywność** (model recenzenta, liczbę soczewek, zestaw weryfikatorów), ale
   nie wyłączają bramek: weryfikatorów, kontroli zakresu, recenzji ani merge'a przez człowieka.
4. Bramki są mechanizmem (hooki z ADR-0011 i skrypty modułu), a nie instrukcją w skillu.
5. Każda blokada podaje powód i drogę wyjścia: co naprawić albo komu i jak eskalować.
6. Moduł zawiera (Etap 2 planu):
   - hook `stop` z weryfikatorami z `ck init --facts`;
   - limit rund i eskalację;
   - kontrolę zakresu i `protected_paths`;
   - ochronę testów w ścieżkach bug i refaktor;
   - świeżego recenzenta tylko do odczytu i szablon REVIEW.md;
   - zakaz zamykania zadania i merge'a przez agenta.

## Konsekwencje

- Rdzeń zostaje mały, ale musi dostać punkt rozszerzenia hooków (ADR-0011). Bez niego moduł nie wymusi niczego.
- Instalacja prywatna bez polityki org nie ma bramek obowiązkowych. `ck info` pokazuje wtedy, że wspólny koniec
  jest wyłączony, a `ck install` proponuje włączenie modułu.
- Siła bramek zależy od narzędzia: w Codexie hooki projektu wymagają zgody człowieka (`/hooks`), Claude ma własny
  limit blokad (docs/adapters.md, „Hooki zakończenia tury”).
