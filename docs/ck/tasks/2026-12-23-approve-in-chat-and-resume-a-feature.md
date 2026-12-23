# Feature: Approve in chat and resume a feature

Path: feature
Status: approved
Start: 2026-12-23T13:01:14+00:00

## Intent

### Problem

In a cloud session the human has no terminal on the machine, so nobody can run approve there; and the state of a feature task lives only in the git directory of one machine, so a new session elsewhere cannot continue it, although the path tells the human to start one.

### Outcome

The human approves a spec by one message in the conversation, which the agent cannot write for them, and a feature task continues on another machine from its committed spec file.

### Affected

- module-paths: `modules/module-paths/hooks/feature.py`, `modules/module-paths/hooks/paths.py`,
  `skills/ck-path-feature/SKILL.md`, `commands/feature.md`, `config.schema.json`, `ck-module.json`, `README.md`;
  `adlc.lock.json` (the new module version).
- Core: `src/ck/guard.py` (session records); `tests/test_security.py`, `docs/security.md`,
  `docs/architecture/diagram-feature.html` (texts about the gate).
- `tests/test_paths.py`, `docs/adr/0015-feature-path.md`, a new ADR-0018, `docs/telemetry.md`, `CHANGELOG.md`.
- Users: people who work in cloud sessions or change machines between the phases.

### Constraints

- The approval stays an act of the human: the agent, its subagents, other sessions, notifications and tool results cannot
  give it. This changes ADR-0015, point 4, only in the place where the human gives it.
- Like today, the gate stops a mistake and a shortcut, not an agent that deliberately evades it (writes the state or the
  session record with a hidden command). ADR-0018 names these limits.
- When it is not certain who wrote a message, the answer is no, and the terminal stays the way.
- Works without the network. Python standard library only; Linux, macOS, Windows.
- Implemented after the lesson loop is in the branch, because both change `adlc.lock.json` and `CHANGELOG.md`.

### Open questions

none

## Requirements

1. **Approval by a message.** The hook lets the agent run `paths.py approve` when the latest message of the human in the
   session record (`transcript`, read whole) is exactly `approve <hash>`: the full 16 characters of the hash of the current
   spec and nothing else, letter case and spaces around ignored. The message has to be newer than the saved review.
   Criterion: allowed for such a message; refused for a longer message with this line inside, a shorter hash, a hash of an
   older version, a message older than the review, and when a newer message of the human says something else.
2. **Only a message of the human counts.** A record counts only when the tool marks it as written by the human (Claude Code:
   type `user`, `origin.kind` equal to `human`, not `isMeta`, not `isSidechain`, text blocks only). Checked on session
   records of 2.1.351-357: messages typed in the app have the mark, a session started with `claude -p` does not. Criterion:
   the same text is refused from a tool result, another agent, a task notification, a side chain, a record without
   `origin` (also `claude -p`), an assistant message, and a scheduled message or one from another session (samples from
   plan step 1); a missing or damaged session record is a refusal, not an error.
3. **Tools without such a mark.** Codex, Gemini CLI and Copilot do not mark who wrote a message, so there the approval stays
   in the terminal, and the reason of the refusal says so. Criterion: a Codex record with the message is refused.
4. **One command, no way around a conflict.** The permission covers only the command `approve` by itself, not a chain. The
   script itself also refuses `approve` without a permission when it runs in the shell of an agent tool (`CLAUDECODE` in the
   environment), so a call hidden from the hook does not count as the terminal. A conflict with the domain needs the message `approve <hash> despite conflict`. `spec-review` no longer changes `conflict`
   to `ok` for the same hash. Criterion: `approve && …` is refused; quoted forms (`paths.py 'approve'`) and a script
   path in a variable are recognized as `approve`; with `CLAUDECODE` set and no permission the script refuses; with `conflict` the plain message is refused and the full one is accepted with `--despite-conflict`; a second
   review with `ok` for a conflicting hash is refused, after a change of the spec it is accepted.
5. **Honest record, one use.** The hook saves the permission with the hash and the id of the message in a file of its own next
   to the state, and `approve` uses it up. The ids of used messages stay there also after `clear`, `start` and `resume`. The
   Approval section and the state say "by the human in the conversation" with the session id. A permission is valid for two
   minutes, so an `approve` in the terminal later is recorded as the terminal. Criterion: tests of both records; the same
   message is refused a second time, also after `clear` and `resume`; an expired permission is not used.
6. **Setting.** `paths.approve.inChat` with the choices `["allow", "deny"]`, default `allow`, `tighten`: a person can only
   tighten it, and an organization can enforce `deny` for the projects. Criterion: with `deny` only the terminal works; a
   person cannot loosen the project's `deny`; a project cannot loosen the organization's.
7. **What the human sees.** `spec-review`, the end of turn and the skill show the exact message to send, ready to copy, and
   the terminal command as the other way. Refusals still say "approved by the human". Criterion: both texts contain
   `approve <hash>` with the current hash.
8. **Base in the spec file.** `start feature` writes `Base: <full commit id>` in the header of the file. Criterion: the line
   is there and does not change the hash of the spec.
9. **Resume.** `paths.py resume <spec file>` restores a feature from the committed file: path, file, title, base, and the
   review when its hash matches the current text. It refuses when another task is active (without `--replace`), the file is
   not a feature spec, is done or not committed, the base is missing from the repo (it says how to fetch the history of a
   shallow clone), is not an ancestor of HEAD or already contains the spec file. `--base` is only for a file without
   `Base:`. Criterion: a test for each case; in a second clone these fields equal the original ones.
10. **Nothing in the file opens the gate.** After `resume` the status is `reviewed` at most, because the agent can edit the
    file. `resume` prints what it restored and could not check: the verdict, the base, and the files other than task files
    changed since the base; the skill tells the agent to show this to the human next to the message to send. With an
    unchanged spec no new review is needed. Until the approval the gate compares with the commit at `resume`, so work already
    committed does not end in "Revert them"; `finish` and the handoff still use the original base. Criterion: after `resume`
    with code committed since the base the turn ends with the request for approval, and a new code change is blocked; a forged Approval section does not open the gate; a forged base later
    than the commit of the spec is refused; changes since the base are listed; `resume`, a new message and `approve` open it.
11. **Handoff and start.** The handoff file has the first message for the new session (with the step `resume`) and, separately,
    the approval message to send after it, with a note that it is an approval. `status` without a task lists the feature
    specs in `paths.dir` that are not done, with the `resume` command. Criterion: tests of both texts.
12. **Only feature.** `resume` of a quick change or a bug is refused with a reason: they have no phase boundary, and the proof
    of a repro test belongs to the machine where it ran. Criterion: a test for both.
13. **The session record is protected.** `ck guard` requires the human's consent for a write to the session records of the
    tools (`~/.claude/projects/**/*.jsonl`, `~/.codex/sessions/**`), because the approval relies on them; the agent's memory
    in the same folder stays writable. Criterion: a test for a file write and a shell write, and for a memory file.

## Unchanged

- Approval in the terminal works as today: `modules/module-paths/hooks/feature.py:281`
- Without the human's approval the agent cannot approve or write code: `modules/module-paths/hooks/feature.py:340`, `modules/module-paths/hooks/feature.py:363`
- The approval covers the hash of the content and a change invalidates it: `modules/module-paths/hooks/feature.py:65`, `modules/module-paths/hooks/feature.py:348`
- Approval needs an ok review of the same version: `modules/module-paths/hooks/feature.py:292`
- Quick changes and bugs work as today: `modules/module-paths/hooks/paths.py:316`, `modules/module-paths/hooks/paths.py:395`
- The state file stays local in the git directory: `modules/module-paths/hooks/paths.py:96`
- The mock behavior scenario of the feature path passes without a change: `scripts/behavior.py:105`
- The decisions about one gate and one spec file: `docs/adr/0015-feature-path.md`

## Plan

1. Check on a real cloud session how a scheduled message and a message from another session are marked, and keep the
   records as samples in `tests/test_paths.py`. When either has the mark of a human, stop and go back to the owner: the
   approval in the chat needs another signal. (2)
2. Reading the human's latest message and matching the line, in `modules/module-paths/hooks/feature.py`.
   Tests in `tests/test_paths.py` on small session records in the format seen in Claude Code 2.1.x and Codex. (1, 2, 3)
3. `approve_blocked`, `cmd_review` and `cmd_approve` in `feature.py`: the one-time permission, the record, the setting in
   `config.schema.json`; the session records in `src/ck/guard.py`. Tests: `tests/test_paths.py`, `tests/test_security.py`.
   (4, 5, 6, 13)
4. `Base:` in the header, `resume` and `status` in `feature.py` and `paths.py`. Tests with a second clone, also a shallow
   one: `tests/test_paths.py`. (8, 9, 10, 12)
5. Texts: `spec-review`, end of turn, handoff in `feature.py`; `SKILL.md`, `commands/feature.md`, `README.md`.
   Tests: `tests/test_paths.py`. (7, 11)
6. `docs/adr/0018-approval-in-chat-and-resume.md` with the limits (a hidden write to the state or the session
   record; the review and the base after `resume` come from an editable file), a note in `docs/adr/0015-feature-path.md`,
   `docs/security.md`, `docs/architecture/diagram-feature.html`, `docs/telemetry.md`, `CHANGELOG.md`, `ck-module.json` 0.5.0,
   `adlc.lock.json` through `ck update`. Tests: `tests/test_docs.py`, `tests/test_language.py`, all tests, lint, mock
   behavior on Claude, Codex and Gemini.

## Spec review

2026-12-23T13:04:11+00:00, verdict **ok**, hash `298acb9d0d65dae2`

Two reviews by fresh agents, both with the verdict ok. The comments are worked into the spec. The three from the second review (gate after resume, calls hidden from the hook, how scheduled messages are marked) were fixed after it and not reviewed again; the third is plan step 1 with a stop condition.

## Approval

2026-12-23T13:22:00+00:00, Claude, hash `298acb9d0d65dae2`

Approved by the project owner in the conversation. The agent only recorded it, with the owner's one-time consent, because a
cloud session has no terminal for the human; the name above comes from the git settings of that machine.

Changing the spec after approval requires a new review and approval.

