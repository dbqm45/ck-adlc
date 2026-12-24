# ADR-0018: Approval in the conversation and resuming a feature

Status: accepted, 23 Dec 2026. Basis: the specification
[2026-12-23-approve-in-chat-and-resume-a-feature.md](../ck/tasks/2026-12-23-approve-in-chat-and-resume-a-feature.md).
Changes point 4 of [ADR-0015](0015-feature-path.md) only in the place where the human gives the approval.

## Context

In a cloud session the human has no terminal on the machine, so nobody can run `paths.py approve` there. The state of a task
is in the git directory of one machine, so a new session elsewhere cannot continue it, although the path tells the human to
start one.

## Decision

1. **The human approves with a message `approve <hash>`.** The agent then runs `approve`, and the `pre-tool` hook lets it
   through only when the latest message of the human in the session record is exactly that: the full hash of the current
   spec, nothing else, newer than the review, not used before. A conflict needs `approve <hash> despite conflict`.
2. **Only a mark of the tool says who wrote a message.** Claude Code marks typed messages with `origin.kind` = `human`
   (checked on session records of 2.1.351-357 in a cloud session). Scheduled messages, messages from other sessions,
   subagents, tool results and `claude -p` do not have the mark. When it is not certain, the answer is no: a damaged
   record, or a newer message without a known author. Codex, Gemini CLI and Copilot have no such mark, so there the
   approval stays in the terminal.
3. **The app's additions do not count as text of the human.** A text block that is entirely one `<system-reminder>` is
   left out; the rest must be one block with the approval.
4. **One permission, one use.** The hook saves the hash, the message id and the session in `approval.json` next to the
   state, valid for two minutes; `approve` uses it up. Ids of used messages survive `clear`, `start` and `resume`. The
   script refuses without a permission when `CLAUDECODE` is set, so a call hidden from the hook does not count as the
   terminal.
5. **`ok` does not take back a `conflict`** for the same content.
6. **The spec file is enough to continue.** It has `Base:` in the header, and `resume` restores the task from the
   committed file. The approval does not move: the status is `reviewed` at most, and the human sends the message again
   after seeing what could not be checked. Until then the gate compares with the commit at `resume`; `finish` and the
   handoff use the base.
7. **Setting** `paths.approve.inChat` (`allow`, `deny`; `tighten`), so that an organization can keep the approval in the
   terminal.
8. **`ck guard` asks before a write to the session records** (`~/.claude/projects/**/*.jsonl`, `~/.codex/sessions/**`) and
   before their folders are removed or replaced. The agent's memory in the same folder stays writable.

## Consequences

- Like before, the gate stops a mistake and a shortcut, not an agent that deliberately evades it. It can be evaded by a
  hidden write (a script run from a file, code the guard does not recognize) to the state, to `approval.json` or to the
  session record, and by a call of the script that is hidden from the hook and removes `CLAUDECODE`.
- After `resume` the review and the base come from a file the agent can edit. A base later than the start of the task but
  earlier than the commit of the spec, or a renamed spec file, hides changes from the list. The human sees the verdict,
  the base and the changed files before the approval, and the reviewer sees the file.
- `resume` sets the comparison point of the gate again, so code committed before a repeated `resume` is only on the list
  of changed files, not blocked.
- The format of the session record belongs to Claude Code. If it changes, the message is refused and the terminal remains.
- An interruption or another message sent after the approval message means that the human sends it again. So does an
  approval sent while the agent is working: Claude Code then gives it to the agent within the turn, not as a new message.
  Notifications of background work and the summary of a shortened conversation do not count as a newer message.
- `ck guard` knows only the default folders of the session records, not the ones set with `CLAUDE_CONFIG_DIR` or
  `CODEX_HOME`, and it protects them from the first core release after 0.11.0; an older core works without this question.
- Local telemetry has the event `resume`; it is not counted as a started task.
- Note (24 Dec 2026, [ADR-0022](0022-done-means-proven.md)): the human confirms checks by hand in the same way, with the message
  `checked <hash>` and the command `checked`. A permission is for one of the two commands only.
