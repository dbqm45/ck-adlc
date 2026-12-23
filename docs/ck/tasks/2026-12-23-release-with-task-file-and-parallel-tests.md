# Quick change: release.py with a task file and parallel tests in verify.py

Path: quick
Status: done
Start: 2026-12-23T06:05:13+00:00

## DoD

release.py starts with a new file in docs/ck/tasks and still rejects other uncommitted changes; verify.py test runs test classes in parallel, runs as many tests as discover and returns an error when a test fails or the count does not match
