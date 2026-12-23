# Bug: The guard misses destructive database and data commands

Path: bug
Status: verified
Start: 2026-12-23T06:52:50+00:00

## Current

psql -c 'DROP DATABASE prod', dropdb, redis-cli FLUSHALL, prisma migrate reset, aws s3 rm --recursive, docker volume prune and rm -rf of a folder with uncommitted work run without a question; the SQL rule never sees SQL in quotes.

## Expected

The guard asks the human before a command whose effect cannot be undone: databases, migrations, cloud data, volumes, git work that is not committed.

## Unchanged

Everyday commands pass: deleting ignored folders (node_modules, dist), SELECT, DELETE with WHERE, commit messages and searches that only mention such words; safety.guards.bash decides as before.

## Repro

`python3 -m unittest test_security.GuardTest.test_irreversible_data_commands_ask test_security.GuardTest.test_sql_file_is_read_before_it_runs test_security.GuardTest.test_bulk_delete_asks_only_for_work_git_cannot_restore test_security.GuardTest.test_words_about_destruction_pass`; expected reason: `'allow' != 'ask'`

## Before the fix

2026-12-23T06:52:51+00:00, exit code 1

```
$ python3 -m unittest test_security.GuardTest.test_irreversible_data_commands_ask test_security.GuardTest.test_sql_file_is_read_before_it_runs test_security.GuardTest.test_bulk_delete_asks_only_for_work_git_cannot_restore test_security.GuardTest.test_words_about_destruction_pass
  File "/home/user/ck-adlc/tests/test_security.py", line 273, in test_bulk_delete_asks_only_for_work_git_cannot_restore
    self.assertDecision(self.bash(cmd), "deny")
    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/user/ck-adlc/tests/test_security.py", line 199, in assertDecision
    self.assertEqual(got, decision, f"{result}")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'allow' != 'deny'
- allow
+ deny
 : (0, '', '')

======================================================================
FAIL: test_bulk_delete_asks_only_for_work_git_cannot_restore (test_security.GuardTest.test_bulk_delete_asks_only_for_work_git_cannot_restore) (everything='find . -type f -delete')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_security.py", line 273, in test_bulk_delete_asks_only_for_work_git_cannot_restore
    self.assertDecision(self.bash(cmd), "deny")
    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/user/ck-adlc/tests/test_security.py", line 199, in assertDecision
    self.assertEqual(got, decision, f"{result}")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'allow' != 'deny'
- allow
+ deny
 : (0, '', '')

----------------------------------------------------------------------
Ran 4 tests in 0.862s

FAILED (failures=48)
```

## After the fix

2026-12-23T06:56:25+00:00, exit code 0

```
$ python3 -m unittest test_security.GuardTest.test_irreversible_data_commands_ask test_security.GuardTest.test_sql_file_is_read_before_it_runs test_security.GuardTest.test_bulk_delete_asks_only_for_work_git_cannot_restore test_security.GuardTest.test_words_about_destruction_pass
....
----------------------------------------------------------------------
Ran 4 tests in 0.959s

OK
```

