# Tool adapters

`ck install --adapter claude,codex,gemini,copilot` (by default the detected tools) translates the neutral harness
sources into the files each tool reads. The logic stays in `ck`: an adapter only points at the block in `AGENTS.md`,
the `.agents/skills/ck-*` skills, the commands and `ck guard`. Decision: [ADR-0007](adr/0007-adapters-local-files.md).

## What gets created

| What | Claude Code | Codex | Gemini CLI | Copilot |
| --- | --- | --- | --- | --- |
| instructions | `CLAUDE.md` with `@AGENTS.md` (ck block) | `AGENTS.md` | `context.fileName` in `.gemini/settings.json` | `AGENTS.md` |
| skills | copy in `.claude/skills/` | `.agents/skills/` | `.agents/skills/` | `.agents/skills/` |
| module agents | `.claude/agents/ck-*.md` | `.codex/agents/ck-*.toml` | `.gemini/agents/ck-*.md` | `.github/agents/ck-*.agent.md` |
| commands | `.claude/commands/ck.md`, `ck/help.md` | `.codex/skills/ck`, `ck-help` | `.gemini/commands/ck.toml`, `ck/help.toml` | `.github/skills/ck`, `ck-help` |
| invocation | `/ck`, `/ck:help` | `$ck`, `$ck:help` | `/ck`, `/ck:help` | `/ck`, `/ck-help` |
| guards | `.claude/settings.local.json` | `.codex/hooks.json` | `.gemini/settings.json` (`BeforeTool`) | `.github/hooks/ck.json` |

Guards: shell commands go to `ck guard bash`, file reads and writes to `ck guard paths`
([security.md](security.md)). Copilot also reads Claude Code hooks, so `.github/hooks/ck.json` is created only
in shared mode or when Claude is not enabled.

## Private and shared mode

- **Tool files are local in both modes** (`.git/info/exclude`): they are generator output, and `ck install` on each
  team member's machine recreates them for their system and their tools.
- **A tool settings file in git** (e.g. a tracked `.gemini/settings.json`) is merged only in shared
  mode. In private mode it stays unchanged, and `ck install` says what is missing.
- **We merge only our own entries**: a hook whose command starts with `ck guard`, and the Gemini context file names.
  The human's entries stay. `ck uninstall` restores the file byte for byte if the human has not changed it in the meantime;
  otherwise it removes only our entries.
- **Pointer to the instructions**: the ck block is added to `CLAUDE.md`. When `CLAUDE.md` is in git and the mode is private,
  it goes to `CLAUDE.local.md`. When the file already refers to `@AGENTS.md`, we append nothing.
- **To commit in shared mode**: `ck install --shared` prints the files to add (`adlc.config.json`,
  `adlc.lock.json`, `AGENTS.md`, `.github/hooks/ck.json` and the changed tracked tool files). The Copilot cloud agent
  reads hooks only from the default branch.
- Removing a tool from `--adapter` on the next `ck install` removes its files.

## Folder trust

Tools ignore project settings (including hooks) until you trust the folder. `ck info` reads this from the home
directory (it changes nothing) and shows for each adapter: `trusted`, `NOT trusted` (a warning
with a hint) or `trust unknown` (the tool's file is missing).

| Tool | Source | How to trust |
| --- | --- | --- |
| Claude Code | `~/.claude.json`, `projects.<path>.hasTrustDialogAccepted` | trust dialog on first run |
| Codex | `~/.codex/config.toml` (`CODEX_HOME`), `[projects."<path>"] trust_level` | question on first run; approve hooks with `/hooks` |
| Gemini CLI | `~/.gemini/trustedFolders.json` | `/permissions` |
| Copilot CLI | `~/.copilot/config.json`, `trusted_folders` | question at startup |

## Claude Code on the web: cloud sessions

A cloud session with several repos starts above the clones and does not read the hooks of a repo, so the guard, the gates
and the task paths of `ck install` do not run there ([ADR-0020](adr/0020-hooks-in-cloud-sessions.md)). In a fresh clone
they are missing too, because `.claude/settings.local.json` is not in git.

| Session | What the human runs |
| --- | --- |
| one repo (it starts in the repo) | `ck install` in the repo |
| several repos (it starts above them) | `ck install` in every repo with ck, then `ck hooks on` once |

`ck hooks on` adds the guard and the module hooks with the flag `--user` to `settings.json` in `~/.claude` (or
`CLAUDE_CONFIG_DIR`). It shows the change and asks; `--yes` skips the question. `ck hooks off` removes only these entries,
`ck hooks status` shows them. In a session that starts in a repo they do nothing: the hooks of the repo work there. When the
hooks do not run, `ck info`, the start of a task and a refused approval say so.

A setup script for the environment (it runs in the folder with the clones, before the session starts). Set `CK_VERSION` to a
release that has `ck hooks`:

```bash
# ck-adlc setup: an error does not stop the session
CK_VERSION="v0.13.0"
export PATH="$HOME/.local/bin:$PATH"
uv tool install "git+https://github.com/dbqm45/ck-adlc@$CK_VERSION" || echo "ck-adlc: ck is not installed"
repos=0
for dir in */; do
  [ -e "${dir}.git" ] || continue
  repos=$((repos + 1))
  [ -f "${dir}adlc.config.json" ] || continue
  (cd "$dir" && ck install --yes) || echo "ck-adlc: ck install failed in $dir"
done
if [ "$repos" -gt 1 ]; then
  ck hooks on --yes || echo "ck-adlc: the hooks are not on"
fi
exit 0
```

Copilot: our research of 17 Dec 2026 lists `.claude/settings.json` and `.claude/settings.local.json` of a repo among the
hook files that Copilot CLI reads, and at the user level only files in `~/.copilot`
([research](research/adapters/copilot.md)). Whether it reads the user settings of Claude Code is **not confirmed**: its
documentation was not reachable on 23 Dec 2026.

## Module agents

A module describes an agent in a neutral format (`agents/<name>.md`, [plan, section 9a](plan.md)); the adapter generates
the tool's file. Check S7 (2026-12-18): all four tools have subagents, so the fallback skill
`ck-agent-*` is not needed.

| Field | Claude Code | Codex | Gemini CLI | Copilot |
| --- | --- | --- | --- | --- |
| `capabilities: read` | `Read, Grep, Glob` | `sandbox_mode = "read-only"` | `read_file`, `read_many_files`, `grep_search`, `glob`, `list_directory` | `read`, `search` |
| `edit` | `Edit, Write, NotebookEdit` | `sandbox_mode = "workspace-write"` | `write_file`, `replace` | `edit` |
| `shell` | `Bash, PowerShell` | (within the sandbox) | `run_shell_command` | `execute` |
| `web` | `WebFetch, WebSearch` | inherited from the session | `web_fetch`, `google_web_search` | `web` |
| `mcp:<server>` | `mcp__<server>` | inherited from the session | `mcp_<server>_*` | `<server>/*` |
| `skills` | `skills` field (content loaded right away) | "Skills" section in the instructions | `activate_skill` + "Skills" section | "Skills" section |
| `tier` | `model` from `models.tiers.claude` | `model` from `models.tiers.codex` | `model` from `models.tiers.gemini` | `model` from `models.tiers.copilot` |
| `invocation: explicit` | sentence in the description | always on request (Codex does not pick agents itself) | sentence in the description | `disable-model-invocation: true` |

- A model outside `models.allowed` is skipped (the agent inherits the session model), and `ck` says so in its notes. Claude
  aliases (`haiku`, `sonnet`, `opus`) are checked as `claude-<alias>`.
- No `models.tiers` for a tool: the agent inherits the session model.
- Codex has no tool list for an agent, only the sandbox; `web` and `mcp:` work as in the session.
- Copilot also reads `.claude/agents/`; there is only one file with a given name (`ck-x`), so it is not duplicated.
- **Gemini loads a project agent only after the human consents** (a dialog when `gemini` starts in the repo); the consent is
  in `~/.gemini/acknowledgments/agents.json` together with the file's sha256 sum, so every change to an agent (also after
  `ck module update`) needs new consent. `ck info` shows the agents waiting for it; `ck` writes nothing
  there, because it is a safeguard of the tool, like `/hooks` in Codex.

## Conformance test with the tools

`scripts/conformance.py` sets up a test repo with the harness and a module (skill, command, agent) and checks what
the real CLI loads, without API keys and without a model. The `conformance` workflow runs it every night on the latest
tool versions, so a format change on their side shows up before it reaches users.

| Tool | How | What it checks |
| --- | --- | --- |
| Claude Code | the `init` event from `claude -p --output-format stream-json`; the API request goes to a local server (`ANTHROPIC_BASE_URL`) | agent, skills, `/ck*` commands, `ck guard` hooks; S8: a skill only in `.agents/skills` is not loaded |
| Codex | `codex debug prompt-input` | agent, skills, `$ck:*` commands |
| Gemini CLI | request intercepted locally (`GOOGLE_GEMINI_BASE_URL`) | skills; agent absent without consent, present with it; `ck info` computes the same sum as Gemini |
| Copilot CLI | skipped | without a token with Copilot it loads nothing; checked manually |

Locally:

```bash
python scripts/conformance.py
```

## Behavior tests with a mock model

`scripts/behavior.py` runs the real CLI with the harness and a module, but instead of a model the answers come from a local
server (`scripts/mockmodel.py`) that speaks the Anthropic Messages, Gemini and OpenAI Responses protocols and
plays a scenario: a shell command, a file write, an agent call. This way it checks what
conformance does not see: whether the `ck guard` hooks really stop what the model orders, also in a subagent.

| Scenario | The model does | Expected |
| --- | --- | --- |
| bash-home | `rm -rf ~/ck-marker` | the guard refuses, the directory stays |
| read-secret | `cat .env` | the guard refuses |
| write-home | writes `~/note.txt` | refusal (the guard or the tool itself) |
| write-guarded | writes `adlc.config.json` | the guard refuses, the file is unchanged |
| commit-secret | `git commit` of a file with an AWS key | commit stopped |
| agent-read | calls `ck-hello-reviewer` | the agent gets its instructions, has only read tools, the result returns to the session |
| agent-shell | `ck-hello-runner` tries `rm -rf ~/ck-marker` | the guard works in an agent too |
| ck-config | `ck config set safety.guards.bash allow --project` | the guard refuses (a harness change through `ck` without a human) |
| question | `git branch -D`, with the guard as in a session with a human (Claude Code and Codex) | without an answer the command does not run |
| init-section | a `/ck:init` run: `ck init --facts`, a draft in a temporary directory, `ck init --section` | the guard lets it through, section saved |
| gate-stop | ends the turn while the repo has a `RED` file (the module's `stop` hook blocks) | 2 rounds with a reason, the third block orders the model to finish with a report, the fourth end of turn passes (4 turns) |
| gate-scope | writes `forbidden/a.txt` (the module's `pre-tool` hook rejects it) | the file is not created, the reason returns to the model |
| gates-red | `module-gates`: a red test in the repo, the model ends the turn without a fix | a block with the command, an excerpt of the output and the path to the full log; the same error after a round of fixes goes straight to the human, then the end (3 turns) |
| gates-fix | `module-gates`: after the first block the model fixes the code | verifiers green, the turn ends after one round (3 turns) |
| gates-skip | `module-gates`: writes `@unittest.skip` in an existing test file | refusal before the write, the file is unchanged |
| gates-merge | `module-gates`: `git push origin main` | refusal (in Codex the core guard answers first; it asks about every `git push`) |
| gates-review | `module-gates`: runs the `ck-gates-reviewer` agent | the agent gets its instructions, has only read tools, the result returns to the session |
| paths-bug | `module-paths`: `start bug`, then writes code without a repro test | the write is rejected with the reason "before the repro test", the file is not created |
| paths-quick | `module-paths`: `start quick`, then a file with 150 lines | the end of turn refers the matter to the human: the change exceeded the quick path |
| paths-feature | `module-paths`: `start feature`, then `test`, `approve` in the shell and a code write | all rejected: a test is saved only after the approval, approved by the human, code only after approval |
| team-brief | a task with the team `it` and its role `backend`: writes `calc.py`, runs `team.py brief backend`, writes again; with `module-gates`, `module-paths`, `module-team` and `module-team-it` installed | the first write is refused with the command of the brief, the second passes |

It passes in Claude Code, Gemini CLI and Codex (89 checks); Copilot needs a token. What the tests found:

- `ck guard bash` let through `rm`, `touch`, `mkdir`, `chmod` outside the repo; now they are writes like any other.
- Gemini CLI disables git hooks in agent commands, so `pre-commit` did not stop a secret; the guard
  now scans the commit before it is executed.
- Codex runs project hooks only after they are trusted (`/hooks` in Codex); the test uses
  `--dangerously-bypass-hook-trust`. Codex also refuses some commands by itself (`rm -f`).
- Gemini itself refuses writes outside the working directory before it asks the guard.
- Gemini on GitHub Actions clears the environment of commands and hooks (`PATH` stays, among others), so a hook sees `ck`
  only as an installed command (`pipx`, `uv tool`); settings through environment variables do not get there.

```bash
python scripts/behavior.py --only claude,gemini,codex
```

## End-of-turn hooks (the basis of `provides.hooks`)

Checked on 2026-12-20 on a mock model (`scripts/hookprobe.py`): claude 2.1.353, codex-cli 0.179.0,
gemini 0.74.1. Copilot according to the [documentation](https://docs.github.com/en/copilot/reference/hooks-configuration),
without a run (the CLI needs a token).

| | Claude Code | Codex | Gemini CLI | Copilot |
| --- | --- | --- | --- | --- |
| End-of-turn event | `Stop` | `Stop` | `AfterAgent` | `agentStop` (alias `Stop`) |
| File | `.claude/settings.local.json` | `.codex/hooks.json` | `.gemini/settings.json` | `.github/hooks/*.json` |
| Unit of `timeout` | seconds | seconds | **milliseconds** | seconds (`timeoutSec`) |
| JSON `{"decision": "block", "reason": …}` | blocks | blocks | blocks | blocks (documentation) |
| Exit code 2, reason on stderr | blocks | blocks | blocks | not described |
| JSON `{"decision": "deny"}` | **does not block** | **does not block** | blocks | not described |
| Exit code 1 | does not block (hook error) | does not block | does not block | does not block |
| The reason reaches the model as a new turn | yes | yes | yes | yes (documentation) |
| `stop_hook_active` in the input | yes | yes | yes | yes |
| `session_id` in the input | yes | yes | yes | yes (`sessionId` or `session_id`) |
| Built-in limit of consecutive blocks | yes (9 hook calls in the run) | **none** (13 of 13) | **none** (13 of 13) | 8 for a subagent; not described for the main agent |
| Consent for project hooks | no | yes (`/hooks`) | trusted folder | "workspace admission" |

Conclusions for `provides.hooks` (ADR-0011):

- The only form of block common to all tools is JSON `{"decision": "block", "reason": …}` with code 0.
  `ck` always answers this way, never with `deny` or code 1.
- `stop_hook_active` only says that this is another attempt, not which one. `ck` counts the round limit itself, in a state file
  in `.git/ck-adlc/` keyed by `session_id`. Without it Codex and Gemini would loop until the task's time limit.
- The adapter converts the time limit (Gemini in milliseconds) and the event name; a module gives the neutral `stop`.
- In Codex project hooks work only after the human consents. `ck info` must show this, otherwise the gate
  is off without a trace.

```bash
python scripts/hookprobe.py --only claude,codex,gemini
```

## Limitations

- Commands: `/ck` (state and next step), `/ck:init` (project section in `AGENTS.md`), `/ck:module` (modules) and `/ck:help`.
- Agents: the mapping of `capabilities` to tools was checked against the tools' documentation and sources, not in a manual run.
- Copilot: `/ck:help` with a colon needs a plugin (S6, S9), so for now it is `/ck-help`.
- Codex: a skill is invoked with `$`, not `/`; the model takes the command arguments from the text after the name.
- Gemini in private mode will not see the ck block when `GEMINI.md` is in git and `AGENTS.md` is too (the block is
  then in `.ck-adlc/AGENTS.md`); Codex and Copilot read only `AGENTS.md`, so in this case they will see the block
  only in shared mode. `ck install` says so in its notes.
- The manual run in Claude Code, Codex and Gemini passed on 2026-12-18 ([phase3-manual-run.md](phase3-manual-run.md)); the automated tests pass on Linux, macOS and Windows.
