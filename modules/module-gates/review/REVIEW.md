# REVIEW.md

Reguły recenzji tego repo. Czyta je agent `ck-gates-reviewer` (module-gates). Skopiuj ten plik do korzenia
repo i dopasuj do zespołu.

## Passy

1. **Poprawność:** czy zmiana spełnia DoD lub SPEC.md; przypadki brzegowe; obsługa błędów.
2. **Testy:** czy testy sprawdzają nowe zachowanie i czy mogłyby nie przejść przy błędnej implementacji;
   czy żaden istniejący test nie został osłabiony.
3. **Zakres:** czy zmiana nie robi więcej, niż wymaga zadanie.
4. **Bezpieczeństwo:** sekrety, dane wejściowe od użytkownika, uprawnienia.

## Definicja „Important”

Uwaga jest „Important”, gdy bez poprawki zmiana:
- nie spełnia DoD lub SPEC.md,
- wprowadza błąd, który da się wskazać w konkretnym miejscu,
- osłabia testy albo bezpieczeństwo.

Wszystko inne to drobna uwaga. Najwyżej 5 drobnych uwag; resztę pomiń.

## Do not report

- Styl, który sprawdza linter albo formatter.
- Nazwy, które są zrozumiałe, choć dałoby się je nazwać inaczej.
- Propozycje refaktoryzacji poza zakresem zadania.

## Soczewki w trybie shadow

Nowa soczewka (dodatkowy pass) przez pierwsze tygodnie działa w trybie shadow: jej uwagi są oznaczone
`[shadow]` i nie zmieniają werdyktu. Zespół przenosi ją do passów, gdy jej uwagi okażą się trafne.

(brak soczewek w trybie shadow)

## Format odpowiedzi

```
Werdykt: zatwierdzam | do poprawy

Important:
- plik:linia — co jest źle i dlaczego

Drobne:
- plik:linia — uwaga
```
