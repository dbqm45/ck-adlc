---
description: "ck-adlc: router zadania: wybiera ścieżkę (szybka zmiana, bug, feature) i ją uruchamia"
---
Zadanie: {{args}}

Ustal ścieżkę. Typ zgłoszenia (bug, story, task) to tylko wartość startowa; decydują trzy sygnały.

1. Przeczytaj zadanie i kod, którego dotyczy (tylko czytanie). Nie zmieniaj plików przed wyborem ścieżki.
2. Oceń:
   - **niejasność**: czy umiesz napisać DoD w jednym zdaniu bez pytań (`--unclear no`), czy nie (`yes`);
   - **wyrocznię**: czy test albo CI sprawdzi wynik (`--oracle yes`), a przy błędzie: czy da się go odtworzyć testem;
   - **zasięg**: pliki, które zmienisz (`--paths a,b`), i szacunek zmienionych linii (`--lines N`).
3. Uruchom: `python .ck-adlc/modules/module-paths/hooks/paths.py route --kind <bug|task|story|feature|epic|spike> --unclear <yes|no> --oracle <yes|no> --paths <pliki> --lines <N>`
   (gdy `python` nie istnieje, użyj `python3`). Wynik to JSON z `path` i `reason`.
4. Zacznij odpowiedź jednym zdaniem: wybrana ścieżka i powód. Potem:
   - `quick`: przeczytaj `.ck-adlc/modules/module-paths/skills/ck-path-quick/SKILL.md` i wykonaj kroki;
   - `bug`: przeczytaj `.ck-adlc/modules/module-paths/skills/ck-path-bug/SKILL.md` i wykonaj kroki;
   - `ask`: zadaj jedno pytanie z Twoją rekomendacją i zakończ turę;
   - `feature`: przeczytaj `.ck-adlc/modules/module-paths/skills/ck-path-feature/SKILL.md` i wykonaj fazę 1
     (specyfikacja); implementację zaczyna dopiero zatwierdzenie przez człowieka;
   - `human`: wyjaśnij powód z `reason` i zakończ turę.

Nie wybieraj ścieżki łagodniejszej niż wynik `route`. Wynik ma też `effort` fazy: gdy sesja działa na innym, powiedz to człowiekowi jednym zdaniem. Człowiek może zmienić ścieżkę (`/ck:quick`, `/ck:bug`, `/ck:feature`).
