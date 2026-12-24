# Feature: Contracts, consumers and a test for every requirement

Path: feature
Status: approved
Base: c06683b2359d469fb2e48835ac7fcb250b6a4b0a
Start: 2026-12-24T07:42:07+00:00

## Intent

### Problem

A change of an API contract can go through the quick path; a spec does not say who uses the changed thing or what disputed words mean; and nothing checks that a requirement of a feature got a test that failed before the code.

### Outcome

Contract files need a plan, every spec names its consumers and terms, and a feature cannot be finished until every requirement has its proof: a test that failed first and passes now, a test that passed all the time, or a check by the human that was approved with the spec.

### Affected

module-paths: router and quick change, spec template and check, feature commands, skill, reviewer agent, README, settings; `tests/test_paths.py`, `scripts/behavior.py`, `CHANGELOG.md`; in `docs/` the feature
diagram, `docs/adapters.md` and an ADR. Users: everyone who uses /ck:feature and /ck:work.

### Constraints

Python 3.10+, standard library; Linux, macOS and Windows; no change in the core; quick changes and bugs get no new steps

### Open questions

none

## Requirements

1. **Contract files need a plan.** A new setting `paths.contractFiles` (a `grow` list, like `paths.riskPaths`) has patterns of
   file names, compared with the name alone and without regard to case: `openapi*`, `swagger*` and `asyncapi*` with
   `.json`, `.yaml` and `.yml`, `*.proto`, `schema*.graphql`, `*.graphqls`, `*.avsc`, `*.wsdl`. Such a file is treated like
   one from `paths.riskPaths`. Other `*.graphql` files are left out: in clients they are queries, not contracts.
   Acceptance: `route` sends a one-line change of `api/openapi.yaml`, `OpenAPI.yaml`, `x/user.proto` and `schema.graphql` to
   `feature`; `src/schema/queries/user.graphql` and `openapi-client/index.js` stay `quick`; a quick change that touches
   `x/user.proto` is referred to the human at the end of the turn; the defaults in the code and in the schema are equal.
2. **A spec names its consumers and its terms.** `start feature` writes two more parts of the intent: `### Consumers` (who
   uses the thing that changes: services, clients, jobs, people) and `### Terms` (words that could be understood in two
   ways, with the meaning used here). They can be given with `--consumers` and `--terms`. `none` is an answer; the
   placeholder is not.
   Acceptance: the values of both options are in the file; `spec-check` names each of the two parts that has the
   placeholder, is empty or is missing, and passes with `none` in both.
3. **A change of a contract says how it behaves.** When Affected or Plan names in backticks a contract file of requirement 1
   (a pattern with `*` does not count), the spec needs a section `Contract` before the review section, so inside the hash,
   with four lines: `Compatibility:`, `Retries:`, `Order:`, `Errors:`. An empty line is not an answer, `does not apply` is.
   When the implementation changed a contract file and the spec has no such section, `finish` says so for the human and writes it into the section `Tests`; it does not refuse.
   Acceptance: `spec-check` names the missing and the empty points for a plan with `api/openapi.yaml`, also when the section is after the review; it passes with all four and does not mention the section for a plan without a
   contract file; a test of the note in `finish`.
4. **Every requirement names its test.** Requirements are numbered at the start of the line (indented lists do not count),
   and each has one line `Test:` with one test file in one of three forms: `<test file>`; `<test file>, passes before the change` for behavior that
   has to stay; `manual, <how the human checks it>`. The human sees the second and third form before the approval: `spec-review`
   and the messages at the end of the turn that wait for the approval (also after a `conflict`) list them.
   Acceptance: `spec-check` names the numbers of the requirements without a `Test:` line and of those with `manual` without a
   description, and refuses a list without numbers or with a repeated number; all these messages have the list.
5. **The test ran before the code of its requirement.** After the approval `paths.py test --requirement N --cmd "<command>"
   --expect "<message fragment>"` runs the command and saves the result only when the test fails for the given reason. The
   test did not run, passes or fails for another reason: a refusal, with the checks of `repro` and messages of its own. For the form `passes before the change` the test has to pass and
   `--expect` is refused; for the first form it is required. It refuses before the approval, for an unknown number
   and for a manual requirement. A second call for a requirement replaces the first. Unlike `repro` it does not refuse when
   code has changed, because the requirements are done one after another: the record lists the code files changed so far,
   and says when the command does not contain the name of the test file without its extension. It is a proof that the test could fail, not that
   nobody wrote the code first.
   Acceptance: a test for each refusal, for both forms, for the list of changed files and for the note about the name (`python -m unittest test_x`
   gives no note for `tests/test_x.py`).
6. **A feature is finished only when these tests pass.** `finish` of a feature runs the saved commands (the same command
   only once), says which one is running, and refuses with the numbers of the requirements without a record or with a red test.
   The records are in the spec file in a section `Tests`, always after the approval section, so outside the hash, as one line of
   JSON each (a command may have quotes, backticks and line breaks): per requirement
   the command, the expected reason, the exit codes, the times and the notes of requirements 3 and 5, or `manual`.
   `spec-check` refuses a section `Tests` anywhere before the end of the approval section. The commands do not run at the end of a turn; each has the time limit of
   `repro`, and the skill says to run `finish` in the background when the tool's limit for a command is shorter.
   Acceptance: `finish` refuses without a record and with a red test, passes with green ones, runs a shared command once,
   writes the section with these fields, and the approval stays valid; a
   command with a line `## x`, a backtick and quotes is read back unchanged.
7. **The records survive `resume`, and an edited record does not count.** The file is outside the hash and anyone could edit it, so
   the fingerprint of every record is also in the local state of the task. `finish` runs only commands whose record matches it.
   `resume` reads the records from the committed file, prints each with its full command among what could not be checked, and
   takes their fingerprints. A record also has the hash of the text of its requirement: when the requirement has changed, `resume`
   says so and a new record is needed.
   Acceptance: a feature with the first of two requirements committed is resumed in another clone, approved and finished
   without a new record for the first one; a command edited in the file after `test` or after `resume` is not run and
   `finish` refuses; a damaged line and a record of a reworded requirement are reported and need a new record.
8. **Specs that were started earlier still work.** A new spec has `Format: 2` in the header, and this line is a part of its
   hash. Requirements 2 to 7 apply only to such a spec. A spec without the line keeps its hash, its review and its approval,
   and `finish` treats it as before. `spec-check`, `spec-review` and the messages at the end of the turn before the approval say when a spec is in the old format and
   what is therefore not checked. Any other value of `Format` is refused with the advice to update the module.
   Acceptance: an approved and a reviewed spec in the old format go through `approve`, `resume` and `finish` as before;
   removing `Format: 2` from a reviewed new spec makes the review invalid; the message about the old format; the refusal of
   `Format: 3`.
9. **The hash covers the whole spec.** Today the hashed text ends at the first place that has the name of the review heading, also
   in the middle of a sentence, and what follows could change after the approval. For `Format: 2` the start and the end are whole
   heading lines outside code blocks, and the same way finds the sections of requirements 3 and 6. A second heading of the same
   name is refused by `spec-check`. Specs in the old format keep their hash, but `spec-check` and `approve` refuse one in which the
   name of the heading stands earlier than the heading itself, and say why.
   Acceptance: in a new spec that names the heading in a requirement, a change after that place makes the approval
   invalid; the same spec in the old format is refused by both commands; an old spec without it is approved as before.
10. **Skill, reviewer and documents follow.** The feature skill has the new steps and the way back when the approved form of a
   test turns out wrong (edit, commit, `resume --replace`, review, approval). The spec reviewer checks whether the
   consumers are complete, the terms are used in one meaning and every test can check its requirement. README of the
   module, ADR 0021 with a note in ADR-0015, `docs/adapters.md`, the feature diagram, `CHANGELOG.md`; the module version is 0.7.0.
   Acceptance: `python scripts/verify.py test` with the language and docs tests; the mock scenario `paths-feature` in
   `scripts/behavior.py`, extended with a refusal of `test` before the approval, passes for claude, codex and gemini.

## Unchanged

- Quick changes and bugs keep their steps and limits (`modules/module-paths/hooks/paths.py:178`, `docs/adr/0012-quick-change-limits.md`);
  only the list of files that need a plan is longer.
- Only the human approves a spec, with the same message and the same proof of who sent it: `docs/adr/0018-approval-in-chat-and-resume.md`.
- The approval does not move between machines, and `resume` shows what could not be checked: `docs/adr/0018-approval-in-chat-and-resume.md`.
- The human can add paths that need a plan, never remove the default ones (`grow`): `modules/module-paths/config.schema.json:36`.
- `repro` and `verify` of a bug give the same answers: `modules/module-paths/hooks/paths.py:421`.
- One approval of the spec and the plan together, implementation in a new session: `docs/adr/0015-feature-path.md`.
- What the end of the turn blocks does not change, apart from the contract files: `modules/module-paths/README.md`.

## Plan

1. `paths.contractFiles` in the router and the quick change: `modules/module-paths/hooks/paths.py`,
   `modules/module-paths/config.schema.json`; tests in `tests/test_paths.py` (requirement 1).
2. `Format: 2` and its hash, the template, `--consumers` and `--terms`, `spec-check` for consumers, terms, contract and test
   lines, the hash by headings, the lists before the approval: `modules/module-paths/hooks/feature.py`, `modules/module-paths/hooks/paths.py`; tests in
   `tests/test_paths.py` (requirements 2, 3, 4, 8, 9).
3. The run and the refusals of `repro` as one function, used by `repro` and by the new command `test`:
   `modules/module-paths/hooks/paths.py`, `modules/module-paths/hooks/feature.py`; tests in `tests/test_paths.py` (requirement 5).
4. `finish` with the tests and the section `Tests`, then `resume` with the records and their fingerprints: `modules/module-paths/hooks/feature.py`;
   tests in `tests/test_paths.py` (requirements 3, 6, 7, 8).
5. `modules/module-paths/skills/ck-path-feature/SKILL.md`, `modules/module-paths/agents/paths-spec-reviewer.md`,
   `modules/module-paths/README.md`, `modules/module-paths/ck-module.json`, ADR 0021 and `docs/adr/0015-feature-path.md`,
   `docs/architecture/diagram-feature.html`, `docs/adapters.md`, `CHANGELOG.md`, `scripts/behavior.py` (requirement 10).

Not in this task: turning the new version on in ck-adlc itself (`ck module update` needs a separate consent), a gate that
compares two versions of a contract, and questions of the guard in telemetry.

## Spec review

2026-12-24T07:46:59+00:00, verdict **ok**, hash `59a1744dc1507f5a`

No contradiction. For the implementation: the fingerprint covers only the fields written by test; one search of headings for reading and writing; messages say how to get a new record when the code exists; requirement 9 is the exception to requirement 8; the contract note has a line of its own in Tests

## Approval

2026-12-24T07:47:56+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `59a1744dc1507f5a`

Changing the spec after approval requires a new review and approval.

