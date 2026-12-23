# ADR-0014: Confirmation set from tasks created after the freeze

Status: accepted, 20 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (D6), the report (R7), [pomiary-plan.md](../pomiary-plan.md).

## Context

tf tuned the harness on the same tickets on which it measured the result, and the holdout was looked at. The paths
will be designed without a second person, so the rule "the author does not read it" is not enough: the author will see every file
in the repo.

## Decision

1. The confirmation set is **10 tasks that do not exist yet**: issues and PRs in the pilot repos
   (`scripts/pilot.py`), created **after 20 Dec 2026**. The paths cannot be fitted to them, because at the time of
   design they do not exist.
2. The selection rule is written down now, and the tasks are selected only in Stage 5.4, after the paths are frozen:
   - 2 tasks from each of 5 ecosystems (Node, Python, Go, Rust, Java);
   - the oldest closed issue of type bug or feature with a PR merged by the maintainers;
   - a diff of 5 to 300 lines;
   - the task has a test that fails before the change and passes after it.
3. The result of the set goes into the release report next to the results of the working set. A gap larger than the noise band (k≥3)
   means overfitting to the working set.
4. The working set (tf benchmarks and the current pilot tasks) may be looked at and tuned on.

## Consequences

- The first confirmation result will be possible after a few weeks at the earliest (new tasks have to appear).
- The rule is public and repeatable, so someone else can check the selection of tasks.
