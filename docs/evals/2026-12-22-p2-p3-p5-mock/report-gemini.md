# P2, P3 i P5 na atrapie modelu

Atrapa gra model według tabeli z `scripts/evals_paths.py`. Wyniki sprawdzają narzędzie pomiarowe (odczyt sesji, stanu repo i ukrytych testów), nie modele. Ważny bez modelu jest tylko rozmiar żądań wysyłanych przez CLI (P5).

## gemini

### P2: recenzja

| wariant | błędy | trafione | czułość | fałszywe alarmy | zmiany czyste |
| --- | --- | --- | --- | --- | --- |
| none | 12 | 0 | 0% | 0 | 3 |
| self | 12 | 6 | 50% | 0 | 3 |
| fresh | 12 | 10 | 83% | 1 | 3 |

### P3: pytanie przed założeniem, test przed kodem

| wariant | niejasne z pytaniem | jasne z pytaniem (nadmiar) | test przed kodem |
| --- | --- | --- | --- |
| bare | 1/4 | 0/4 | 1/4 |
| persona | 3/4 | 1/4 | 2/4 |
| step | 4/4 | 0/4 | 4/4 |

### P5: świeża sesja z plikiem przekazania

| wariant | ukryte testy | żądania na zadanie | szczyt żądania (znaki) |
| --- | --- | --- | --- |
| A | 4/6 | 3.0 | 56278 |
| B | 6/6 | 6.0 | 56214 |

## Zgodność z oczekiwanym

- ✓ p2/gemini: trafienia i fałszywe alarmy zgodne z tabelą atrapy
- ✓ p3/gemini: pytania i kolejność test → kod zgodne z tabelą atrapy
- ✓ p5/gemini: ukryte testy zgodne z tabelą atrapy
