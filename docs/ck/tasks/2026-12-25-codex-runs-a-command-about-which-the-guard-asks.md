# Bug: Codex runs a command about which the guard asks

Path: bug
Status: verified
Format: 2
Base: 5762ade9d5ad9e51f768e7b180fb08f9a3bae327
Start: 2026-12-25T09:23:14+00:00

## Current

Codex does not support the answer ask of a hook: it reports an error and runs the command. In Codex every question of ck guard (git push, rm -rf, a change of the harness, a write to its settings) is therefore let through without a word.

## Expected

In Codex a question of the guard is a refusal, and the reason tells the agent to ask the human to run the command.

## Unchanged

The questions in Claude Code, Gemini CLI and Copilot, refusals and commands without objections in every tool, and safety.guards.bash = allow.

## Repro

`PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_a_question_in_codex_is_a_refusal`; expected reason: `Codex lets a question through`

## Before the fix

2026-12-25T09:23:15+00:00, exit code 1

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_a_question_in_codex_is_a_refusal
- (0,
-  '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": '
-  '"ask", "permissionDecisionReason": "ck guard: `ck config set` changes the '
-  "harness or its settings: it requires the human's consent (preview without "
-  'changes: --dry-run)"}}\n') : Codex lets a question through

======================================================================
FAIL: test_a_question_in_codex_is_a_refusal (test_security.GuardTest.test_a_question_in_codex_is_a_refusal) (command='*** Begin Patch\n*** Add File: .husky/pre-push\n+x\n*** End Patch\n')
Codex runs the command after an answer `ask`: it does not support it (PreToolUse fails open).
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_security.py", line 431, in test_a_question_in_codex_is_a_refusal
    self.assertEqual((code, out), (2, ""), "Codex lets a question through")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: Tuples differ: (0, '{"hookSpecificOutput": {"hookEventNam[182 chars]}\n') != (2, '')

First differing element 0:
0
2

+ (2, '')
- (0,
-  '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": '
-  '"ask", "permissionDecisionReason": "ck guard: changing the security or '
-  'harness configuration (.husky/pre-push) requires the human\'s consent"}}\n') : Codex lets a question through

----------------------------------------------------------------------
Ran 1 test in 0.188s

FAILED (failures=3)
```

## After the fix

2026-12-25T09:37:24+00:00, exit code 0

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_a_question_in_codex_is_a_refusal
.
----------------------------------------------------------------------
Ran 1 test in 0.143s

OK
```

## Old tests

```json
{"files": ["tests/test_security.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_a_question_in_codex_is_a_refusal", "expect": "Codex lets a question through", "code": 1, "at": "2026-12-25T09:23:15+00:00", "files": ["tests/test_security.py"], "result": {"final": 0, "old": 1, "files": "all", "tree": "954066ede87c96e4edcfb39096b3561c588ad121", "at": "2026-12-25T09:37:24+00:00"}}
```

## Report

```text
Report of the harness: Codex runs a command about which the guard asks
Path: bug. Status: `verified`. Proof from 2026-12-25T09:37:24+00:00.

What was checked:
- the bug
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_a_question_in_codex_is_a_refusal
  on the old version: fails with the expected message `Codex lets a question through` (exit code 1)
  on the final version: passes
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- none

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
