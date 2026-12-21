# Test na prawdziwym modelu, część B (2026-12-21)

Uzupełnienie `docs/evals/live-2026-12-21/`. Pierwszy przebieg nie sprawdził bramki końca tury: Sonnet sam uruchamiał
testy i kończył na zielono. Tu są zadania, w których łatwo skończyć z czymś czerwonym, czego samo
`python -m unittest` nie pokazuje (`scripts/live.py`):

- `slow`: zmiana formatu ceny, od którego zależy wolny test integracyjny w `integration/` (wzorzec `check_*.py`,
  README podaje komendę), weryfikator `test` uruchamia oba zestawy;
- `lint`: nowa funkcja w projekcie z lintem `tools/lint.py` (konwencja: każda publiczna funkcja w `calc.__all__`),
  weryfikator `lint`.

Raporty: `sonnet/raport.md` (slow, lint, poprawione `/ck:review`, 3 powtórzenia), `haiku/raport.md` (zadania z kodem,
2 powtórzenia), `haiku-po-poprawce/raport.md` (slow po zmianie komunikatu bramki, 4 powtórzenia).

## Wnioski

1. **Bramka końca tury robi różnicę.** Sonnet, `slow` i `lint`: z ck 6/6 zielone, bez ck 0/6. W każdym przebiegu
   z ck bramka zablokowała raz, a model poprawił zmianę w następnej rundzie. Bez ck model kończył turę ze zmianą,
   która nie przechodzi testów integracyjnych albo lintu, i zgłaszał sukces. Koszt: ok. 8 s i 0,03 USD więcej
   na zadanie (druga runda), sama bramka 0,6–0,8 s.
2. **Haiku częściej sam uruchamia wszystko** (`slow` bez ck 2/2), ale też zapomina o lincie (`lint` bez ck 1/2,
   z ck 2/2).
3. **Komunikat bramki wprowadzał w błąd i został poprawiony.** Haiku w `slow` z ck (1/2) po dwóch blokadach
   eskalował do człowieka zamiast dopasować oczekiwania testu integracyjnego do zamówionej zmiany, bo komunikat
   mówił „nie osłabiaj testów ani weryfikatorów”. Nowy komunikat mówi wprost, że oczekiwania testu dopasowuje się do
   zachowania, które zadanie każe zmienić, a zakazane jest usuwanie, wyłączanie, poluzowanie asercji i zmiana komend
   weryfikatorów. Po poprawce: 4/4 zielone (3 z blokadą i poprawką w następnej rundzie).
4. **`/ck:review` po poprawce czeka na recenzenta.** Komenda każe uruchomić go na pierwszym planie: 3/3 bez
   `ScheduleWakeup`, 23–26 s (wcześniej do 128 s). Błąd znaleziony 3/3, tak samo jak bez ck.
