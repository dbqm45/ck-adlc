# ADR-0025: Review of lesson rules

Status: accepted, 25 Dec 2026. Basis: the specification
[2026-12-25-review-and-expiry-of-lesson-rules.md](../ck/tasks/2026-12-25-review-and-expiry-of-lesson-rules.md). Builds on
[ADR-0017](0017-lesson-loop.md) (lesson loop) and refines its point 5.

## Context

A rule from a merged lesson stayed in `AGENTS.md` forever. Every rule is read in every session and uses the budget of lines,
and nothing said which rules still help. With a full budget `lessons.py rule` refused without a hint, and a second lesson for
the same mistake added a second rule next to the one that did not help.

## Decision

1. **ck removes nothing on its own.** A mistake that did not appear can mean two things: the rule is not needed, or it works.
   The log cannot tell them apart, so ck shows the facts and what they do not say, the agent asks, and the human decides:
   `keep` or `retire`. Without a clear answer nothing changes. The decisions go to the team in one pull request that only a
   human merges.
2. **A rule waits for a review after 20 tasks, not after some days.** A rule can show its use only in a task. In a repo where
   nobody works for a month, days would bring rules to review about which ck knows nothing new. The tasks are the ones of
   ADR-0017, begun in this checkout after the date of the lesson and after its merge. The number is a constant without a
   setting: there is no data yet that would say who needs another one.
3. **`keep` starts the count again.** It gives the lesson a new date, so the rule waits again after 20 new tasks. The same
   holds for the repeats: mistakes from before the merge of a `keep` do not count any more, and a new repeat needs two tasks
   begun after it. Therefore `keep` refuses a mistake that is already a new repeat.
4. **A lesson knows its rule.** The lesson file has the source of the mistake, the exact text of the rule and the decision.
   A new rule of the same lesson takes the place of the old one. A line changed by hand is never guessed: the human names it.
5. **A removal is not a rejection.** The lesson file stays, and repeats in two tasks begun after the merge of the removal bring
   the lesson back, with the note that its rule was removed and with the reason. A rejected lesson would never come back, so
   `reject` refuses a merged lesson with a rule.
6. **`rule`, `keep` and `retire` hold only after the merge.** They write the lesson file and `AGENTS.md`, not the git directory.
   This refines point 5 of ADR-0017, which stays for `propose`, `reject` and `sent`. A pull request closed without a merge
   leaves nothing behind; until the merge other branches still show the rule as waiting.
7. **For a lesson sent to ck-adlc** `keep` and `retire` move the time in `Sent` with the date. The lesson still waits for a newer
   version of the module and is not sent again.

## Consequences

- The numbers come from one checkout, and the log keeps two files of up to 5 MB. Two people can see different rules waiting.
- Work without a task counts as in ADR-0017: a session, or a day for a record without a session, counts like a task.
- The module needs a core with `reviews()`. With an older one the commands that write a lesson refuse, because that core would
  drop the new fields; the commands that only read work as before.
- The other way round is not covered: an older module with a newer core drops the new fields when it rewrites a lesson
  (`propose`, `reject`, `sent`). The rule then has no owner until `keep --text`. Update the module in all checkouts of a team.
- Rules from before this version have no `Rule` field and never wait for a review until `keep --text` names their line.
- A rule that a human deletes by hand is not a removal until `retire --gone` records it.
