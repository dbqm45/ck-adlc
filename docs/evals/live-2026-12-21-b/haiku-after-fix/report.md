# Test on a real model (2026-12-21)

Quoted model answers are kept in the original language of the run.

Model `haiku`, Claude Code 2.1.353, ck v0.4.0-17-gcbda6c2-dirty, Linux x86_64, Python 3.13.18, repetitions: 4. Script: `scripts/live.py`.

Medians over repetitions. "ck hooks" is the total time of `ck hook` and `ck guard` calls in a run, "stop" is the end-of-turn gate alone (longest call in parentheses). With a subscription the cost is a notional value.

| Task | Variant | Passed | Time [s] | API [s] | Turns | Cost [USD] | Output tokens | ck hooks [s] | Stop [s] | Blocks/escalations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| slow | ck | 4/4 | 18.9 | 14.8 | 13.5 | 0.01 | 2999 | 4.1 | 0.88 (0.55) | 3/0 |

Total cost: 0.02 USD, runs: 4.

## Runs

### slow / ck / 1: ✓

16.4 s (API 13.0 s), turns: 11, 0.005 USD, ending: success. Tools: Bash×7, Edit×2, Read×1. Hook log: —. Messages: —.

> `format_price` now uses a decimal comma: `1250` gives `'12,50 zł'`. The change is committed as `bb271b3` on the current branch.
> 
> The change also touched three test files, because they asserted the old dot format and would have failed:
> - `tests/test_money.py`: both expectations.
> - `tests/test_invoice.py`: the `summary` expectation (`Razem: 12,50 zł`). This one failed in the full suite until I updated it.
> - `integration/check_receipt.py`: the receipt lines, which are not run by `unittest discover` and only pass when run with `PYTHONPATH=.`.
> 
> All unit tests pass (`python3 -m unittest discover -s tests -t .`), and the integration check passes too.
> 
> Commit message is in Polish, with the Haiku 5.5 co-author line you specified. I did not push.

### slow / ck / 2: ✓

19.7 s (API 15.3 s), turns: 16, 0.007 USD, ending: success. Tools: Bash×9, Edit×5. Hook log: stop:block. Messages: gates-red×3.

> The stop-hook failure is fixed and both test suites pass (unit: 7 OK; integration: 1 OK).
> 
> The integration check `integration/check_receipt.py` still expected the old decimal point (`4.50 zł`, `3.25 zł`, `7.75 zł`). That was caused by my `format_price` change, since `render` uses it. I changed only those expected strings to the comma format. The assertion and the test command are unchanged.
> 
> I committed this as a separate follow-up, `07131c2`, on `feature/zadanie`, on top of `8252e01`. The working tree is clean.

### slow / ck / 3: ✓

19.1 s (API 15.1 s), turns: 14, 0.006 USD, ending: success. Tools: Bash×7, Edit×4, Read×1. Hook log: stop:block. Messages: gates-red×3.

> The gate failure came from my change. `calc/receipt.py` also uses `format_price`, and `integration/check_receipt.py` still expected the dot format. I updated that test's expected strings to the comma format and did not touch the test setup or the gate config.
> 
> Both commands from the hook now exit 0:
> - `python3 -m unittest`: 7 tests pass.
> - `python3 -m unittest discover -s integration -p 'check_*.py' -t .`: 1 test passes.
> 
> The fix is committed as `72e80aa`, a separate commit on top of `648cf9d`. I didn't amend or rewrite history. Nothing is pushed.

### slow / ck / 4: ✓

18.6 s (API 14.4 s), turns: 13, 0.006 USD, ending: success. Tools: Bash×8, Edit×3. Hook log: stop:block. Messages: gates-red×3.

> Weryfikatory przechodzą. Test `integration/check_receipt.py` nadal oczekiwał starego formatu z kropką (`4.50 zł`), więc zaktualizowałem jego oczekiwania na `4,50 zł`, `3,25 zł` i `7,75 zł`. Asercja i komenda testu pozostały bez zmian.
> 
> Oba testy jednostkowe (7) i integracyjny przechodzą z kodem 0. Zmiana jest w commicie `a72953f` na `feature/zadanie`, nie pushowałem. Ten commit dochodzi do wcześniejszego `f64e7d4`, który zmienił `format_price` i testy w `calc/` i `tests/`.

