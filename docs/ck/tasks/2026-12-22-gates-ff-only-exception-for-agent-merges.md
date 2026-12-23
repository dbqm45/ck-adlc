# Quick change: gates: ff-only exception for the agent's merge to the main branch

Path: quick
Status: done
Start: 2026-12-22T21:17:59+00:00

## DoD

with gates.merge.agent=ff-only pre-tool lets through git merge --ff-only on main and a push to main without force, and still blocks a push with +/--force/--all/--mirror, a regular git merge and gh pr merge; the default deny is unchanged; tests in test_gates check this
