# S2 — Codex CLI 0.178.0: skills, commands, hooks, AGENTS.md, project config

Evidence labels:
- **TESTED** — run against the real binary (`codex-cli 0.178.0`, native musl binary at
  `cli/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex`)
  in a throwaway git repo `s2/repo`, with a temporary `CODEX_HOME=s2/home`.
  Model-dependent paths (tool calls, hooks firing) were driven by a local mock Responses API
  server (`s2/tools/mock.py`, `openai_base_url=http://127.0.0.1:PORT/v1`, `CODEX_API_KEY=dummy`).
  Prompt assembly was inspected with `codex debug prompt-input` and with the request body sent
  to the mock. Discovery was inspected through `codex app-server` JSON-RPC (`hooks/list`,
  `skills/list`, script `s2/tools/rpc.py`).
- **FROM SOURCE** — `openai/codex` checked out at tag `rust-v0.178.0` (`s2/codex-src`), file:line given.
- **FROM BINARY** — `strings` of the binary / system skills the binary unpacks into `$CODEX_HOME/skills/.system`.
- **FROM DOCS** — developers.openai.com is blocked from this session (DNS/proxy refusal), so no web
  docs were read. `docs/*.md` in the repo are only stubs that link there. The bundled
  `openai-docs` system skill reference (`codex-self-knowledge.md`) is the only "doc" text read.

Feature flags relevant here (`codex features list`, TESTED): `hooks stable true`, `plugins stable true`,
`omit_skill_descriptions stable true`, `plugin_hooks removed`, `skill_search removed`.

---

## 1. Skills

### 1.1 Where skills are loaded from (TESTED + FROM SOURCE)

Test layout: one skill each in `repo/.agents/skills`, `repo/.codex/skills`, `repo/.claude/skills`,
`repo/sub/.agents/skills`, `$CODEX_HOME/skills`, `$HOME/.agents/skills`. Prompt input when cwd=`repo/sub/deep`:

```
### Skill roots
- `r0` = .../repo/.codex/skills
- `r1` = .../home/skills                (= $CODEX_HOME/skills)
- `r2` = .../home/.agents/skills        (= $HOME/.agents/skills)
- `r3` = .../home/skills/.system
- `r4` = .../repo/.agents/skills
- `r5` = .../repo/sub/.agents/skills
### Available skills
- ck-agents: (file: r4/ck-agents/SKILL.md)
- ck-codex: (file: r0/ck-codex/SKILL.md)
- ck-sub-agents: (file: r5/ck-sub-agents/SKILL.md)
...
```

`repo/.claude/skills` is **not** loaded. Source of truth: `codex-rs/ext/skills/src/host_roots.rs`:

| Scope | Root | Code |
|---|---|---|
| repo | `<dir>/.agents/skills` for **every dir from cwd up to the project root** (root = nearest `.git` by default, `project_root_markers` configurable) | `repo_agents_skill_roots`, `candidates.push(directory.join(".agents").join("skills"))` |
| repo | `<project>/.codex/skills` (from the project config layer folder) | `ConfigLayerSource::Project => config_folder.join("skills")` |
| user | `$HOME/.agents/skills` | `home_dir.join(AGENTS_DIR_NAME).join(SKILLS_DIR_NAME)` |
| user (deprecated) | `$CODEX_HOME/skills` | comment: "Deprecated user skills location (`$CODEX_HOME/skills`), kept for backward compatibility." |
| system | `$CODEX_HOME/skills/.system` (bundled, unpacked by the binary) | `system_cache_root_dir` |
| admin | `/etc/codex/skills` (system config layer folder) | `ConfigLayerSource::System => ... SkillScope::Admin` |
| plugin | `$CODEX_HOME/plugins/cache/<marketplace>/<plugin>/<ver>/skills`, names namespaced `plugin:skill` | see section 2 |

Only ancestors of cwd are scanned (cwd=repo root did not show `sub/.agents/skills`, TESTED).

**Trust:** repo skills load **even when the project is explicitly `trust_level = "untrusted"`**
(TESTED: both `.agents/skills` and `.codex/skills` skills still listed). Skills are not trust-gated.
AGENTS.md, `.codex/config.toml`, hooks and rules are (sections 3 and 4).

### 1.2 Format (TESTED + FROM BINARY)

- `SKILL.md` with YAML frontmatter `name`, `description` (Agent Skills format). A colon in `name` is accepted:
  a repo skill with `name: ckr:init` was listed as `ckr:init` (TESTED via `skills/list` and prompt-input).
- Optional `agents/openai.yaml` next to SKILL.md (FROM BINARY, bundled `skill-creator/references/openai_yaml.md`):
  ```yaml
  interface: { display_name, short_description, icon_small, icon_large, brand_color, default_prompt }
  dependencies: { tools: [ { type: "mcp", value, description, transport, url } ] }
  policy:
    allow_implicit_invocation: true
  ```
  > `policy.allow_implicit_invocation`: When false, the skill is not injected into the model context by
  > default, but can still be invoked explicitly via `$skill`. Defaults to true.
- With `omit_skill_descriptions` on (default), the model sees only `name: (file: path)`. The description is not in
  the system prompt. The model has to open SKILL.md to learn what it does, so **names must explain themselves**.

### 1.3 Invocation (TESTED)

- **Implicit:** the list above is in the developer message, and the model can open a skill on its own.
- **Explicit:** `$skill-name` in the user message. Codex appends the full SKILL.md as an extra user item.
  Request body sent to the mock for the prompt `please $ck:init and also $ck-agents`:
  ```
  --- user please $ck:init and also $ck-agents
  --- user <skill>\n<name>ck-agents</name>\n<path>.../repo/.agents/skills/ck-agents/SKILL.md</path>\n---\nname: ck-agents ...
  --- user <skill>\n<name>ck:init</name>\n<path>.../plugins/cache/ck-local/ck/0.1.0/skills/init/SKILL.md</path> ...
  ```
  This works for a skill with `allow_implicit_invocation: false` (`ck:init` above was hidden).
- TUI: `/skills` built-in (`SlashCommand::Skills`) opens a picker. Typing `$` opens a mention popup (FROM SOURCE `tui/src/bottom_pane/chat_composer.rs` sigil `'$'`).

### 1.4 Hiding from implicit invocation (TESTED)

`.agents/skills/ckr-hidden/agents/openai.yaml` with `policy: { allow_implicit_invocation: false }` means the skill is
**absent** from the prompt's skill list, **present** in `skills/list` (`enabled: true`), and works via `$ckr-hidden`.
The bundled system skills `review-agent`, `create-statusline` and `match-settings-to-the-task` use the same mechanism.

---

## 2. Slash commands, custom prompts, plugins

### 2.1 No user-defined slash commands (FROM SOURCE)

- The TUI slash popup has only built-ins plus service-tier entries (`tui/src/bottom_pane/slash_commands.rs`:
  `Builtin(SlashCommand)` | `ServiceTier`). It does not read user, repo or plugin command files.
- Typing `/ck:init` gives: `Unrecognized command '/ck:init'. Type "/" for a list of supported commands.`
  (`chat_composer.rs:3189`, `slash_input.rs::validate_submission`). The text is not sent to the model.
- **Custom prompts (`~/.codex/prompts/*.md` → `/prompts:name`) are gone in 0.178.0**. No code reads a
  `prompts` directory (`grep 'join("prompts")'` gives nothing). The only `CustomPromptView` left is the free-text option of `/review`.
- Built-in `/init` exists ("create an AGENTS.md file"). It does not collide with `ck:init`, but `/init` will not route to ck.

### 2.2 Plugins with namespacing (TESTED)

Created a local marketplace and installed it into the temp CODEX_HOME:
```
mkt/.agents/plugins/marketplace.json  {"name":"ck-local","plugins":[{"name":"ck","source":{"source":"local","path":"./plugins/ck"}}]}
mkt/plugins/ck/.codex-plugin/plugin.json  {"name":"ck","version":"0.1.0","skills":"./skills/"}
mkt/plugins/ck/skills/{init,module,help}/SKILL.md   (init hidden via agents/openai.yaml)
$ codex plugin marketplace add <mkt>   -> "Added marketplace `ck-local`"
$ codex plugin add ck@ck-local         -> "Installed plugin root: $CODEX_HOME/plugins/cache/ck-local/ck/0.1.0"
```
User config written by the CLI:
```toml
[marketplaces.ck-local]
source_type = "local"
source = ".../mkt"
[plugins."ck@ck-local"]
enabled = true
```
Result: skills `ck:help`, `ck:module` (implicit) and `ck:init` (hidden, explicit only), all scope `user`.
`$ck:init` injects the body (1.3). So **namespacing `ck:<name>` is real**, but the invocation sigil is `$`, not `/`.

Notes:
- Plugins are installed **per user (CODEX_HOME)**, not per repo. Nothing auto-installs a plugin when a repo is opened. A repo can ship
  `.agents/plugins/marketplace.json` so the user can run `codex plugin marketplace add .` (FROM SOURCE `core-plugins/src/marketplace_add.rs`).
- Manifest fields (FROM SOURCE `plugin-materialization/src/manifest.rs`): `name, version, description, keywords, skills,
  mcpServers, apps, hooks, interface{...}`. Manifest at `.codex-plugin/plugin.json`, or `plugin.json` with the agent-plugins.org schema.
  A Claude-style `commands/` dir is migrated to skills only on the external-agent-migration path (`command_migration/plugin.rs`).
  In this test, `commands/status.md` in a normal `codex plugin add` was **not** turned into a skill.
- Plugin hooks get env `PLUGIN_ROOT`/`CLAUDE_PLUGIN_ROOT`, `PLUGIN_DATA`/`CLAUDE_PLUGIN_DATA` (FROM SOURCE `hooks/src/engine/discovery.rs:315-322`).

### 2.3 Closest equivalent to `/ck:init` per repo

A repo-local skill whose frontmatter `name` is `ck:init`, placed at `.agents/skills/ck-init/SKILL.md`. Invoke it as `$ck:init`,
or pick it from `/skills`, or by natural language for implicit ones. No plugin install is needed (TESTED with `ckr:init`).

---

## 3. Hooks

### 3.1 Supported and per-project (TESTED end-to-end)

Events (FROM SOURCE `protocol/src/hooks.rs`): `PreToolUse, PermissionRequest, PostToolUse, PreCompact, PostCompact,
SessionStart, SessionEnd, UserPromptSubmit, SubagentStart, SubagentStop, Stop, Interrupt, PreModelRequest, PostModelRequest`.

Sources per config layer (FROM SOURCE `hooks/src/engine/discovery.rs`): `<layer folder>/hooks.json` **or** a `[hooks]` table
in that layer's `config.toml` (a warning is shown if a layer has both). Layers are system `/etc/codex`, user `$CODEX_HOME`,
project `<repo>/.codex/` (plus managed `requirements.toml` and plugins). Admins can force `allow_managed_hooks_only = true` in requirements.toml.

Format (Claude Code compatible):
```json
{"hooks":{"PreToolUse":[
  {"matcher":"Bash","hooks":[{"type":"command","command":"python3 .codex/hooks/guard.py","timeout":10}]},
  {"matcher":"apply_patch|Edit|Write","hooks":[{"type":"command","command":"python3 .codex/hooks/guard.py","timeout":10}]}
]}}
```
Handler fields: `type: "command"` (`command`, `commandWindows`, `timeout`, `async`, `statusMessage`, `onFailure`,
`includeWorkspaceRoots`, `additionalContextLimit`) or `type: "mcp_tool"` (`server`, `tool`, `input`).
Matcher: empty or `*` matches all. `[A-Za-z0-9_|]` only means an exact match on `|`-alternatives. Anything else is a regex (`engine/matcher.rs`).
Tool names: shell is **`Bash`**. File edits are **`apply_patch`**, which also matches the aliases `Edit` and `Write`
(`dispatcher.rs` test `pre_tool_use_aliases_match_once_per_handler`).

End-to-end test (mock model issued four tool calls). Hook stdin payload (TESTED, from guard.log):
```
Bash        {"command": "echo ran > bash_blocked.txt"}
apply_patch {"command": "*** Begin Patch\n*** Add File: allowed.txt\n+hello\n*** End Patch\n"}
keys: cwd, hook_event_name, model, permission_mode, session_id, tool_input, tool_name, tool_use_id,
      transcript_path, turn_id (+ tool_target_is_remote for apply_patch)
```
Note: for edits `tool_input.command` is the **raw apply_patch text**, not `file_path`/`content` as in Claude Code.
The guard has to parse `*** Add File:` / `*** Update File:` / `*** Delete File:` / `*** Move to:` headers.

Blocking (TESTED, tool output the model received):
- exit code **2** plus stderr gives `"Command blocked by PreToolUse hook: ck guard: blocked bash_blocked by policy"`, and the file was not created.
- exit 0 plus stdout JSON `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"..."}}`
  gives `"Command blocked by PreToolUse hook: ck guard: protected/ is read-only"`, and the file was not created.
- Output schema (FROM SOURCE `hooks/schema/generated/pre-tool-use.command.output.schema.json`): `continue, decision(approve|block),
  reason, stopReason, suppressOutput, systemMessage, hookSpecificOutput{permissionDecision(allow|deny|ask), permissionDecisionReason,
  updatedInput, additionalContext}`.
- `ask` is in the schema but not supported (TESTED 25 Dec 2026 on 0.179.0, FROM SOURCE `hooks/src/events/pre_tool_use.rs`, test
  `unsupported_permission_decision_fails_open`): Codex reports a hook error and **runs the command**. So does an `allow` without `updatedInput`.

Hook process cwd = the session cwd (`command_runner.rs:291 command.current_dir(cwd)`), **not** the repo root. A relative script path breaks
when Codex is started in a subdirectory.

### 3.2 Two trust gates for project hooks (TESTED)

1. The project must be trusted. With no `[projects."<path>"]` entry, `hooks/list` for the repo returned `"hooks": []`.
2. **Each hook must be individually trusted**: `hooks/list` shows `"trustStatus": "untrusted"` until the user config has
   ```toml
   [hooks.state."<abs path>/.codex/hooks.json:pre_tool_use:<group>:<handler>"]
   trusted_hash = "sha256:..."
   ```
   After adding it, `trustStatus` became `"trusted"`. With the project trusted but no hash, `codex exec` **silently skipped** the hooks:
   the blocked command ran, `protected/secret.txt` was written, no guard.log, no warning. The TUI shows "N hooks need review before they can run"
   (`tui/src/bottom_pane/hooks_browser_view.rs:651`, `/hooks`). `--dangerously-bypass-hook-trust` skips gate 2.
   The hash covers the normalized hook config (event + matcher + handler), **not the script contents** (`discovery.rs hook_hash`).
   A stable command string (e.g. `ck hook pre-tool-use`) therefore stays trusted across ck upgrades. The key contains the absolute
   path, so trust is per clone/worktree.

### 3.3 Alternatives and complements (TESTED)

- **Exec policy rules** (Starlark `prefix_rule`), loaded from `<layer>/rules/*.rules`, i.e. `<repo>/.codex/rules/*.rules` (trusted project only)
  and `$CODEX_HOME/rules/default.rules` (FROM SOURCE `core/src/exec_policy.rs:61-63,769`).
  ```
  prefix_rule(pattern=["git", ["push","reset"]], decision="forbidden", justification="ck: use ck release flow",
              match=["git push origin main"], not_match=["git status"])
  $ codex execpolicy check --rules .codex/rules/ck.rules git push origin main
  {"matchedRules":[{"prefixRuleMatch":{"matchedPrefix":["git","push"],"decision":"forbidden",...}}],"decision":"forbidden"}
  ```
  End-to-end with the mock, **even with `-s danger-full-access`**: ``"`/bin/bash -lc 'git push origin main'` rejected: ck: use ck release flow"``.
  Rules see shell commands only, not apply_patch. They need no per-rule trust, only project trust.
- **Sandbox**: `-s read-only | workspace-write | danger-full-access`. In workspace-write, `.git`, `.agents`, `.codex` (and `.aws`) under the
  project root are **read-only by default** (FROM SOURCE `protocol/src/permissions.rs:1068-1071`). Consequence for ck: an agent running inside Codex
  cannot write `.agents/skills/...` or `.codex/...` (e.g. a `$ck:module add` that installs files) without an escalation approval.
- **Approval policy**: `-a on-request | never`. `PermissionRequest` hook (`behavior: allow|deny`) can auto-decide approvals.

---

## 4. AGENTS.md and project config

### 4.1 AGENTS.md (TESTED)

- Hierarchical: concatenates AGENTS.md from the project root (nearest `.git`) **down to cwd**, root first. TESTED in `repo/sub/deep`:
  `ROOT AGENTS MARKER`, `SUB AGENTS MARKER`, `SUB OVERRIDE MARKER` (rendered as `# AGENTS.md instructions for <cwd>` + `<INSTRUCTIONS>`).
- `AGENTS.override.md` in a directory **replaces** that directory's AGENTS.md (TESTED: with both in `sub/`, only the override text appeared).
- `CLAUDE.md` is not read by default. With `project_doc_fallback_filenames = ["CLAUDE.md"]` in the user config and no AGENTS.md, it was read (TESTED).
- Size limit `project_doc_max_bytes`, default 32 KiB (`core/src/config/mod.rs:286`). Global `$CODEX_HOME/AGENTS.md` is joined with
  `--- project-doc ---` (`core/src/agents_md.rs`).
- Trust: loaded for unknown (no entry) **and** trusted projects. **Skipped when the project is explicitly `untrusted`**
  (`agents_md.rs:74 if config.active_project.is_untrusted()`, TESTED).

### 4.2 Project `.codex/config.toml` (TESTED)

- Layers (FROM SOURCE `config/src/loader/mod.rs:166-176`): package → admin → `/etc/codex/config.toml` → cloud →
  `$CODEX_HOME/config.toml` → profile → `./config.toml` in cwd → `.codex/config.toml` in each parent dir → repo-root
  `.codex/config.toml` → CLI `-c`. The project ones are "(loaded but disabled when untrusted)".
- TESTED with `developer_instructions = "PROJECT CONFIG DEV MARKER"` in `repo/.codex/config.toml`. Without a trust entry the marker was **absent**.
  With
  ```toml
  [projects."/abs/path/repo"]
  trust_level = "trusted"
  ```
  in `$CODEX_HOME/config.toml` the marker was **present**, and the sandbox default became `workspace-write`.
- The disabled reason text (`loader/mod.rs:1192`): "To load project-local config, hooks, and exec policies, add <path> as a trusted project in <user config>."
  So project config, project hooks and project rules all depend on the trust decision. The TUI asks for it on first run in a folder.

---

## 5. Recommended Codex adapter layout for ck-adlc

```
AGENTS.md                              # neutral, loaded hierarchically (unknown or trusted projects)
.agents/skills/
  ck/SKILL.md                          # name: ck        - router or overview, implicit OK
  ck-init/SKILL.md                     # name: ck:init   - colon names work in repo skills
  ck-init/agents/openai.yaml           # policy.allow_implicit_invocation: false  (command-like, explicit only)
  ck-module/SKILL.md (+agents/openai.yaml)   # name: ck:module
  ck-help/SKILL.md                     # name: ck:help
  ck-<module>-<name>/SKILL.md          # name: ck:<name> from modules (later)
.codex/
  hooks.json                           # PreToolUse  Bash + apply_patch|Edit|Write -> one stable command
                                       #   "command": "ck hook pre-tool-use --runtime codex"
                                       #   (ck on PATH, or a wrapper that resolves `git rev-parse --show-toplevel`;
                                       #    cwd is the session cwd, so no relative paths)
  rules/ck.rules                       # optional: prefix_rule forbidden or prompt for hard shell guards (works even in full-access)
  config.toml                          # optional project defaults (sandbox, approval). Only active when trusted
```

Key points for the design:
1. **One skill tree serves both** Claude and Codex: `.agents/skills` is native in Codex (repo + ancestors) and needs no adapter copy.
   Do **not** put skills only in `.claude/skills`, because Codex ignores it. `.codex/skills` also works but adds nothing.
2. **`/ck:*` does not exist in Codex.** The equivalent is `$ck:init` (explicit mention, injects SKILL.md), `/skills` picker, or natural language.
   Set `allow_implicit_invocation: false` on command-like skills (init, module) so they run only on explicit invocation.
   Keep `ck` / `ck:help` implicit. With descriptions omitted from the prompt, names should be self-describing.
   `ck help` output should say "in Codex type `$ck:init`".
3. A **plugin** (`ck` → `ck:*` namespacing for free, user-scope) is an optional distribution channel. Per-repo skills already give
   `ck:*` names, so the plugin is not needed for the core. If both exist, duplicate `ck:init` names would appear, so pick one channel per install.
4. **Guard hooks** use Claude-compatible JSON (`exit 2` + stderr or `permissionDecision: deny`). The guard must parse **apply_patch text**
   for file paths (Codex), not `file_path` (Claude), so one `ck hook` entrypoint should normalize both. They run only after (a) project trust and
   (b) per-hook review in `/hooks`. Without (b), `codex exec` skips them silently. `ck info` should check both (read
   `$CODEX_HOME/config.toml` `[projects]` and `[hooks.state]`, or call `codex app-server` `hooks/list` → `trustStatus`) and print the fix.
   Keep the hook command string stable across versions so trust survives upgrades.
5. For CI/headless guarantees, add `.codex/rules/*.rules` (`forbidden`), which is enforced without per-hook trust, and only for shell commands.
6. `ck install`/`ck module add` should be run by the user (terminal), not by the agent inside the Codex sandbox, because `.agents` and `.codex` are
   read-only in workspace-write.

Artifacts: test repo `s2/repo`, mock servers `s2/tools/mock*.py`, RPC probe `s2/tools/rpc.py`, source `s2/codex-src` (tag rust-v0.178.0),
binary strings `s2/strings.txt`, prompt dumps `s2/pi1.json`, `s2/pi2.json`, `s2/req.json`.
