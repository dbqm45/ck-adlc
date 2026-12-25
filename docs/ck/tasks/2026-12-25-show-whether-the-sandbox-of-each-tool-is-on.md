# Feature: Show whether the sandbox of each tool is on

Path: feature
Status: done
Format: 2
Base: c6cd1f37dadeca3e84c6c057562b7f807f8ab03f
Start: 2026-12-25T13:57:28+00:00

## Intent

### Problem

The guard of ck reads only the text of a command. A script it cannot see through is stopped only by the sandbox of the tool, which is off by default in Claude Code, Gemini CLI and Copilot CLI, and nothing in ck says so.

### Outcome

`ck info` shows for each installed tool whether its sandbox is on in the settings, off or unknown, and which file says so. `ck install` says how to turn it on. ck changes no setting of a tool for it.

### Affected

- A new `src/ck/sandbox.py`; `src/ck/info.py` (line and `--json`); `src/ck/cli.py` (end of `ck install`).
- A new `tests/test_sandbox.py`; `tests/helpers.py` (clears the variables of the tools).
- `docs/security.md`, `docs/installation.md`, `CHANGELOG.md`, `docs/plan-dzialania.md`.
- Users: everybody who runs `ck info` or `ck install`.

### Consumers

- Readers of `ck info --json`: `modules/module-gates/hooks/scope.py` and `modules/module-paths/hooks/proof.py` (`package`), `modules/module-paths/hooks/paths.py` (`hooksOff`),
  `scripts/conformance.py` (`geminiAgentsPending`). The field `sandbox` is new, no field changes.
- Readers of the text: `scripts/pilot.py` looks in `ck info` for lines that start with `✗`, and in `ck install` for the words "conflict" and "collision", so the new lines have none of these.
- `.github/workflows/ci.yml` uses the exit code. `tests/test_hardening.py` reads `ck install --json`.
- People and agents that read the text of both commands.

### Constraints

Standard library, Python 3.10, Linux, macOS and Windows. Only reading, no network, no run of a tool. Of the settings only the state and the file are printed, never other values. The exit code stays. The settings of a tool and its sandbox are switched by the human.

### Terms

- **Sandbox**: the isolation by the operating system or a container in which the tool runs commands, not `ck guard`.
- **On in the settings**: a file or a variable asks for it, or it is the default of the tool. ck does not see whether it really started.
- **Off in the settings**: a file or a variable turns it off, or nothing that ck can read turns it on and the default of the tool is off.
- **Unknown**: ck cannot say, and the reason says why.
- **Project file**: a settings file of a tool in the repo.

### Open questions

none

## Requirements

1. **The state of each installed tool.** A new `src/ck/sandbox.py` gives for a tool `on`, `off` or `unknown`, the source (a file, a variable, or
   `default`) and a short reason. Common rules:
   - The places are read in the order of the tool, and the first one that says something decides. A missing file or key says nothing.
   - A file that exists but cannot be read or parsed, or a value of another type or an unknown one, gives `unknown` when nothing before it has decided.
   - A project file that says something decides only in a repo that the tool trusts (`tools.trust`). Otherwise the result is `unknown`, with the trust as the reason: never `on`. With `GEMINI_CLI_HOME` the trust of Gemini CLI is not known, because `tools.trust` does not follow this variable.
   - The home directory comes from `tools.tool_home()`; `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `GEMINI_CLI_HOME` and `COPILOT_HOME` move the settings as in the tool.

   The tools:
   - **Claude Code**, the key `sandbox.enabled`: the managed file of the system with its `managed-settings.d/*.json` (the last one in the alphabet that has the key
     wins; a damaged one among them gives `unknown`), then `.claude/settings.local.json`, `.claude/settings.json` and the `settings.json` of the user. Nothing: `off`, default.
   - **Gemini CLI**, the variable `GEMINI_SANDBOX`, then the key `tools.sandbox` in the system file, `.gemini/settings.json` and the `settings.json` of the user. `true` and the
     documented names (`docker`, `podman`, `sandbox-exec`, `runsc`, `lxc`) are `on`, `false` is `off`, an empty variable says nothing, everything else is `unknown`. Nothing: `off`, default.
   - **Codex**, the key `sandbox_mode` in `.codex/config.toml`, the `config.toml` of the user and `/etc/codex/config.toml`: `read-only` and `workspace-write` are `on`,
     `danger-full-access` is `off`. A `profile` or `default_permissions` in any of these files gives `unknown`, also beside `sandbox_mode`, because it can
     change the mode. Nothing in a trusted repo on Linux or WSL: `on`, default (tested on Linux, `docs/research/adapters/codex.md`). Nothing elsewhere: `unknown`.
   - **Copilot CLI**, the key `sandbox.enabled` in the `settings.json` of the user; a project file does not count. Nothing: `off`, default.

   Acceptance: for each tool each value in each place, two places that disagree, nothing at all, a damaged file and a wrong type; a project file in a trusted, an untrusted
   repo and in one of unknown trust, and with `GEMINI_CLI_HOME`; the paths of the managed files on Linux, macOS and Windows; each variable that moves the settings.
   Test: `tests/test_sandbox.py`
2. **On in the settings, but it cannot start here.** When the state of Claude Code is `on`, `ck info` checks what can be checked without starting anything: Windows
   outside WSL has no such sandbox; on Linux and WSL the programs `bwrap` and `socat` have to be in `PATH`. A missing one is a warning (`⚠`, exit code as before) that names
   it and the consequence: Claude Code then runs commands without a sandbox, or, when the first place in the same order that has `sandbox.failIfUnavailable` says `true`, does not start. When this key
   cannot be read or stands in a project file of a repo that is not trusted, the warning names both. The other tools have no such check, because ck knows no documented rule for them.
   Acceptance: Windows; Linux without `bwrap`, without `socat` and with both; WSL; macOS; `failIfUnavailable` true, in another file than `enabled`, and in a damaged file; no warning for `off` and `unknown`.
   Test: `tests/test_sandbox.py`
3. **`ck info` shows it.** In a repo with ck one line `sandbox:` for the installed tools, for example
   `sandbox:  claude on in the settings (~/.claude/settings.json), codex unknown (the repo is not trusted), copilot off in the settings (default)`. When a state is `on`, the line ends with
   `; ck does not see whether it started`. `off` and `unknown` are no warnings. `--json` has the list `sandbox` with `adapter`, `state`, `source`, `reason` and `warning` (the text of
   requirement 2 or empty). No other value from the files of the tools is printed.
   Acceptance: the text and `--json` with several tools; without ck in the repo no line and no field; the exit code and `problems` stay as before; a secret
   next to the key in a settings file and in a damaged one is nowhere in the output.
   Test: `tests/test_sandbox.py`
4. **`ck install` says how to turn it on.** When the installation was written, also with files left unchanged, there is one line for each chosen tool whose state is not `on`. `off` by default: what the human does,
   Claude Code `/sandbox` (Linux and WSL2 need bubblewrap and socat, on Windows only in WSL2), Gemini CLI `"tools": {"sandbox": true}` in the user's `settings.json`, Copilot CLI `/sandbox enable`.
   `off` in a file or a variable: that this place turns it off and has to change first. `unknown`: the reason, and for Codex, only when nothing is set, `sandbox_mode = "workspace-write"` in the user's `config.toml`. Then one
   full link to the section in `docs/security.md` on GitHub. In `--json` the list `sandbox` of requirement 3. Not with `--dry-run`, not in `ck update`.
   Acceptance: a tool that is `off` by default, `off` in a file and in a variable, `on`, and `unknown`; no line and no link when all are `on`; `--json` stays one object; `--dry-run`; the files of the tools in the
   home directory are the same before and after, and no file in the repo gets a key `sandbox`; the section of the link exists and its table has a row for each tool.
   Test: `tests/test_sandbox.py`
5. **The documentation says what it means.** `docs/security.md` gets a section with: what the sandbox stops and the guard does not; a table for each tool (how to turn it
   on, the default, where it works, what stays outside, for Claude Code the file tools, hooks and MCP servers); the side effects (network, `git push`, installing packages); links to the official documentation. What was read only
   through a search is marked so. The limits of `ck info`: flags of the command line, settings from a server, MDM or the Windows registry, layers of Codex from the cloud, from parent folders and
   from an administrator, a `.env`, the system defaults and a moved system file of Gemini CLI, WSL1, which ck does not tell from WSL2.
   Acceptance: a test finds the section and a row for each tool (part of requirement 4); a human reads whether it is right and clear.
   Test: `manual, the human reads the section on the sandbox in docs/security.md`

## Unchanged

- The trust of the tools and its warnings: `src/ck/adapters.py:622`, `src/ck/info.py:125`.
- The exit code of `ck info` depends only on `problems`: `src/ck/cli.py:273`.
- `ck install` writes the same files as before and never one in the home directory of a tool: `src/ck/cli.py:97`.
- The warning about hooks that do not run and its field `hooksOff`: `src/ck/userhooks.py:407`.
- What the guard asks about and refuses: `docs/security.md#2-tool-hook-guards`.

## Plan

1. `src/ck/sandbox.py` with the four readers and `tests/test_sandbox.py` (requirement 1). The paths of the managed and system files are in one table for each system, so that a test
   can point them to a temporary folder; the tests run in one process, and `tests/helpers.py` clears the variables of the tools, so the settings of the computer do not reach them.
2. The check of Windows, `bwrap` and `socat` (requirement 2).
3. `src/ck/info.py`: the field and the line (requirement 3).
4. `src/ck/cli.py`: the lines after `ck install` (requirement 4).
5. `docs/security.md` (new section and a link from "A script run from a file"), a sentence in `docs/installation.md`, `CHANGELOG.md`, the item in `docs/plan-dzialania.md`
   (requirement 5). No ADR: ck decides nothing about the sandbox, it only reads.

## Spec review

2026-12-25T14:00:53+00:00, verdict **ok**, hash `1f0fba6cabe76a42`

Three rounds, the first one ended with a conflict (a project file in a repo that is not trusted could give a false on). For the implementation: a test for failIfUnavailable in a project file of a repo that is not trusted.

## Approval

2026-12-25T14:48:11+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `1f0fba6cabe76a42`

Changing the spec after approval requires a new review and approval.

## Old tests

```json
{"files": ["tests/helpers.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"requirement": 1, "text": "529006a5e7d301aa", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.StateTest test_sandbox.ManagedPathsTest", "expect": "ck does not know the state of the sandbox", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T14:53:36+00:00", "break": {"patch": "--- a/src/ck/sandbox.py\n+++ b/src/ck/sandbox.py\n@@ -112,7 +112,7 @@\n         if p.value is DAMAGED:\n             return State(adapter, \"unknown\", p.source, f\"{p.source} cannot be read or parsed\")\n         trust = _trust(root, adapter) if p.project else \"trusted\"\n-        if trust != \"trusted\":\n+        if trust == \"unknown\":\n             return State(adapter, \"unknown\", p.source, \"the repo is not trusted\" if trust == \"untrusted\"\n                          else \"ck does not know whether the repo is trusted\")\n         state = words.get(p.value) if isinstance(p.value, (bool, str)) else None\n", "expect": "('on', '.claude/settings.local.json') != ('unknown', '.claude/settings.local.json')", "at": "2026-12-25T14:53:39+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "a897c9e895c622cc89b43228fc2e060a537c281c", "at": "2026-12-25T15:14:13+00:00"}}
{"requirement": 2, "text": "60ce59109e870e1d", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.StartTest", "expect": "ck does not know the state of the sandbox", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T14:53:36+00:00", "break": {"patch": "--- a/src/ck/sandbox.py\n+++ b/src/ck/sandbox.py\n@@ -160,7 +160,7 @@\n     if sysinfo.os == \"windows\":\n         why, fix = \"it does not work on Windows outside WSL2\", \"run Claude Code in WSL2\"\n     elif sysinfo.os == \"linux\":\n-        lacking = [p for p in (\"bwrap\", \"socat\") if not shutil.which(p)]\n+        lacking = [p for p in (\"bwrap\",) if not shutil.which(p)]\n         if not lacking:\n             return \"\"\n         why = f\"{' and '.join(lacking)} {'is' if len(lacking) == 1 else 'are'} not in PATH\"\n", "expect": "no warning about the missing program", "at": "2026-12-25T14:53:44+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "a897c9e895c622cc89b43228fc2e060a537c281c", "at": "2026-12-25T15:14:13+00:00"}}
{"requirement": 3, "text": "14565da59aad741f", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.InfoTest", "expect": "ck does not know the state of the sandbox", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T14:53:37+00:00", "break": {"patch": "--- a/src/ck/info.py\n+++ b/src/ck/info.py\n@@ -264,7 +264,7 @@\n         trust = data.get(\"trust\") or {}\n         out.append(\"adapters: \" + (\", \".join(f\"{a} ({words[trust[a]]})\" if a in trust else a\n                                              for a in data.get(\"adapters\") or []) or \"-\"))\n-        if data.get(\"sandbox\"):\n+        if data.get(\"sandbox\") and data[\"problems\"]:\n             out.append(sandbox.line(data[\"sandbox\"]))\n         f = data.get(\"files\") or {}\n         out.append(f\"files:    {f.get('total', 0)}, changed by hand {len(f.get('modified', []))}, \"\n", "expect": "no line about the sandbox in ck info", "at": "2026-12-25T14:53:47+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "a897c9e895c622cc89b43228fc2e060a537c281c", "at": "2026-12-25T15:14:13+00:00"}}
{"requirement": 4, "text": "fa14321f2f1c968b", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.InstallTest", "expect": "ck does not know the state of the sandbox", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-25T14:53:38+00:00", "break": {"patch": "--- a/src/ck/sandbox.py\n+++ b/src/ck/sandbox.py\n@@ -226,7 +226,7 @@\n     \"\"\"For `ck install`: what the human does for each tool whose sandbox is not on, and a link to the docs.\"\"\"\n     out = []\n     for s in found:\n-        if s.state == \"on\":\n+        if s.state != \"unknown\":\n             continue\n         if s.state == \"unknown\":\n             text = f\"unknown ({s.reason})\"\n", "expect": "ck install does not say how to turn the sandbox on", "at": "2026-12-25T14:53:51+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "a897c9e895c622cc89b43228fc2e060a537c281c", "at": "2026-12-25T15:14:13+00:00"}}
{"requirement": 5, "manual": "the human reads the section on the sandbox in docs/security.md", "result": {"tree": "a897c9e895c622cc89b43228fc2e060a537c281c", "at": "2026-12-25T15:14:13+00:00"}}
```

## Checked by hand

2026-12-25T16:50:12+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `a4da61912a8fc96c`

Requirements: 5

## Report

```text
Report of the harness: Show whether the sandbox of each tool is on
Path: feature. Status: `done`. Proof from 2026-12-25T15:20:46+00:00.

What was checked:
- requirement 1: **The state of each installed tool.** A new `src/ck/sandbox.py` gives for a tool `on`, `off` or `unknown`, the source (a…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.StateTest test_sandbox.ManagedPathsTest
  on the old version: fails with the expected message `ck does not know the state of the sandbox` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `('on', '.claude/settings.local.json') != ('unknown', '.claude/settings.local.json')` (exit code 1)
- requirement 2: **On in the settings, but it cannot start here.** When the state of Claude Code is `on`, `ck info` checks what can be ch…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.StartTest
  on the old version: fails with the expected message `ck does not know the state of the sandbox` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `no warning about the missing program` (exit code 1)
- requirement 3: **`ck info` shows it.** In a repo with ck one line `sandbox:` for the installed tools, for example
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.InfoTest
  on the old version: fails with the expected message `ck does not know the state of the sandbox` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `no line about the sandbox in ck info` (exit code 1)
- requirement 4: **`ck install` says how to turn it on.** When the installation was written, also with files left unchanged, there is one…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_sandbox.InstallTest
  on the old version: fails with the expected message `ck does not know the state of the sandbox` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `ck install does not say how to turn the sandbox on` (exit code 1)
- requirement 5: **The documentation says what it means.** `docs/security.md` gets a section with: what the sandbox stops and the guard d…
  no command: it is checked by hand
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- for the review: Changed old tests whose old content still passes: the change was not needed, or the test got weaker:
  - tests/helpers.py (2 removed lines)
- requirement 5 is checked by hand (the human reads the section on the sandbox in docs/security.md): confirmed by the human in the conversation, 2026-12-25T16:50:12+00:00

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
