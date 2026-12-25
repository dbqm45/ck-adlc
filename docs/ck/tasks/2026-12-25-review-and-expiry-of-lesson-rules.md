# Feature: Review and expiry of lesson rules

Path: feature
Status: done
Format: 2
Base: 514df83707bf20d944b8316b2d50c6269a58a916
Start: 2026-12-25T16:56:19+00:00

## Intent

### Problem

A rule from a merged lesson stays in `AGENTS.md` forever. Every rule is read in every session and uses the budget of 200 lines, and nothing says which rules still help. When the budget is full, `lessons.py rule` refuses and leaves the human without a hint about what could go. A second lesson for the same mistake adds a second rule next to the one that did not help.

### Outcome

After enough tasks ck says that a rule waits for a review and shows what it knows about it. The human decides: keep it or remove it. The decision goes to the team as a pull request that only a human merges. When the mistake comes back after the removal, the lesson comes back too and says so.

### Affected

Core: `src/ck/stats.py` (fields of a lesson, the new `reviews`), `src/ck/info.py` (line and `--json`). Module: `modules/module-gates/hooks/lessons.py`, `modules/module-gates/hooks/scope.py` (merge gate), `modules/module-gates/commands/lessons.md`, `modules/module-gates/ck-module.json` (0.8.0), `modules/module-gates/README.md`. Tests: `tests/test_lessons.py` (one old test), a new `tests/test_lesson_review.py`. Docs: `docs/telemetry.md`, a new ADR, `CHANGELOG.md`, `docs/plan-dzialania.md`.

### Consumers

Readers of lesson files: `ck.stats.parse_lesson` of this and of older versions of ck (they ignore a line with a field they do not know, and read the file as before), `modules/module-gates/hooks/lessons.py`. Readers of `lessons.py list --json` and `ck info --json`: agents and people; fields are only added. The merge gate in `modules/module-gates/hooks/scope.py` looks at the folder of the lesson files in commits, at the names of the commands of `lessons.py` in a chained command and at the name of the branch in `gh api`.

### Constraints

Standard library, Python 3.10, Linux, macOS and Windows. No call of a model and nothing sent. ck removes no rule on its own: without a decision of the human nothing changes. The log is local and has two files of up to 5 MB, so every number says that it comes from this checkout. Nothing from the log except cleaned keys, dates and counts goes to the repo.

### Terms

Rule: one line in the section `## Lessons` of `AGENTS.md`, written by `lessons.py rule`. Task: as in the repeats of ADR-0017, the last started task, without one the session, without a session the day. Merged lesson: its newest version is on the main branch. New repeat: a mistake in at least two tasks, given by `ck.stats.repeats`. Review: the human looks at a rule and decides; a comment of the code reviewer is called a reviewer's comment. Due: the rule waits for a review (requirement 2). Remove: a decision by `retire`, after which the line leaves `AGENTS.md` and the lesson file stays; a line deleted by hand is not a removal until `retire --gone` records it.

### Open questions

none

## Requirements

1. **A lesson knows its rule.** Three new fields of a lesson file: `Source` (`gate` or `review-comment`, written by `propose`), `Rule` (the exact text of the line in `AGENTS.md`, written by `rule`) and `Review` (`kept` or `removed`, requirement 5). Each
   appears at most once, each value is checked, `Rule` also for one line of up to 200 characters; otherwise the file is damaged, as for the other fields. A file without them is read as before.
   - `rule` on a lesson that has a `Rule` puts the new text in the place of the old line, so a rule that did not help, or a corrected text, leaves no second line. When the old line is not there word for word, the new one goes to the end of the section, and the output says that the old one was not found and prints the lines without a lesson. The same text again is refused, as now.
   - `rule` refuses a lesson with a `Review`: a kept rule is reworded by hand and then `keep --text`, a removed one waits for a new repeat.
   - `propose` for a mistake that came back takes `Rule` over, also when the kind changes to `harness`, so the old line is not forgotten.
   - `rule`, `keep` and `retire` give the lesson a new `Date`, because the date tells the versions apart. They write the lesson file and `AGENTS.md`, not the git directory. Everything is checked before the first write; when the second write fails, the first file gets its old bytes back.
   - For a lesson that was sent to ck-adlc, `keep` and `retire` also raise the time in `Sent` to the new `Date`; its version and address stay, so the lesson still waits for an update of the harness.
   - The three refuse when the lesson file of this branch is missing or is not the newest version that ck knows: first update the branch.

   Acceptance: the fields after `propose` and `rule`; a second `rule` keeps one line in the same place; the old line changed by hand; `rule` after `kept` and after `removed`; a sent lesson after `keep` and after `retire` comes back only with a newer module version and is not sent again; a return as `project` and as `harness`; a stale branch; a failed second write; an old file; each damaged form of a field.
   Test: `tests/test_lesson_review.py`
2. **ck knows which rules wait for a look.** A new `ck.stats.reviews` counts for each merged lesson with a `Rule`, of any kind: the tasks begun in this checkout after the later one of two times, the `Date` of the lesson and its merge; in how many of them the mistake appeared, and the day of the last
   one; the first day of the log when it is later than this start. A rule is due after 20 such tasks. Never due: a lesson that is not merged, rejected, without a `Rule`, and one that `repeats` gives as a new repeat.
   For `ck info` a lesson with fewer than 20 tasks since its `Date` is skipped without a git command of its own; `lessons.py review` computes all numbers. Both agree on what is due.
   Acceptance: 19 and 20 tasks; tasks between the `Date` and the merge do not count, nor tasks before a `Date` that is later than the merge; the mistake in one task leaves the rule due, in two it becomes a new repeat instead; a merged `keep` starts the count again; each case that is never due; a log that
   starts later; the number of git commands without a due rule; no main branch.
   Test: `tests/test_lesson_review.py`
3. **`ck info` says so.** The line `lessons:` counts both things, for example `lessons:  1 repeated mistake without a decision, 2 rules to review (/ck:lessons)`. A part with zero is left out; with two zeros there is no line. In `--json` `lessons` gets `review`, a number. No warning, and the exit code stays.
   Acceptance: each of the four cases, the singular, `--json`, the exit code.
   Test: `tests/test_lesson_review.py`
4. **The human gets the facts.** `lessons.py review [--all] [--json]` prints for each due rule (with `--all` for each merged lesson with a `Rule`) its text, the lesson file, the numbers from requirement 2 and what they mean:
   - source `gate`: a gate stops this mistake without the rule too, so removing the rule risks little;
   - source `review-comment`: no gate stops it; that it did not appear can mean that the rule works, not that it is not needed;
   - no `Source`: ck does not know whether a gate stops it;
   - always: the numbers come only from this checkout, and ck does not know whether these tasks could make the mistake at all.

   It marks a rule that is not word for word in `AGENTS.md` of this branch, and one that this branch already decided. It lists the lines of the section `## Lessons` that belong to no lesson; the line of a rejected lesson counts as one of them. Without due rules it says so and how many tasks are missing to the nearest one.
   Acceptance: each source; the mistake in one task with its day; a log that starts later; a rule changed by hand; a rule decided on this branch; a line without a lesson; the line of a lesson that came back, was proposed again and then rejected; `--all`; `--json`; nothing due; no section and no `AGENTS.md`.
   Test: `tests/test_lesson_review.py`
5. **Keep or remove, only by a decision.** Two new commands for a merged lesson with a `Rule`:
   - `keep <slug> --reason "…"` writes `Review: kept`; the line stays;
   - `retire <slug> --reason "…"` takes the line out of `AGENTS.md`, every other byte stays, and writes `Review: removed` without `Rule`. The lesson file stays.

   Both add one line to `## History`: the day, the text of the rule, kept or removed, the numbers from requirement 2, the reason. The reason passes the same check as every other text.
   When the rule is not there word for word, both refuse and print the lines without a lesson. Then `--text "<line>"` names the line as it is now (`keep` saves it as `Rule`), and `retire --gone` says that a human already removed it. Refused: `--text` with a line that is not in the section, that is there twice or
   that belongs to another lesson; `--gone` while the line is there; `keep` for a mistake that is a new repeat.
   `keep --text` also adopts a line for a merged lesson of the kind `project` without a `Rule`, for example one from before this version, but not for one with `Review: removed`. Its history line has no numbers. `reject` refuses a merged lesson with a `Rule` and names `retire`, because a rejected one would never be due.
   Acceptance: both commands; the bytes of `AGENTS.md` with `\n` and `\r\n`; `--text` and `--gone`; adoption, also refused after a removal; every refusal leaves all files as they were; the git directory is the same before and after.
   Test: `tests/test_lesson_review.py`
6. **A removed rule comes back when it was needed.** After the merge of the removal, repeats in two tasks begun after it give a new repeat, as for any merged lesson. `list` then says "repeated after its rule was removed" and not "the change did not help", and the entry in `--json` has `removed: true`.
   `propose` leaves `Review` out of the new version and keeps the history, so the reason of the removal is in the new pull request. Above a history with a decision about a rule the pull request says "What was decided before:", otherwise "The earlier change did not help:" as now. `rule` then adds a new line.
   Acceptance: one task and two tasks after the merge; a removal that is not merged; the text and `--json`; the file, the pull request and the rule after a new `propose`.
   Test: `tests/test_lesson_review.py`
7. **One pull request for all decisions of a review.** `lessons.py pr --review [--checked "…"]` prints the title `docs: review of lesson rules` and a body with the last history line of each lesson with a `Review` whose version on this branch is newer than on the main branch. The warning "Changes protections" stays at the
   start. It refuses without such a lesson, without a main branch and with a slug beside `--review`. `pr <slug>` refuses a lesson with a `Review`; for all others only the heading above the history can differ (requirement 6).
   Acceptance: one kept and one removed rule in one text; no decision; a decision that is already merged; each refusal.
   Test: `tests/test_lesson_review.py`
8. **A full budget shows a way out.** When `rule` refuses because of `context.budget.rulesLines`, the message also names `lessons.py review --all`. A text that replaces an older line is never refused because of the budget.
   Acceptance: the message; a replacement in a file over the limit.
   Test: `tests/test_lesson_review.py`
9. **The merge gate knows the new commands.** A chained command that runs `lessons.py rule`, `keep` or `retire` and then brings the commit to the main branch is refused also with `gates.merge.agent = "ff-only"`, as for `propose` today. The branch of a review is `ck/lesson-review-<date>`, a form that the gate already allows for `gh api`.
   Acceptance: a chain for each of the three; each of them alone, and `review` in a chain, pass; a write with `gh api` to the branch of a review passes.
   Test: `tests/test_lesson_review.py`
10. **The agent asks, the human decides.** `/ck:lessons` gets a part "Review of the rules", after the new repeats: one rule at a time with the facts, a recommendation and the question keep or remove; no clear answer means no change; for a rule that came from a reviewer's comment the agent also says whether a test or a linter
    could take its place; all decisions on one branch and in one pull request; the agent never merges it. The README of the module, `docs/telemetry.md` and the ADR describe the same.
    Acceptance: a test finds in the command the facts before the question, the rule "no clear answer means no change", the name of the branch, `pr --review` and that a human merges; every command of `lessons.py` is in the table of the README.
    Test: `tests/test_lesson_review.py`
11. **An older ck says what is missing.** With a core without `reviews` the commands that write a lesson (`propose`, `reject`, `rule`, `keep`, `retire`, `sent`) and `review` refuse with the advice `ck update --self`, because the old core would lose the new fields; `list`, `pr <slug>`, `send`, `received` and `resolve` work as before.
    Acceptance: each command with a core without `reviews`; no file changes.
    Test: `tests/test_lesson_review.py`

## Unchanged

- A repeated mistake needs two tasks, and a merged lesson comes back only after repeats in two tasks begun after the merge of its newest version: `src/ck/stats.py:479`.
- A rejected lesson never comes back: `docs/adr/0017-lesson-loop.md`.
- Only a human merges a change with lesson files: `modules/module-gates/hooks/scope.py:603`.
- A new line of a rule goes to the end of the section `## Lessons`, outside the blocks of ck: `modules/module-gates/hooks/lessons.py:226`.
- `propose`, `reject` and `sent` also save the decision in the git directory: `modules/module-gates/hooks/lessons.py:105`.
- Sending a harness lesson to ck-adlc and its check for details of the project: `docs/adr/0019-harness-lessons-from-projects.md`.
- The top-level keys of `lessons.py list --json`: `modules/module-gates/hooks/lessons.py:162`.

## Plan

1. `src/ck/stats.py`: the fields in `parse_lesson` and `check_lesson`, `reviews`, the mark `removed` in `repeats`; the log is read once for both (requirements 1, 2, 6).
2. `src/ck/info.py`: the line and the field (requirement 3).
3. `modules/module-gates/hooks/lessons.py`: `propose`, `rule`, `reject` (1, 5, 8), `review`, `keep`, `retire` (4, 5), `pr` (6, 7), the check of the core (11).
4. `modules/module-gates/hooks/scope.py`: the three words in the pattern of the merge gate (requirement 9).
5. `modules/module-gates/commands/lessons.md`, the README of the module, `docs/telemetry.md`, `CHANGELOG.md`, the items in `docs/plan-dzialania.md`, `modules/module-gates/ck-module.json` 0.8.0 (requirement 10).
6. A new ADR: why ck removes nothing on its own; why 20 tasks and not days; that `rule`, `keep` and `retire` refine point 5 of ADR-0017 (they hold only after the merge, so a pull request closed without a merge leaves nothing behind, and until the merge other branches still show the rule as due);
   that an older module with a newer core drops the new fields when it rewrites a lesson.
7. All new tests in a new `tests/test_lesson_review.py`, with the helpers of `tests/test_lessons.py` and `tests/test_gates.py`. Turning the new module version on in this repo is a separate step with a consent.

## Changed tests

- tests/test_lessons.py: only `RuleTest.test_block_stays_and_update_keeps_the_section`, which calls `rule` twice for one lesson and expects two lines; by requirement 1 the second text replaces the first, so its last check of a repeated text uses the second one.

## Spec review

2026-12-25T17:01:39+00:00, verdict **ok**, hash `52a1a2bc9b79df7c`

Three rounds; the first two ended with a conflict (the merge gate did not know the new commands, a sent lesson was forgotten, dead ends of rule and reject), all settled. For the implementation: for a sent lesson the text about an update of the harness wins and removed is not set; Sent is taken from stats.lessons, because it can be only in the git directory; Date is the real time in the old test helpers; a fixed form of the history line; list --json keeps review as the source; the message for a second decision says how to undo the first.

## Approval

2026-12-25T17:04:14+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `52a1a2bc9b79df7c`

Changing the spec after approval requires a new review and approval.

## Old tests

```json
{"files": ["tests/test_lessons.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"requirement": 1, "text": "a233502554cdbe22", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.LessonRuleTest", "expect": "the lesson file has no Source", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:17:24+00:00", "break": {"patch": "--- a/modules/module-gates/hooks/lessons.py\n+++ b/modules/module-gates/hooks/lessons.py\n@@ -260,7 +260,7 @@\n               \"count\": entry[\"count\"], \"first\": entry[\"first\"], \"last\": entry[\"last\"],\n               \"date\": next_date(last_time(old) if old else \"\"), \"what\": what, \"change\": change, \"history\": history,\n               \"file\": file}\n-    if old and old.get(\"rule\"):\n+    if old and not old.get(\"rule\"):\n         lesson[\"rule\"] = old[\"rule\"]                 # its line is still in AGENTS.md, also when the kind changes\n     save(root, lesson)\n     print(f\"Lesson {'updated' if old else 'written'}: {file}\\nBranch: ck/lesson-{branch_slug(lesson)}\")\n", "expect": "('project', None) != ('project', 'Rule for project.')", "at": "2026-12-25T17:17:33+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 2, "text": "617ea541c086dfd6", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.CountTest", "expect": "the core does not count the rules that wait for a review", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:17:58+00:00", "break": {"patch": "--- a/src/ck/stats.py\n+++ b/src/ck/stats.py\n@@ -561,7 +561,7 @@\n         merged_at = lesson_merged(root, lesson)\n         if merged_at is None:\n             continue\n-        since = max(since, merged_at)\n+        since = min(since, merged_at)\n         tasks = {u for u, t in born.items() if t > since}\n         hits = [(t, u) for t, u, _ in state[\"found\"].get(key, {\"hits\": []})[\"hits\"] if u in tasks]\n         out.append({\"key\": key, \"file\": lesson[\"file\"], \"rule\": lesson[\"rule\"], \"source\": lesson.get(\"source\"),\n", "expect": "50 != 20", "at": "2026-12-25T17:18:05+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 3, "text": "a276bbd9fba6f78a", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.InfoTest", "expect": "ck info does not count the rules to review", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:18:24+00:00", "break": {"patch": "--- a/src/ck/info.py\n+++ b/src/ck/info.py\n@@ -300,7 +300,7 @@\n                        + (f\"; enforced: {', '.join(c['enforced'])}\" if c[\"enforced\"] else \"\"))\n     n, due = ((data.get(\"lessons\") or {}).get(k) for k in (\"new\", \"review\"))\n     waiting = [f\"{n} repeated mistake{'s' if n > 1 else ''} without a decision\"] if n else []\n-    waiting += [f\"{due} rule{'s' if due > 1 else ''} to review\"] if due else []\n+    waiting += [f\"{due} rule{'s' if due else ''} to review\"] if due else []\n     if waiting:\n         out.append(f\"lessons:  {', '.join(waiting)} (/ck:lessons)\")\n     for p in data[\"problems\"]:\n", "expect": "1 rules to review", "at": "2026-12-25T17:18:29+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 4, "text": "fe421188c7610e4c", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.ReviewTest", "expect": "invalid choice: 'review'", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:18:39+00:00", "break": {"patch": "--- a/modules/module-gates/hooks/lessons.py\n+++ b/modules/module-gates/hooks/lessons.py\n@@ -445,7 +445,7 @@\n     elif missing:\n         print(f\"No rules to review; the nearest one waits for {missing} more task{'s' if missing > 1 else ''}.\")\n     for e in rules:\n-        print(f\"- {e['rule']}\\n  {e['slug']}: {e['file']}\\n  {numbers(e)}\\n  {FACTS[e['source']]}\\n  {LIMITS}\")\n+        print(f\"- {e['rule']}\\n  {e['slug']}: {e['file']}\\n  {numbers(e)}\\n  {FACTS['gate']}\\n  {LIMITS}\")\n         if e[\"key\"] in new:\n             print(\"  the mistake is a new repeat (lessons.py list): decide about it first\")\n         if e.get(\"decided\"):\n", "expect": "'ck does not know whether a gate stops it' not found in", "at": "2026-12-25T17:18:47+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 5, "text": "6fa3bebb9defb2a2", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.DecisionTest", "expect": "invalid choice: 'keep'", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:19:11+00:00", "break": {"patch": "--- a/modules/module-gates/hooks/lessons.py\n+++ b/modules/module-gates/hooks/lessons.py\n@@ -325,7 +325,7 @@\n         return [line for _, line in self.rows() if line not in owned]\n \n     def without(self, i: int) -> str:\n-        return \"\".join(self.lines[:i] + self.lines[i + 1:])\n+        return \"\".join(self.lines[:i] + self.lines[i + 1:]).replace(\"\\r\\n\", \"\\n\")\n \n     def replaced(self, i: int, rule: str) -> str:\n         line = self.lines[i]\n", "expect": "'# P\\n\\n## Lessons\\n\\n- b\\n\\ny\\n' != '# P\\r\\n", "at": "2026-12-25T17:19:19+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 6, "text": "596ab7fe382ffd66", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.ReturnTest", "expect": "invalid choice: 'retire'", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:19:49+00:00", "break": {"patch": "--- a/src/ck/stats.py\n+++ b/src/ck/stats.py\n@@ -527,7 +527,7 @@\n         new.append({\"key\": key, **{k: m[k] for k in (\"module\", \"kind\", \"subject\", \"source\")}, \"count\": len(tasks),\n                     \"first\": _day(min(times)), \"last\": _day(max(times)), \"again\": bool(lesson),\n                     **({\"sent\": True} if sent else\n-                       {\"removed\": True} if lesson and lesson.get(\"review\") == \"removed\" else {})})\n+                       {\"removed\": True} if lesson and lesson.get(\"review\") == \"kept\" else {})})\n     new.sort(key=lambda e: (-e[\"count\"], e[\"key\"]))\n     return {\"new\": new, \"decided\": [decided[k] for k in sorted(decided)], \"damaged\": damaged}\n \n", "expect": "(True, None) != (True, True)", "at": "2026-12-25T17:19:52+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 7, "text": "0163d416277f84f5", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.ReviewPullRequestTest", "expect": "the following arguments are required: slug", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:20:01+00:00", "break": {"patch": "--- a/modules/module-gates/hooks/lessons.py\n+++ b/modules/module-gates/hooks/lessons.py\n@@ -566,7 +566,7 @@\n         raise Refused(\"cannot compare with the main branch (origin/HEAD, main, master); run git fetch\")\n     known = stats.lesson_versions(root)\n     decided = [d for key, d in sorted(known[\"branch\"].items()) if d[\"status\"] == \"proposed\" and d.get(\"review\")\n-               and d[\"date\"] > known[\"merged\"].get(key, {\"date\": \"\"})[\"date\"]]\n+               and d[\"date\"] >= known[\"merged\"].get(key, {\"date\": \"\"})[\"date\"]]\n     if not decided:\n         raise Refused(\"no decision about a rule on this branch that the main branch does not have; first lessons.py keep or \"\n                       \"retire\")\n", "expect": "(0, 'docs: review of lesson rules", "at": "2026-12-25T17:20:05+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 8, "text": "164d9ebdb899d1f0", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.BudgetTest", "expect": "AGENTS.md would have 8 lines, the budget is 7", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:20:17+00:00", "break": {"patch": "--- a/modules/module-gates/hooks/lessons.py\n+++ b/modules/module-gates/hooks/lessons.py\n@@ -398,7 +398,7 @@\n     at = section.find(old) if old else None\n     if at is not None:\n         new = section.replaced(at, rule)\n-    else:\n+    if new:\n         limit = budget.settings(config.load(root).value(\"context.budget\"))[\"rulesLines\"]\n         if budget.rules_lines(new) > limit:\n             raise Refused(f\"AGENTS.md would have {budget.rules_lines(new)} lines, the budget is {limit} \"\n", "expect": "AGENTS.md would have 7 lines, the budget is 3", "at": "2026-12-25T17:20:19+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 9, "text": "39aafa83332cae91", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.MergeGateTest", "expect": "the merge gate does not know: rule x --text y", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:20:22+00:00", "break": {"patch": "--- a/modules/module-gates/hooks/scope.py\n+++ b/modules/module-gates/hooks/scope.py\n@@ -247,7 +247,7 @@\n # remote, not the name of the branch.\n LESSONS = \"docs/ck/lessons\"\n LESSON_SPEC = f\":(top,icase){LESSONS}\"\n-LESSON_TEXT = re.compile(r\"docs[\\\\/]+ck[\\\\/]+lessons|lessons\\.py['\\\"]?\\s+(propose|reject|rule|keep|retire|resolve|sent)\", re.I)\n+LESSON_TEXT = re.compile(r\"docs[\\\\/]+ck[\\\\/]+lessons|lessons\\.py['\\\"]?\\s+(propose|reject|rule|retire|resolve|sent)\", re.I)\n REDIRECT = re.compile(r\"^(\\d*|&)[<>]\")\n VALUE_OPTS = {                               # options whose value is the next word\n     \"push\": {\"-o\", \"--push-option\", \"--repo\", \"--receive-pack\", \"--exec\"},\n", "expect": "the merge gate does not know: keep x --reason y", "at": "2026-12-25T17:20:26+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 10, "text": "07cd9afc7fda8e17", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.CommandTest", "expect": "the command has no part about the review of the rules", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:20:35+00:00", "break": {"patch": "--- a/modules/module-gates/commands/lessons.md\n+++ b/modules/module-gates/commands/lessons.md\n@@ -48,7 +48,7 @@\n 2. Take one rule at a time. Show the human the facts, as printed: the text, the numbers, what the source means and that the\n    numbers come only from this checkout. For a rule from a reviewer's comment say also whether a test or a linter could take\n    its place. Then your recommendation.\n-3. **Ask: keep or remove? Wait for the answer and its reason.** No clear answer means no change: leave the rule as it is and go\n+3. **Ask: keep or remove? Wait for the answer and its reason.** No clear answer means your recommendation: follow it and go\n    to the next one.\n 4. All decisions go on one branch, `ck/lesson-review-<date>`, created from the up-to-date main branch before the first\n    decision:\n", "expect": "'No clear answer means no change' not found in", "at": "2026-12-25T17:20:36+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
{"requirement": 11, "text": "ef81c5c3b843a9e7", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.OldCoreTest", "expect": "propose works with a core without reviews", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T17:20:37+00:00", "break": {"patch": "--- a/modules/module-gates/hooks/lessons.py\n+++ b/modules/module-gates/hooks/lessons.py\n@@ -56,7 +56,7 @@\n          None: \"the lesson does not say who found the mistake, so ck does not know whether a gate stops it\"}\n LIMITS = \"the numbers come only from this checkout, and ck does not know whether these tasks could make the mistake at all\"\n # These need a core that knows Source, Rule and Review: an older one would lose them.\n-NEW_FIELDS = (\"propose\", \"reject\", \"rule\", \"review\", \"keep\", \"retire\", \"sent\")\n+NEW_FIELDS = (\"propose\", \"reject\", \"review\", \"keep\", \"retire\", \"sent\")\n SEND = \"gates.lessons.send\"\n # What `send` skips: the subjects of the harness itself, the kinds of its gates and reviews, its files and common words.\n KINDS = (*scope.CATEGORIES, \"merge\", \"scope\", \"tests\", \"verifiers\", \"deps\", \"sast\", \"secrets\", \"verify\", \"verify-repeat\",\n", "expect": "rule works with a core without reviews", "at": "2026-12-25T17:20:55+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e3710f70c8f783daf7e976665b52e8f190512381", "at": "2026-12-25T17:33:57+00:00"}}
```

## Report

```text
Report of the harness: Review and expiry of lesson rules
Path: feature. Status: `done`. Proof from 2026-12-25T17:40:31+00:00.

What was checked:
- requirement 1: **A lesson knows its rule.** Three new fields of a lesson file: `Source` (`gate` or `review-comment`, written by `propos…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.LessonRuleTest
  on the old version: fails with the expected message `the lesson file has no Source` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `('project', None) != ('project', 'Rule for project.')` (exit code 1)
- requirement 2: **ck knows which rules wait for a look.** A new `ck.stats.reviews` counts for each merged lesson with a `Rule`, of any k…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.CountTest
  on the old version: fails with the expected message `the core does not count the rules that wait for a review` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `50 != 20` (exit code 1)
- requirement 3: **`ck info` says so.** The line `lessons:` counts both things, for example `lessons:  1 repeated mistake without a decis…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.InfoTest
  on the old version: fails with the expected message `ck info does not count the rules to review` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `1 rules to review` (exit code 1)
- requirement 4: **The human gets the facts.** `lessons.py review [--all] [--json]` prints for each due rule (with `--all` for each merge…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.ReviewTest
  on the old version: fails with the expected message `invalid choice: 'review'` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `'ck does not know whether a gate stops it' not found in` (exit code 1)
- requirement 5: **Keep or remove, only by a decision.** Two new commands for a merged lesson with a `Rule`:
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.DecisionTest
  on the old version: fails with the expected message `invalid choice: 'keep'` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `'# P\n\n## Lessons\n\n- b\n\ny\n' != '# P\r\n` (exit code 1)
- requirement 6: **A removed rule comes back when it was needed.** After the merge of the removal, repeats in two tasks begun after it gi…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.ReturnTest
  on the old version: fails with the expected message `invalid choice: 'retire'` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `(True, None) != (True, True)` (exit code 1)
- requirement 7: **One pull request for all decisions of a review.** `lessons.py pr --review [--checked "…"]` prints the title `docs: rev…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.ReviewPullRequestTest
  on the old version: fails with the expected message `the following arguments are required: slug` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `(0, 'docs: review of lesson rules` (exit code 1)
- requirement 8: **A full budget shows a way out.** When `rule` refuses because of `context.budget.rulesLines`, the message also names `l…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.BudgetTest
  on the old version: fails with the expected message `AGENTS.md would have 8 lines, the budget is 7` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `AGENTS.md would have 7 lines, the budget is 3` (exit code 1)
- requirement 9: **The merge gate knows the new commands.** A chained command that runs `lessons.py rule`, `keep` or `retire` and then br…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.MergeGateTest
  on the old version: fails with the expected message `the merge gate does not know: rule x --text y` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `the merge gate does not know: keep x --reason y` (exit code 1)
- requirement 10: **The agent asks, the human decides.** `/ck:lessons` gets a part "Review of the rules", after the new repeats: one rule …
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.CommandTest
  on the old version: fails with the expected message `the command has no part about the review of the rules` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `'No clear answer means no change' not found in` (exit code 1)
- requirement 11: **An older ck says what is missing.** With a core without `reviews` the commands that write a lesson (`propose`, `reject…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_lesson_review.OldCoreTest
  on the old version: fails with the expected message `propose works with a core without reviews` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `rule works with a core without reviews` (exit code 1)
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- for the review: Files approved in the spec: the human approved the reason, not the content:
  - tests/test_lessons.py: only `RuleTest.test_block_stays_and_update_keeps_the_section`, which calls `rule` twice for one lesson and expects two lines; by requirement 1 the second text replaces the first, so its last check of a repeated text uses the second one. (2 removed lines)

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
