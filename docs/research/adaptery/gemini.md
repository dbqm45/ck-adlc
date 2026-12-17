# S3: Gemini CLI 0.74.1 as a ck-adlc host — findings

Method. I read the bundled docs (`@google/gemini-cli/bundle/docs/**`) and the bundled JS (`chunk-ZQDM42FK.js` holds the CLI services, `chunk-PG6NRKGF.js` the core, `gemini-U6ZIXO3H.js` the headless entry). Then I ran the real `gemini` 0.74.1 end to end without a Google account:

- A local mock of the Gemini API (`tools/mock.py`) was reached through `GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:PORT` with `GEMINI_API_KEY=fake` and `security.auth.selectedType=gemini-api-key`. The mock logs every request and returns scripted `functionCall`s, so it can make the model call `run_shell_command`, `write_file` and `replace`.
- Headless runs used `tools/run.sh` (`-p`). Interactive runs used `tools/irun.sh` with a pty driver (`tools/pty_run.py`) that types `/ck` and captures the autocomplete list and dialogs.
- The isolated home was `HOME=GEMINI_CLI_HOME=s3/home`. The real `~/.gemini` was not touched.
- The test repos are `s3/repo1` (full adapter), `s3/repo2` (only AGENTS.md) and `s3/repo3` (repo1 plus a skill named `ck`). Raw outputs are in `s3/out/<test>/` (`requests.jsonl` = what the model received, `guard.jsonl` = what the hook received).

Labels: **TESTED** = observed with the real CLI. **FROM CODE** = read in bundled JS. **FROM DOCS** = bundled docs.

---

## 1. Custom commands

| Claim | Evidence |
|---|---|
| `.gemini/commands/ck/init.toml` becomes `/ck:init` at project scope | **TESTED** t1: `-p "/ck:init foo bar"` reached the model as `INIT PROMPT args=foo bar`. Interactive i3: autocomplete shows `ck:init  ck init`. |
| Bare `/ck` (`.gemini/commands/ck.toml`) coexists with the `ck/` directory | **TESTED** i3 autocomplete: `ck`, `ck:init`, `ck:help` all appear. t2_root: `/ck hello world` gives `ROOT CK PROMPT args=hello world`. **FROM CODE**: the name is the relative path with separators changed to `:` (`relativePath.split(path.sep)...join(":")`). The names are flat strings with no parent/child link, so `ck` and `ck:init` never collide. |
| `/ck init x` (with a space) is **not** `/ck:init` | **TESTED** t2_space: it went to `/ck` with args `init x`. **FROM CODE** `parseSlashCommand`: splits on whitespace and only descends into `subCommands`, which file commands don't have. So `ck.toml` must route subcommands from `{{args}}` itself, or tell the user to type `/ck:<x>`. |
| TOML schema: `prompt` (required), `description` (optional). No other keys | **FROM CODE** `TomlCommandDefSchema = z.object({prompt: z.string(), description: z.string().optional()})`. |
| `{{args}}`: raw outside `!{}`, shell-escaped inside. Without `{{args}}`, the typed command line is appended after two newlines | **FROM DOCS** custom-commands.md. **TESTED** `{{args}}` raw (t1), and shell-escaped inside `!{}` (t8: `echo shell-injected 'a b'`). |
| `@{file}` injects file content (processed before `!{}` and `{{args}}`) | **TESTED** t2_help: `@{AGENTS.md}` was injected as a separate text part. |
| `!{cmd}` runs a shell command **before** the prompt is sent. It needs confirmation: interactive shows a dialog; headless without `--yolo` aborts | **TESTED** t8_shell_default: `ck:status cannot be run. Blocked command: "echo shell-injected 'a b'". Reason: Blocked by policy.` (exit 1). t8_shell_yolo: the output was injected. **TESTED**: `!{}` does **not** go through BeforeTool hooks, so `ck guard` never sees it (it is not a tool call). |
| Precedence user vs project. Docs say "project command will always be used" | **TESTED, docs are wrong for 0.74.1.** With `~/.gemini/commands/ck.toml` and `<repo>/.gemini/commands/ck.toml` both present, *neither* keeps `/ck`. Autocomplete (i4) shows `user.ck` and `workspace.ck`, and headless `-p "/ck zz"` was sent to the model as the literal text `/ck zz`. **FROM CODE** `SlashCommandResolver.handleConflict`: the incoming command is renamed `workspace.ck` and `prefixExistingCommand` renames the existing one to `user.ck`. Built-ins always win. |
| Skill names become slash commands too and can steal `/ck` | **TESTED** repo3 (a skill named `ck` plus `ck.toml`): autocomplete shows `ck1  CK SKILL root.` and `workspace.ck  ck root`. **No `/ck` at all.** **FROM CODE** `SkillCommandLoader`: every enabled skill becomes `/<skill-name>` (kind `skill`), and the loader order is Builtin → Skill → MCP → File. **Rule: never name a skill `ck` or `ck-…` the same as a command.** Skills named like `ck-plan` are fine; they show as `/ck-plan` (i3). |
| Headless (`-p`) does not load skill commands | **FROM CODE** `nonInteractiveCliCommands.handleSlashCommand` uses only `BuiltinCommandLoader`, `McpPromptLoader` and `FileCommandLoader`. |
| Folder trust gates project commands | **TESTED**: folder trust is **ON by default** in 0.74.1. Untrusted headless gives exit 55: "Gemini CLI is not running in a trusted directory. To proceed, either use `--skip-trust`, set `GEMINI_CLI_TRUST_WORKSPACE=true`…". Interactive (i5_trust) shows a "Do you trust the files in this folder?" dialog listing `Commands (3): ck, help, init`, `Skills (1): ck-gem` and `Setting overrides: context`. **FROM CODE** `FileCommandLoader.getCommandDirectories`: project dir only `if (!folderTrustEnabled \|\| isTrustedFolder)`, and never when cwd == $HOME. User commands are loaded regardless. Note: docs/cli/trusted-folders.md still says the feature is "disabled by default" and that user commands are also skipped. Both statements are stale. configuration.md says `security.folderTrust.enabled` default `true`, which matches the test. |
| Reload in-session | **FROM DOCS** `/commands reload`, `/commands list`. |

## 2. Agent Skills (SKILL.md)

| Claim | Evidence |
|---|---|
| Supported and **enabled by default** (`skills.enabled` default `true`). No experimental flag | **FROM DOCS** configuration.md. **TESTED**: no settings were needed, and `gemini skills list` found the project skills. |
| Workspace dirs: `.gemini/skills/<n>/SKILL.md` **and `.agents/skills/<n>/SKILL.md`** (alias). User dirs: `~/.gemini/skills`, `~/.agents/skills` | **TESTED** repo1: `ck-plan` from `.agents/skills` and `ck-gem` from `.gemini/skills` were both listed and both injected into the system prompt `<available_skills>` (t1 request #1). |
| `.agents/skills` wins over `.gemini/skills` for the same name | **TESTED** repo2 `dup`: "Skill conflict detected: "dup" from ".agents/skills/dup/SKILL.md" is overriding the same skill from ".gemini/skills/dup/SKILL.md"". |
| Requires trusted folder | **TESTED**: untrusted gives "No skills discovered." Note: the trust dialog only lists `.gemini/skills`, not `.agents/skills` (**FROM CODE** `FolderTrustDiscoveryService.discoverSkills` scans `geminiDir/skills` only). The skills still load after trust. |
| Invocation: the model calls the `activate_skill` tool (user consent prompt). The user can also type `/<skill-name> [args]` (interactive only), which runs `activate_skill` and then sends the args as a prompt | **FROM DOCS** skills.md. **FROM CODE** `SkillCommandLoader` action `{type:"tool", toolName: ACTIVATE_SKILL_TOOL_NAME, postSubmitPrompt: args \|\| "Use the skill <name>"}`. **TESTED**: `/ck-plan` and `/ck-gem` appear in autocomplete. |
| Name handling | **FROM CODE** `loadSkillFromFile`: frontmatter `name` is required (no frontmatter means skipped, **TESTED** `nofm` was not listed), and `[:\\/<>*?"\|]` are replaced with `-`. **TESTED**: `name: ck:x` became `ck-x`. So a project skill **cannot** produce `/ck:x`. Only extension skills get a `ck:` prefix (see 5). |
| CLI mgmt | **TESTED** `gemini skills list/enable/disable/install/link/uninstall`, with `--scope user\|workspace`. |

## 3. Hooks

| Claim | Evidence |
|---|---|
| Present in 0.74.1 and **enabled by default** (`hooksConfig.enabled` default `true`) | **FROM DOCS** configuration.md. **TESTED**: hooks in project `.gemini/settings.json` fired with no extra setting. |
| Events | SessionStart, SessionEnd, BeforeAgent, AfterAgent, BeforeModel, AfterModel, BeforeToolSelection, **BeforeTool**, AfterTool, PreCompress, Notification (**FROM DOCS** hooks/index.md). |
| Config shape (project `.gemini/settings.json`; also user, system, extension `hooks/hooks.json`) | **TESTED** (repo1/.gemini/settings.json): `{"hooks":{"BeforeTool":[{"matcher":"^run_shell_command$","hooks":[{"name":"ck-guard-bash","type":"command","command":"ck guard bash","timeout":10000}]},{"matcher":"^(write_file\|replace)$","hooks":[{"name":"ck-guard-paths","type":"command","command":"ck guard paths","timeout":10000}]}]}}`. Optional fields: `sequential`, `description`. Default timeout is 60000 ms. |
| Matcher = **unanchored JS RegExp** on the tool name (`new RegExp(matcher).test(toolName)`). `""` and `"*"` match all | **FROM CODE** `HookPlanner.matchesToolName`. Anchor it (`^…$`) or `write_file` will also match future tools with that substring. |
| Tool names: shell = `run_shell_command` (args `command`, `description`, `dir_path`, `is_background`). Writes = `write_file` (`file_path`, `content`) and `replace` (`file_path`, `old_string`, `new_string`, `instruction`, `allow_multiple`). MCP tools = `mcp_<server>_<tool>` | **FROM DOCS** reference/tools.md. **TESTED**: the guard received exactly these. `gemini hooks migrate` maps Claude `Bash→run_shell_command`, `Write→write_file`, `Edit→replace`, `PreToolUse→BeforeTool` (**FROM CODE**). |
| stdin JSON | **TESTED** (out/t1/guard.jsonl): `{"session_id","transcript_path","cwd","hook_event_name":"BeforeTool","timestamp","tool_name":"run_shell_command","tool_input":{"command":"echo hello-from-shell"}}`. `file_path` arrives **as the model wrote it (relative, e.g. `ok.txt`)**, so `ck guard paths` must resolve it against `cwd`. Env vars: `GEMINI_PROJECT_DIR` (**TESTED**), `GEMINI_CWD`, `GEMINI_SESSION_ID`, `CLAUDE_PROJECT_DIR` alias (**FROM DOCS**). PATH is preserved (**TESTED**: `python3` resolved). |
| **allow** | stdout `{"decision":"allow"}`, exit 0 (**TESTED**: the write happened). Note: *allow only means "don't block"*. It does **not** auto-approve. The normal policy and confirmation still applies (**FROM CODE** scheduler: `decision = policyDecision` unless the hook said ask). |
| **deny** | stdout `{"decision":"deny","reason":"..."}`, exit 0. **TESTED**: the model got the tool error `Tool execution blocked: ck guard: denied echo DENY-me` and the turn continued. `"block"` is an alias. Alternative: **exit 2** with the reason on stderr. **TESTED**: `Tool execution blocked: blocked by exit 2: …`. Any other exit code is a non-fatal warning and the tool proceeds (fail-open!) (**FROM DOCS**). Non-JSON stdout with exit 0 also means allow, with the text shown as a systemMessage (**FROM DOCS**). |
| **ask** (undocumented but implemented) | stdout `{"decision":"ask","systemMessage":"..."}`. **FROM CODE** `DefaultHookOutput.isAskDecision()`, and in the scheduler `if (hookDecision === "ask") decision = ASK_USER` with `forcedDecision: "ask_user"`. **TESTED** interactive with `--yolo` (i1): a confirmation dialog appeared *despite YOLO*, showing "ck guard: please confirm echo ASK-me" and "Allow execution of [Shell]? 1. Allow once…". **TESTED** headless `-p --yolo` (t5_ask_yolo): **it hangs** waiting for confirmation (killed by a 90 s timeout, exit 124). `ck guard` should therefore downgrade ask to deny when not interactive (the stdin JSON has no interactivity flag, so use a `--headless` arg/env from the adapter, or check `CI`). |
| Other outputs | `continue:false` + `stopReason` (kill the agent loop). `hookSpecificOutput.tool_input` (rewrite args). `systemMessage` (show to user). |
| Trust | **TESTED/FROM CODE**: project hooks are ignored in untrusted folders ("Project hooks disabled because the folder is not trusted."). In trusted folders, new or changed project hooks produce a one-time **warning only**, "WARNING: The following project-level hooks have been detected… These hooks will be executed", and are then recorded in `~/.gemini/trusted_hooks.json` keyed by name+command (**FROM CODE** `TrustedHooksManager`). They are not blocked. The trust dialog does not list hooks (bug: **FROM CODE** discovery reads `def.command` instead of `def.hooks[].command`). |
| Headless default mode removes the shell tool entirely | **TESTED** t5_plain_default (no `--yolo`): `Tool "run_shell_command" not found`. |
| Workspace policies are not an alternative | **FROM DOCS** policy-engine.md: "The **Workspace** tier (project-level policies) is currently non-functional". Hooks are the only per-repo guard mechanism. |

## 4. Context file / AGENTS.md

| Claim | Evidence |
|---|---|
| Default reads only `GEMINI.md`, **not** AGENTS.md | **TESTED** t3_default_ctx: a repo with only AGENTS.md had no AGENTS content in the request. |
| `context.fileName` accepts a string or an array. In **project** `.gemini/settings.json` (trusted folder) it works | **TESTED** t1: `"context":{"fileName":["AGENTS.md","GEMINI.md"]}` loaded both (`--- Context from: …/AGENTS.md ---` and `…/GEMINI.md`). Footer shows "2 context files". |
| Alternative: a `GEMINI.md` shim containing `@./AGENTS.md` (memport import) | **TESTED** t3c: the AGENTS content was loaded via the import. This works even without settings, but it needs a generated file. |

## 5. Extensions

| Claim | Evidence |
|---|---|
| Extensions live **only** in `~/.gemini/extensions/<name>` (user-global). `install` copies, `link` symlinks. There is **no per-project install**. Per-project control is limited to `enable/disable --scope workspace`, which writes path-glob overrides in `~/.gemini/extensions/extension-enablement.json` (**TESTED**: `{"ck":{"overrides":["!/…/s3/*"]}}`) | **FROM DOCS** extensions/reference.md ("loads extensions from `<home>/.gemini/extensions`"). **TESTED** `extensions link`, `list`, `disable --scope workspace`, `uninstall`. Also `-e/--extensions` per invocation. |
| Extension commands are **not** auto-prefixed: `commands/ck.toml` gives `/ck` and `commands/init.toml` gives `/init`. On a name clash they become `/<ext>:<name>` (colon; docs wrongly say dot) | **TESTED** i6: `ck  [ck] ext ck root`. `init.toml` clashed with built-in `/init` and became `ck:init`. **FROM CODE** `getRenamedName`: separator `:` for extension-file/skill and `.` for user/workspace. To get `/ck:init` deterministically, use `commands/ck/init.toml`. |
| Extension **skills are always prefixed** `/<ext>:<skill>` | **TESTED** i6: `ck:ck-ext  ext skill`. **FROM CODE** `shouldAlwaysPrefix = kind===SKILL && extensionName`. (So an extension `ck` with `skills/init/SKILL.md` would give `/ck:init`.) |
| Extension hooks: `hooks/hooks.json` (same shape, supports `${extensionPath}` and `${workspacePath}`). They run in any trusted workspace where the extension is enabled | **TESTED** t9_ext_hook: the extension BeforeTool hook fired. **FROM DOCS** reference.md. |
| Extension changes need a CLI restart. Updates re-prompt for consent when hooks, skills or commands change | **FROM DOCS**. |

**Verdict on Q5:** an extension is *not* a better primary vehicle for `ck install`, which is per-repo and generated. Extensions are global, can't be committed to the repo, need a user-side install step, and their per-project scoping is only an enable/disable glob kept in the user's home. Its one advantage (automatic `ck:` prefix for skills) is not needed: project file commands already give `/ck` and `/ck:<name>`. An optional `ck` extension could later ship *global* `/ck:*` bootstrap commands (e.g. `/ck:init` before a repo is installed), but then it must not also define `/ck` or `/ck:init` that project files define, or the names get renamed.

---

## Recommended Gemini adapter layout (generated by `ck install`)

```
AGENTS.md                              # neutral instructions (source of truth)
.agents/skills/<name>/SKILL.md         # neutral skills; Gemini reads this dir natively (alias, wins over .gemini/skills)
.gemini/
  settings.json                        # context.fileName + hooks (below)
  commands/
    ck.toml                            # /ck        (router: reads {{args}}, e.g. "/ck module add x")
    ck/init.toml                       # /ck:init
    ck/module.toml                     # /ck:module
    ck/help.toml                       # /ck:help
    ck/<module>.toml                   # /ck:<module> added by modules
```

`.gemini/settings.json`:
```json
{
  "context": { "fileName": ["AGENTS.md", "GEMINI.md"] },
  "hooks": {
    "BeforeTool": [
      { "matcher": "^run_shell_command$",
        "hooks": [ { "name": "ck-guard-bash",  "type": "command", "command": "ck guard bash --host gemini",  "timeout": 10000 } ] },
      { "matcher": "^(write_file|replace)$",
        "hooks": [ { "name": "ck-guard-paths", "type": "command", "command": "ck guard paths --host gemini", "timeout": 10000 } ] }
    ]
  }
}
```

Command TOML pattern (thin pointer to neutral skill, no duplication):
```toml
description = "ck-adlc: initialise this repo"
prompt = """
Activate and follow the skill `ck-init` (.agents/skills/ck-init/SKILL.md).
User arguments: {{args}}
"""
```

Rules and caveats for the adapter:
1. **Do not name any skill `ck`** or the same as a command name. Skills become slash commands and collide: `/ck` gets renamed to `/workspace.ck`. Use `ck-init`, `ck-module`, etc. for skill names. The user-facing `/ck:*` names come only from TOML.
2. **Don't also install `~/.gemini/commands/ck.toml`** (user scope). A user+project clash renames both (`/user.ck`, `/workspace.ck`), contrary to the docs. Same for an extension that defines `ck.toml`.
3. `/ck init` ≠ `/ck:init`. Make `ck.toml` a router that dispatches on `{{args}}` (or prints help).
4. Avoid `!{}` in generated commands. It needs confirmation, aborts headless without `--yolo`, and bypasses `ck guard`. Prefer telling the model to run `ck …` via the shell tool, which is guarded.
5. `ck guard` on Gemini must: read `tool_input.command` or `tool_input.file_path` and resolve the path against `cwd`; answer `{"decision":"allow"}`, `{"decision":"deny","reason":…}` or `{"decision":"ask","systemMessage":…}` on stdout with exit 0, and print nothing else to stdout. Downgrade **ask to deny in headless runs** (ask hangs `gemini -p`). Treat its own crashes as exit 2 (fail-closed), since other non-zero codes fail open.
6. Everything requires a **trusted folder** (default ON). `ck info` should detect `~/.gemini/trustedFolders.json` and tell the user to trust the repo (or use `--skip-trust` / `GEMINI_CLI_TRUST_WORKSPACE=true` in CI). The first trusted run prints a one-time "project-level hooks detected" warning. That is expected.
7. Optionally also emit `GEMINI.md` containing `@./AGENTS.md` as a fallback if a user-level `context.fileName` overrides the project's. Not required when the settings file is honoured.
