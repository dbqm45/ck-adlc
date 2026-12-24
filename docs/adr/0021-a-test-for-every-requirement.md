# ADR-0021: Contracts, consumers and a test for every requirement

Status: accepted, 24 Dec 2026. Basis: the specification
[2026-12-24-contracts-consumers-and-a-test-for-every-require.md](../ck/tasks/2026-12-24-contracts-consumers-and-a-test-for-every-require.md).
Supplements [ADR-0015](0015-feature-path.md) (the content of a specification, its hash, the end of the implementation) and
[ADR-0018](0018-approval-in-chat-and-resume.md) (what `resume` restores). Points 4 and 5 are changed by
[ADR-0022](0022-done-means-proven.md): the test runs on the old version in a copy, each requirement also has a break, and
`finish` repeats the whole proof.

## Context

A change of an API contract could go through the quick path. A specification did not say who uses the changed thing or what
disputed words mean. Nothing checked that a requirement got a test, or that this test could fail. The hash of the
specification ended at the first place with the name of the review heading, also in the middle of a sentence.

## Decision

1. **Contract files need a plan.** `paths.contractFiles` has patterns of file names, treated like `paths.riskPaths`. Only the
   name counts, because contracts are in different folders in every project. `*.graphql` is left out except `schema*`:
   in clients these files are queries.
2. **The specification names its consumers and terms**, and for a contract file also compatibility, retries, order and
   errors. The script checks only that there is an answer; whether it is true is judged by the reviewer and the human.
3. **Every requirement has one line `Test:`**: a test that fails first, a test that passes before the change, or a check by
   the human. The two weaker forms are allowed, but the human sees them listed before the approval. A line that looks
   like a requirement but has no number (a list, a heading, text under a group heading) is refused: it would have no test.
4. **`test` saves the proof before the code of the requirement.** It uses the run and the refusals of `repro`. Unlike `repro`
   it does not refuse when code has changed, because the requirements are done one after another; it lists the changed files.
5. **`finish` runs the saved tests, the end of a turn does not.** The tests of all requirements can take longer than the limit
   of a hook.
6. **The records are in the specification file, after the approval and outside the hash**, so they go into the commit and to
   another machine. The file can be edited, and `finish` runs commands from it, so the fingerprint of each record is in the
   local state. `resume` takes the fingerprints from the committed file after printing every command for the human. The
   fingerprint covers only what `test` wrote; a record also has the hash of the text of its requirement.
7. **`Format: 2` in the header, inside the hash.** The new rules apply only to such a specification, so features in progress
   keep their approval. An unknown value is refused instead of being checked with the wrong rules.
8. **The hash goes from one whole heading to another**, outside code blocks, and the same search finds the sections. A
   repeated heading is refused. An old specification keeps its hash, but one that names the review heading earlier is not
   approved, because the approval would not cover the rest.

## Consequences

- A record proves that the test fails without the code of the task. Since ADR-0022 the order in which the test and the code
  were written does not matter.
- Like the approval, the fingerprints stop a mistake and a shortcut, not an agent that deliberately writes the local state.
- An approved specification with a wrong form of a test needs an edit, a commit, `resume --replace`, a review and an approval.
  The records of unchanged requirements stay valid.
- A new number of a requirement counts as a change of its text, so its record has to be saved again.
- `finish` can take as long as all the tests; with a short limit of the tool it runs in the background.
- A contract file changed without a complete section `Contract` does not stop `finish`: the human gets a message and the file a note.
- Text after the approval section and before `## Intent` is outside the hash, as before.
