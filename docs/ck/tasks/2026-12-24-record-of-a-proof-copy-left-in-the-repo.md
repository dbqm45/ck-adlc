# Bug: Record of a proof copy left in the repo

Path: bug
Status: verified
Format: 2
Base: e7a0af7258824ffe1376226a8d1cfa4ce697f3aa
Start: 2026-12-24T14:09:40+00:00

## Current

On Windows, when the command of a proof is stopped after its time limit, the folder of the copy cannot be removed at once. Its content is gone, git worktree remove refuses it, and a prunable record stays in the repo of the user.

## Expected

The folder is removed as soon as the system releases it, and no record of the copy stays in any case.

## Unchanged

Other worktrees of the user are not touched; files behind the links of dependencies stay.

## Repro

`python3 -m unittest test_proof.CopyTest.test_folder_that_the_system_still_holds`; expected reason: `a record of the copy stays`

## Before the fix

2026-12-24T14:14:50+00:00, exit code 1

```
$ python3 -m unittest test_proof.CopyTest.test_folder_that_the_system_still_holds
    self.assertEqual(self.around(), before, "a record of the copy stays")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: Tuples differ: ('', [1175 chars]roj        1308477 [master]\n/tmp/ck-proof-tyn[107 chars]oj']) != ('', [1175 chars]roj  1308477 [master]', '1308477521c4a776463a1[32 chars], [])

First differing element 2:
'/tmp[14 chars]roj        1308477 [master]\n/tmp/ck-proof-tyn[40 chars]able'
'/tmp[14 chars]roj  1308477 [master]'

Diff is 1627 characters long. Set self.maxDiff to None to see it. : a record of the copy stays

======================================================================
FAIL: test_folder_that_the_system_still_holds (test_proof.CopyTest.test_folder_that_the_system_still_holds) (held=99)
Windows: the content of the copy can be removed, but its folder stays while a stopped program ends.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_proof.py", line 205, in test_folder_that_the_system_still_holds
    self.assertEqual(self.around(), before, "a record of the copy stays")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: Tuples differ: ('', [1175 chars]roj        1308477 [master]\n/tmp/ck-proof-ox0[179 chars]j1']) != ('', [1175 chars]roj  1308477 [master]', '1308477521c4a776463a1[32 chars], [])

First differing element 2:
'/tmp[14 chars]roj        1308477 [master]\n/tmp/ck-proof-ox0[103 chars]able'
'/tmp[14 chars]roj  1308477 [master]'

Diff is 1705 characters long. Set self.maxDiff to None to see it. : a record of the copy stays

----------------------------------------------------------------------
Ran 1 test in 0.235s

FAILED (failures=2)
```

## After the fix

2026-12-24T14:14:51+00:00, exit code 0

```
$ python3 -m unittest test_proof.CopyTest.test_folder_that_the_system_still_holds
.
----------------------------------------------------------------------
Ran 1 test in 0.223s

OK
```

## Tests

```json
{"cmd": "python3 -m unittest test_proof.CopyTest.test_folder_that_the_system_still_holds", "expect": "a record of the copy stays", "code": 1, "at": "2026-12-24T14:14:50+00:00", "files": ["tests/test_proof.py", "tests/test_security.py"], "result": {"final": 0, "old": 1, "files": "all", "tree": "4cc16c89e0a997f48be8de4aab1fec028268d839", "at": "2026-12-24T14:14:51+00:00"}}
```
