# Test on a real model, part B (2026-12-21)

A supplement to `docs/evals/live-2026-12-21/`. The first run did not test the end-of-turn gate: Sonnet ran
the tests itself and finished green. Here are tasks in which it is easy to finish with something red that
`python -m unittest` alone does not show (`scripts/live.py`):

- `slow`: a change of the price format on which a slow integration test in `integration/` depends (pattern `check_*.py`,
  the README gives the command), the `test` verifier runs both sets;
- `lint`: a new function in a project with the lint `tools/lint.py` (convention: every public function in `calc.__all__`),
  the `lint` verifier.

Reports: `sonnet/report.md` (slow, lint, corrected `/ck:review`, 3 repetitions), `haiku/report.md` (tasks with code,
2 repetitions), `haiku-after-fix/report.md` (slow after the change of the gate message, 4 repetitions).

## Conclusions

1. **The end-of-turn gate makes a difference.** Sonnet, `slow` and `lint`: with ck 6/6 green, without ck 0/6. In every run
   with ck the gate blocked once, and the model fixed the change in the next round. Without ck the model ended the turn with a change
   that does not pass the integration tests or the lint, and reported success. Cost: about 8 s and 0.03 USD more
   per task (the second round), the gate itself 0.6–0.8 s.
2. **Haiku more often runs everything itself** (`slow` without ck 2/2), but it also forgets about the lint (`lint` without ck 1/2,
   with ck 2/2).
3. **The gate message was misleading and has been corrected.** Haiku in `slow` with ck (1/2) after two blocks
   escalated to the human instead of adjusting the expectations of the integration test to the requested change, because the message
   said "do not weaken tests or verifiers". The new message says explicitly that test expectations are to be adjusted to
   the behavior the task asks to change, and that deleting, disabling, loosening assertions and changing verifier commands
   are forbidden. After the fix: 4/4 green (3 with a block and a fix in the next round).
4. **After the fix `/ck:review` waits for the reviewer.** The command says to run it in the foreground: 3/3 without
   `ScheduleWakeup`, 23–26 s (previously up to 128 s). Bug found 3/3, the same as without ck.
