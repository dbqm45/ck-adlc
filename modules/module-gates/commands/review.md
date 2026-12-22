---
description: "ck-adlc: świeża recenzja zmiany przed oddaniem człowiekowi"
---
Przygotuj świeżą recenzję bieżącej zmiany ({{args}}).

1. Ustal bazę: `git merge-base HEAD @{upstream}`, a gdy gałąź nie ma gałęzi śledzonej, gałąź główną repo.
2. Zbierz zmianę: `git diff <baza>` oraz listę nowych plików (`git ls-files --others --exclude-standard`).
3. Uruchom agenta `ck-gates-reviewer` w nowym kontekście. Przekaż mu tylko cel zadania, DoD albo ścieżkę do
   SPEC.md, diff w treści polecenia i listę nowych plików (przy dużej zmianie: listę zmienionych plików, które
   przeczyta sam). Nie przekazuj własnej oceny zmiany. Uruchom go na pierwszym planie, nie w tle, i poczekaj
   na jego raport w tej samej turze: nie planuj wznowienia ani nie kończ tury przed raportem.
4. Zapisz werdykt recenzenta (lokalna telemetria, `ck info --stats`):
   `python .ck-adlc/modules/module-gates/hooks/scope.py review --verdict ok|important --important <liczba>`.
5. Uwagi „Important” popraw albo wyjaśnij, dlaczego ich nie poprawiasz. Drobne uwagi zostaw człowiekowi.
6. Zakończ raportem dla człowieka: werdykt recenzenta, co poprawiłeś, co zostało, i dosłowne wyjście
   weryfikatorów (komendy z `ck config gates --json` albo `ck init --facts`).

Nie scalaj zmiany i nie oznaczaj zadania jako zrobione: to robi człowiek.
