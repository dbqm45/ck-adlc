# S1: Claude Code adapter for ck-adlc (slash names, skills, plugin, hooks)

Claude Code 2.1.352 (`/opt/node22/bin/claude` -> native binary `/opt/claude-code/bin/claude`). Tested 2026-12-17.
Throwaway repos: `/tmp/claude-0/s/401313789594/scratchpad/s1/{A..H}`.
How tested: `claude -p ... --output-format stream-json --verbose --setting-sources project`. The `system/init` event lists `slash_commands`, `skills` and `plugins`. Interactive checks ran in tmux: trust dialog, `/` autocomplete and permission prompts. The API was reachable, so invocations really ran.
Labels: TESTED = observed with the real CLI. FROM CODE = strings in the binary or cli.js. FROM DOCS = not used here; nothing below depends on docs.

## 1. Which mechanism gives exactly `/ck`, `/ck:init`, `/ck:module`, `/ck:help`, `/ck:<module>`

### (a) `.claude/commands/` with a subdirectory: works, and it is the right one
Repo A, TESTED:
```
.claude/commands/ck.md          -> /ck
.claude/commands/ck/init.md     -> /ck:init
```
init event `slash_commands` contains `'ck', 'ck:init', 'init'`. Built-in `/init` stays separate, so there is no collision.
- It is **`/ck:init`**, not `/init (project:ck)`.
- `/ck hello world` expands with `$ARGUMENTS` = `hello world`. TESTED: "Bare ck. Args: hello world".
- Repo F, TESTED: `/ck:init --force` -> body "CK init COMMAND. Args: --force". `/ck:module add work` -> "Args: add work".
- In this version commands run through the skill machinery. The model reports "The `/ck` skill loaded", and the Skill tool lists commands as `ck:init` and so on.

### (b) `.claude/skills/<dir>/SKILL.md`
TESTED in repos A, B and G:
- **The slash name is the directory name. The frontmatter `name:` does not set it.** A dir `ck-init` with `name: ck:init` shows as `/ck-init`, and init lists `ck-init`.
- A colon in the directory name works on Linux: dir `.claude/skills/ck:colon/` -> `/ck:colon`, and it ran. `:` is not allowed in Windows file names, and git checkouts of it break on NTFS, so don't use it.
- Skills do not nest. `.claude/skills/nest/sub/SKILL.md` and `.claude/skills/ck/init/SKILL.md` were not discovered. Only `/ck` from `.claude/skills/ck/SKILL.md` was found. There is no `ck:init` namespacing via skills.
- `.claude/skills/ck/SKILL.md` -> `/ck`. Arguments go in through `$ARGUMENTS`: `/ck jak sie masz` -> "BARE CK SKILL. Args: jak sie masz".

### (c) Plugin named `ck`
Repos C and D, TESTED. Marketplace in the repo at `.ck/claude/.claude-plugin/marketplace.json`, plugin at `.ck/claude/plugins/ck/`. `claude plugin validate` reports: `skills: ck:ck`, `skills: ck:init`, `commands: ck:help`.
- Plugin skills and commands appear as `/ck:<name>`. A skill named the same as the plugin becomes **`/ck:ck`**. A plugin cannot provide a bare `/ck`. Bare `/ck` came from a project skill: autocomplete showed `/ck  ... (project)`, `/ck:ck (ck)`, `/ck:init (ck)`, `/ck:help (ck)`.
- Project `.claude/settings.json` with `extraKnownMarketplaces: {"ck-local": {"source": {"source": "directory", "path": "./.ck/claude"}}}` and `enabledPlugins: {"ck@ck-local": true}`:
  - **Headless `-p` on a fresh machine: not loaded.** Debug log: `Skipping orphaned enabledPlugins entry ck@ck-local: marketplace not registered`, `installPluginsForHeadless: no marketplaces declared`.
  - **Interactive:** the trust dialog warns "⚠ This folder adds skills or plugins and configures plugins / Trusting this folder loads .claude/settings.json". After "Yes", the marketplace is registered automatically in **global** `~/.claude/plugins/known_marketplaces.json` with an absolute path. It also added `claude-plugins-official`. After that the plugin loads in `-p` mode too, read in place from the repo directory.
  - Non-interactive registration: `claude plugin marketplace add ./.ck/claude --scope project` and `claude plugin install ck@ck-local --scope project` both work. They write an **absolute** path into `.claude/settings.json`, so it is not portable when committed. They also write global `~/.claude/plugins/known_marketplaces.json` and `installed_plugins.json` (+cache entry).
  - So the plugin route **always touches global `~/.claude/plugins`**, needs a trust/registration step per machine, and gives no bare `/ck`.
- "skills-dir" plugins: `claude plugin init X` scaffolds `~/.claude/skills/X/` with `.claude-plugin/plugin.json` (`"skills": ["./"]`). That gives bare `/X` from the root SKILL.md plus `/X:example` from `skills/example/`. TESTED at user scope. **The same layout at project scope (`.claude/skills/ck/.claude-plugin/...`) is NOT loaded as a plugin**, neither in `-p` nor interactively after trust. Only the root SKILL.md shows, as a plain project skill `/ck`. TESTED, repo E. This mode is user-scope only.

### Built-in `/init`
TESTED: built-in `init` stays in the list next to `ck:init` and the names don't conflict. A user typing `/init` still gets the built-in, so docs should say `/ck:init`.

## 2. Can bare `/ck` live alongside `/ck:init`?
Yes, TESTED for each of these:
- `.claude/commands/ck.md` + `.claude/commands/ck/*.md` (repo A)
- `.claude/skills/ck/SKILL.md` + `.claude/commands/ck/*.md` (repo F): init `['ck', 'ck-guard-explain', 'ck:help', 'ck:init', 'ck:module', 'ck:work']`
- project skill `ck` + plugin `ck` (repo C)

## 3. `disable-model-invocation: true`
- Project skills, TESTED. In repo A, asked "list skills containing ck", the model listed `ck-help, ck:colon, ck, ck:init` and **not** `ck-nomodel`. The user can still run `/ck-nomodel abc` and it receives `abc`.
- Project commands (`.claude/commands/ck/*.md`), TESTED in repo F. With the flag on `ck`, `ck:init`, `ck:module`, `ck:help`, the model sees only `ck-guard-explain` and `ck:work`, the two without the flag. Without the flag, commands can be called by the model.
- Plugin skills, TESTED in repo C. The model sees `ck:help` (plugin command) and `ck:ck`, not `ck:init` (flagged). Plugin skills show as `<plugin>:<dir>`.
- FROM CODE: cli.js parses the `disable-model-invocation` frontmatter for both skills and commands.
- Note: in `init.skills` the flagged commands still appear. The model-facing list is what matters.

## 4. Hooks for `ck guard`
TESTED in repo H, headless and interactive. Config in `.claude/settings.json`, which is committed:
```json
{"hooks":{"PreToolUse":[
  {"matcher":"Bash","hooks":[{"type":"command","command":"python3 \"$CLAUDE_PROJECT_DIR\"/.ck/bin/guard.py bash","timeout":10}]},
  {"matcher":"Write|Edit|MultiEdit|NotebookEdit","hooks":[{"type":"command","command":"python3 \"$CLAUDE_PROJECT_DIR\"/.ck/bin/guard.py write"}]}
]}}
```
- `.claude/settings.local.json` with the same content also works (`--setting-sources local`, deny observed). Here it is git-ignored through the global git ignore `**/.claude/settings.local.json`. Use it for per-developer overrides only.
- Hooks in project settings load only after the folder is trusted. The trust dialog names `.claude/settings.json`.
- `$CLAUDE_PROJECT_DIR` is set in the hook environment (= repo root).
- Hook **stdin**:
  ```json
  {"session_id":"…","transcript_path":"~/.claude/projects/…/<id>.jsonl","cwd":"<repo>","prompt_id":"…",
   "permission_mode":"default","effort":{"level":"medium"},"model":"claude-opus-5-5",
   "context_window":{"context_window_size":1000000},"hook_event_name":"PreToolUse",
   "tool_name":"Bash","tool_input":{"command":"echo DENYME","description":"Print DENYME"},
   "tool_use_id":"toolu_…"}
  ```
  For Write: `tool_input = {"file_path": "/abs/path", "content": "..."}`.
- Hook **stdout** (exit 0):
  `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny|ask|allow","permissionDecisionReason":"..."}}`
  - `deny`: the tool does not run. The model gets `tool_result is_error: "PreToolUse:Bash hook error: ck guard: blocked by policy G-1"`, and the `result.permission_denials` list includes the call.
  - `ask`, interactive: a permission dialog shows "Hook PreToolUse:Bash requires confirmation for this command: ck guard: needs confirmation [settings]  Do you want to proceed? 1. Yes 2. No". In headless `-p` there is nobody to answer, so it acts as deny: tool_result "ck guard: needs confirmation" with is_error.
  - `allow`: runs without the normal permission prompt. Interactive `touch ALLOWME.txt` in manual mode ran with no prompt.
  - No output, exit 0: normal permission flow.
  - Exit 2 + stderr: blocks. tool_result "PreToolUse:Bash hook error: [command hook 1]: ck guard: exit2 block". Use the JSON form for clearer messages.
- Stream-json emits `system/hook_started` and `system/hook_response` events (with stdout, stderr, exit_code, outcome). These are useful for `ck` tests.

## Recommended adapter layout (generated by `ck install`, project scope only, nothing in ~/.claude)
```
.claude/
  skills/
    ck/SKILL.md               # /ck  [text] (plain harness chat; disable-model-invocation: true; uses $ARGUMENTS)
    ck-<skill>/SKILL.md       # harness skills ck-*, model-invocable (no colon in dir names)
  commands/
    ck/init.md                # /ck:init    (disable-model-invocation: true)
    ck/module.md              # /ck:module  (disable-model-invocation: true)
    ck/help.md                # /ck:help    (disable-model-invocation: true)
    ck/<module>.md            # /ck:work ... added by `ck module add` (flag true unless the model should call it)
  settings.json               # hooks.PreToolUse -> "$CLAUDE_PROJECT_DIR"/.ck/... guard (merge, don't overwrite)
.ck/                          # harness runtime (guard script etc.)
```
Alternative for bare `/ck`: `.claude/commands/ck.md`, which also TESTED fine. A skill dir is preferred because it can hold supporting files. Keep the body of each command file thin: a pointer such as "run `ck …` / read `.ck/...`" keeps the model-agnostic logic out of Claude-specific files.
Rejected: a plugin, because it needs a trust/registration step per machine, writes global `~/.claude/plugins`, `marketplace add` writes absolute paths, and it cannot give bare `/ck`. Colon directory names are rejected as not portable to Windows. Nested skills are rejected because they are not discovered.
Caveat: the first interactive start in the repo shows Claude Code's trust dialog. It does for any project `.claude/` content, and hooks only work after the user accepts it.

## Cleanup
`~/.claude/plugins` was restored from the backup taken before the tests. The trust entries for the test repos were removed from `~/.claude.json` (only keys under this scratch dir). Test transcripts in `~/.claude/projects` were deleted. The temporary `~/.claude/skills/cktmpprobe` was deleted. No tmux sessions are left running.
