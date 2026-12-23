# ADR-0010: Router i ścieżki zadań jako moduł `module-paths`; moduły dystrybucji w repo ck-adlc

Stan: przyjęte, 20 gru 2026. Podstawa: [plan-dzialania.md](../plan-dzialania.md) (D2), raport (R4, R5, sekcja 7).

## Kontekst

Ścieżki (szybka zmiana, bug, feature, refaktor/migracja, spike, epik) mają różną siłę dowodów: bug mocną, szybka
i feature średnią, reszta słabą. Wiązanie ich z rdzeniem wiązałoby cykl wydań rdzenia z najmniej zmierzonymi
częściami. Jednocześnie ścieżki mają działać od razu po instalacji, a nie po ręcznym szukaniu modułu.

## Decyzja

1. Router `/ck:work` i ścieżki to moduł **`module-paths`**. Wymaga `module-gates` (`requires`).
2. Ścieżki uruchamia komenda albo router, **nigdy samodzielny wybór modelu**. Skille ścieżek mają
   `invocation: path` (nie trafiają na listę opisów, Etap 1.5).
3. Zespół nadpisuje i rozszerza kroki przez ustawienia modułu (`provides.config`, schemat z 0.4.0).
4. Ścieżki refaktor, spike i epik mają status eksperymentalny, widoczny w `/ck:work` i w dokumentacji.
5. **Moduły dystrybucji** (`module-gates`, `module-paths`) żyją w repo ck-adlc w katalogu `modules/`.
   - Są testowane w tym samym CI co rdzeń i wydawane z tagiem rdzenia.
   - Wskazuje je istniejący schemat źródła: `github:dbqm45/ck-adlc/modules/module-paths@vX.Y.Z`.
   - Rdzeń nie zna ich nazw w kodzie. Włącza je polityka org (`modules.enabled`, `modules.required`) albo
     `ck install`, który proponuje je jako zalecane.

## Konsekwencje

- Nowa wersja ścieżek wymaga wydania ck-adlc; to cena wspólnego CI z rdzeniem. Jeśli rytmy się rozjadą, moduły
  przejdą do `ck-adlc-modules` (ADR-0008) bez zmiany formatu.
- Moduły organizacji zostają we wspólnym repo modułów (ADR-0008); moduły dystrybucji są wyjątkiem z powodu
  ścisłej zależności od rdzenia (`provides.hooks`).
