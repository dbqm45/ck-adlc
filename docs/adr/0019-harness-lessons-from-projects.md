# ADR-0019: Harness lessons from other projects

Status: accepted, 23 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (6.3, stage 2), the specification
[2026-12-23-send-harness-lessons-to-ck-adlc.md](../ck/tasks/2026-12-23-send-harness-lessons-to-ck-adlc.md). Builds on
[ADR-0017](0017-lesson-loop.md) and refines its point 5 for sent lessons.

## Context

A lesson about the harness found in another project stayed there, so ck-adlc was not improved from everyday work. The
ck-adlc repo is public, and the key and the texts of a lesson can name paths and other details of a private project.

## Decision

1. **Only a text written for this purpose leaves a project.** `lessons.py send` prints one file with the gate, the source,
   the number of tasks, the versions, what happens and the proposed change. The subject, the dates and the texts of the local
   lesson stay. The name has a hash of the sent content only, so no path can be guessed from it. Only `module-gates` and
   `module-paths` can be named, because the name of another module is a detail too.
2. **The human decides, the check helps.** What surely tells about the project is refused: addresses, paths and names from
   the repo, the remotes, the organization's policy and the git settings. Where the program is not sure, because the name is
   also an ordinary word, it lists the word and asks the human. Names are divided at every character other than a letter or
   a digit, which is stricter than the separators in the specification. It cannot know the rest, so the human reads the exact text
   and says yes to it and to the target repo each time. `ck guard` asks once more before a `gh` command with the path of the
   lesson, whatever `safety.guards.bash` says.
3. **ck sends nothing.** The agent opens the pull request with the tools and rights of the session, with exactly the printed
   text. The target is the source of ck itself (`CK_SELF_REPO` or the default), not a value from the lesson or the project.
4. **No fork and no issue by the agent.** They would be created on the person's own account, visible to others and left
   behind. Without write access the person gets the text and sends it themselves.
5. **On by default, easy to forbid.** `gates.lessons.send` is `ask` or `deny` and can only be tightened. With a missing or
   wrong value, or a policy that could not be loaded, nothing is sent.
6. **A received lesson is the text of a stranger.** The pull request carries only the lesson, never a fix. The reader
   accepts a file only when it is exactly what the writer produces for the same values; the text of any other file is not
   shown. A test in the suite of ck-adlc checks the folder. The agent checks the claim in the code, makes its own plan and asks the
   owner. In pull request bodies the texts are in a code block, so a mention or a reference in them does nothing, and HTML
   is refused; the rule against weakening gates also applies to what a lesson asks for.
7. **A human merges** the lesson and later the fix, as in ADR-0017. The merge gate covers the folder of received lessons and
   a `gh api` write of a lesson file that does not name a branch `lesson/…` or `ck/lesson-…`.
8. **An update takes the place of the merge** (ADR-0017, point 5). For a lesson that was sent, a local merge changes nothing
   in the harness. It comes back only after repeats in two tasks made with a newer version of the module than when it was
   sent. For that the hook log keeps the version of the module.

## Consequences

- The check of project details does not know names that are not in the repo or in git (customers, people, systems), other
  forms of a name (plural, translation, a part of a word), or a description that points to the project without names. Nor
  does it know names that are only in ignored files, in other branches or in the history, such as other authors.
- A write through an MCP server is not seen by the guard or the merge gate, and neither is `curl` or another client, or a
  `gh` command without the path in its text (a script, a variable, a commit through the git data or GraphQL interface of
  GitHub). There only the instruction of the command and the protection of the main branch on the server remain.
- A fix only in the core does not change the version of the module, so the lesson waits for the next version of the module.
- A log record from a core or module without the version does not count towards the return of a sent lesson.
- `Sent` says what the agent or the person reported; ck does not check whether the pull request exists.
- `send` and `sent` need a core that knows `Sent`; with an older one they say to update ck.
