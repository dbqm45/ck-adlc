# S6: GitHub Copilot as a ck-adlc adapter target (findings)

Date: 2026-12-17. Copilot CLI tested: `@github/copilot` **1.0.128** (npm package is a loader, the native binary is in `@github/copilot-linux-x64`; the JS bundle, help text and SDK types are extracted to `$XDG_CACHE_HOME/copilot/pkg/linux-x64/1.0.128/`).
Everything ran in a throwaway HOME/COPILOT_HOME/XDG under `/tmp/claude-0/s/401313789594/scratchpad/s6/` (the real `~/.copilot` was not touched). Without authentication, nothing can be run through the model (`copilot -p` fails with "No authentication information found"). So **hook execution at runtime and typing `/ck:init` in a live session were NOT tested.** Discovery (`instruction list`, `skill list`, `plugin list`, marketplace/install) works without auth and was tested.

Markers: **TESTED** (run here), **FROM CODE** (CLI help text, SDK `.d.ts`, `changelog.json` and bundled plugins in package 1.0.128), **FROM DOCS** (docs.github.com via WebFetch, plus VS Code docs from a `microsoft/vscode-docs` clone, commit 0f8c834 from 2026-12-17; code.visualstudio.com does not resolve in this session's network).

Key VS Code context (FROM DOCS, vscode-docs `docs/agent-customization/hooks.md`): VS Code now has a "Session Target" (harness): **Copilot** (the shared runtime of VS Code + Copilot app + Copilot CLI, with the same formats), Claude, Codex, and **Local** (the old agent mode, *deprecated, to be removed by February 2027*). In practice, surfaces A and B (in Copilot mode) have one implementation.
> "VS Code, the GitHub Copilot app, and Copilot CLI share this harness and its hook format."

---

## 1. Instructions

| File | CLI (A) | VS Code, Copilot harness (B) | Cloud agent (C) |
|---|---|---|---|
| `AGENTS.md` root | TESTED: loaded | FROM DOCS: yes | FROM DOCS: yes |
| nested `AGENTS.md` | TESTED: loaded only when cwd = that dir ("Working directory instructions"); from root `sub/pkg/AGENTS.md` is **not** listed. FROM DOCS: "Discovers AGENTS.md at the repository root, working directory, intermediate directories, and along paths to files it works with" (so lazy loading by file path is possible, not visible in `instruction list`) | as A | FROM DOCS: not stated explicitly |
| `.github/copilot-instructions.md` | TESTED | FROM DOCS | FROM DOCS |
| `.github/instructions/**/*.instructions.md` + `applyTo` | TESTED (`applyTo` parsed to `["**/*.py"]`) | FROM DOCS | FROM DOCS |
| `CLAUDE.md`, `.claude/CLAUDE.md`, `.claude/rules/**/*.md` | TESTED (CLAUDE.md); FROM CODE (rest) | FROM DOCS | FROM DOCS ("AGENTS.md, CLAUDE.md or GEMINI.md") |
| `GEMINI.md` | TESTED | ? | FROM DOCS |

TESTED, `copilot instruction list --json` in the test repo: `repo-copilot`, `model-agents-md`, `model-claude-md`, `model-gemini-md`, `vscode-instructions/.github/instructions/py.instructions.md` all have `defaultDisabled: false`. **All of them load at once**, so there is no "AGENTS.md OR CLAUDE.md" fallback.
Precedence, FROM DOCS (vscode-docs custom-instructions-reference.md): "Copilot combines applicable user and repository instructions without a general precedence order between instruction files." Toggles: `--no-custom-instructions`, `/instructions` (FROM CODE).
**Consequence for ck:** if the repo has AGENTS.md + CLAUDE.md with the same content, Copilot loads it **twice**. CLAUDE.md should be a short pointer ("see AGENTS.md") or `@AGENTS.md`, not a copy.

## 2. Skills (Agent Skills, SKILL.md)

TESTED (`copilot skill list`): project skills from `.github/skills/`, `.agents/skills/`, `.claude/skills/` (plus `.claude/commands/*.md` as skills/commands) are all loaded, enabled by default.
FROM CODE (`copilot help skills`):
> "Project .github/skills/, .agents/skills/ or .claude/skills/, in the current folder and each parent up to the repository root. Personal ~/.copilot/skills/ … and ~/.agents/skills/"
> "When two skills share a name, the first one found wins. … every .github/skills/ folder is searched before .agents/skills/, and those before .claude/skills/"
> "Every skill is also a slash command, /<name>" … "The text replaces $ARGUMENTS … $0, $1" … "disable-model-invocation: true … user-invocable: false"

Cloud agent, FROM DOCS (docs.github.com/en/copilot/concepts/agents/about-agent-skills): supported ("Copilot cloud agent and Copilot code review on GitHub.com"), same directories `.github/skills`, `.claude/skills`, `.agents/skills`. Invocation is automatic by description (no slash commands in an issue/PR).
VS Code, FROM DOCS (agent-skills-reference.md): the Copilot harness lists `.github/skills/` as the "supported" location ("not every directory it recognizes"); because the runtime is shared with the CLI, `.agents/skills` works too (TESTED in the CLI).

**Name rules**, FROM DOCS (vscode agent-skills-reference.md): "Only lowercase letters, numbers, and hyphens … Do not use slashes, colons, dots, or namespace prefixes. Must match the parent directory name … Names with invalid characters cause the skill to silently fail to load." and "When a skill is distributed through a plugin, the plugin name is automatically used as a command prefix (for example, /my-plugin:test-runner)".
TESTED, a counter-example: CLI 1.0.128 **listed** a repo skill `name: ck:colon` (in directory `ckcolon`). That is undocumented and contradicts the docs, so **do not rely on it**.

## 3. Slash commands / prompt files / agents / plugins

- **Prompt files `.github/prompts/*.prompt.md`**: FROM CODE: "Copilot does not read VS Code prompt files (.github/prompts/*.prompt.md); to reuse one, move its text into a skill." FROM DOCS (vscode prompt-files.md): "Prompt files run only in Local harness sessions … The Local harness is deprecated and will be removed by February 2027." **Do not generate them.**
- **`.claude/commands/*.md`**: FROM CODE + TESTED: read by the CLI as `/name` (`cc` appeared in `skill list`).
- **Custom agents** `.github/agents/<name>.agent.md` (also `.claude/agents/`): FROM CODE (`copilot help agents`). These are personas (`/agent <name>`, `--agent`), not commands. Not needed for `/ck:*`.
- **Plugins with namespacing, the way to get `/ck:init`**. FROM CODE (`copilot help skills`):
  > "Run a plugin skill as /<plugin>:<skill> (just /<plugin> when the skill has the plugin's name)."
  Proof in the code: the built-in `browser-use` plugin has `skills/doctor|activate|deactivate` and its postInstallMessage says "`/browser-use:doctor` … `/browser-use:activate`".
  TESTED: a plugin named `ck` with skills `ck`, `init`, `module`, `help` loads (`--plugin-dir`, a local marketplace, and a repo overlay), and `skill list` shows them as "Plugin skills". So the commands are **`/ck`, `/ck:init`, `/ck:module`, `/ck:help`**, exactly as in the target design (the slash invocation itself was not typed, because no auth). A colon in `name` is NOT allowed; the colon comes only from the plugin prefix. A plugin's `name` is kebab-case (FROM DOCS cli-plugin-reference).
- **Plugin manifest** (FROM DOCS cli-plugin-reference + FROM CODE): `plugin.json` (Agent Plugins 1.0 with `$schema`) or legacy `.plugin/plugin.json`, `plugin.json`, `.github/plugin/plugin.json`, `.claude-plugin/plugin.json` (in that order). Fields: `skills`, `agents`, `hooks` (path or inline), `commands`, `mcpServers`.
- **Sharing a plugin per repo, without a user install** — TESTED, the key result:
  `.github/copilot/settings.json`:
  ```json
  {"extraKnownMarketplaces":{"ck-local":{"source":{"source":"directory","path":"."}}},
   "enabledPlugins":{"ck@ck-local":true}}
  ```
  plus `.github/plugin/marketplace.json` → `{"name":"ck-local","plugins":[{"name":"ck","source":"./.ck/adapters/copilot/ck"}]}`.
  Result after trusting the folder: `Live Plugins (loaded from a local marketplace directory, never copied): ck@ck-local (v0.1.0) (enabled) from <repo>`, plus 4 plugin skills. Before trusting: "No plugins installed." FROM CODE (`help config`): "In a repository's .github/copilot/settings.json it shares plugins with everyone on the project: when they trust the folder, the plugins are installed if missing and turned on in that repository, not in their other projects."
  TESTED, a variant **in Claude format**: `.claude/settings.json` (same keys) + `.claude-plugin/marketplace.json` + a plugin with `.claude-plugin/plugin.json` and `hooks/hooks.json` in Claude format. **Copilot CLI loads it the same way** (ck@ck-local enabled, skill `init`). So **one plugin package can serve Claude Code and Copilot.** FROM CODE: "Plugins with a .claude-plugin/plugin.json manifest install with copilot plugin install … Plugin hooks also get CLAUDE_PLUGIN_ROOT and CLAUDE_PLUGIN_DATA."
  VS Code, FROM DOCS (agent-plugins.md): "In the Copilot harness, .github/copilot/settings.json supplies repository plugin and marketplace defaults"; `chat.plugins.enabled` must be true.
  Cloud agent: **not documented** whether it honors `enabledPlugins` (unknown).

## 4. Hooks

**Locations** (FROM CODE `copilot help hooks`/`config`; FROM DOCS vscode hooks.md, which lists the same for the Copilot harness):
- repo: `.github/hooks/*.json` (any name); inline `hooks` in `.github/copilot/settings.json` / `settings.local.json`; **also `.claude/settings.json` / `.claude/settings.local.json`**
- user: `~/.copilot/hooks/*.json`, `~/.copilot/settings.json`
- plugin: `hooks` in the manifest
- agent-scoped: `hooks` in the `.agent.md` frontmatter
- Repo hooks run **only in a trusted folder** ("repository hooks run only once you trust the folder"; a `-p` run in an untrusted folder skips them, while `--trust-folder` or `COPILOT_ALLOW_ALL=true` trusts it). All sources run together (they do not override each other).
- Cloud agent, FROM DOCS (docs.github.com …/coding-agent/use-hooks): `.github/hooks/NAME.json`, "must be present on your repository's default branch".

**Format** (FROM CODE):
```json
{"version":1,"hooks":{"preToolUse":[{"type":"command","bash":"…","powershell":"…","matcher":"bash|powershell","cwd":"…","env":{},"timeoutSec":30}]}}
```
`command` = bash+powershell at once; `matcher` = a regex over the whole tool name; env `COPILOT_PROJECT_DIR` (= `CLAUDE_PROJECT_DIR`), `COPILOT_HOOK_DIR`, `COPILOT_PLUGIN_ROOT`, `COPILOT_CLI=1`, `COPILOT_HOOK_DEPTH`.
Events: `sessionStart, sessionEnd, userPromptSubmitted, preToolUse, postToolUse, postToolUseFailure, preCompact, subagentStart, subagentStop, agentStop, errorOccurred, permissionRequest, preMcpToolCall, notification`. Claude names (`PreToolUse`, `Stop`, …) also work.

**preToolUse input** (FROM CODE SDK `types.d.ts`; FROM DOCS hooks-configuration):
- camelCase event: `{sessionId, timestamp, cwd, toolCallId?, toolName, toolArgs}` (+ `agentId/agentType/parentAgentId` for a subagent)
- `PreToolUse` event (Claude-compat): `{hook_event_name, session_id, cwd, tool_name, tool_input}` with **Claude tool names**
- Tool names: `bash`, `powershell` (CLI), `view`, `create`, `edit`, `glob`, `grep`, `web_fetch`, `task`, `ask_user`; for GPT models also `apply_patch`. Claude mapping: `Bash`, `Read`=view, `Write`=create, `Edit`=edit/str_replace_editor/apply_patch. `toolArgs.command` (bash), `toolArgs.path` (create/edit).

**Output** (FROM CODE `PreToolUseHookOutput`):
```ts
{ permissionDecision?: "allow"|"deny"|"ask"; permissionDecisionReason?: string;
  modifiedArgs?: unknown; additionalContext?: string; suppressOutput?: boolean }
```
Semantics (FROM CODE help/changelog + FROM DOCS hooks-configuration):
- exit 0 + JSON on stdout (one JSON document; progress lines are allowed in the CLI)
- `allow` suppresses the approval prompt; `deny` blocks with the reason; `ask` shows the user's prompt
- **exit 2 = deny** (even if stdout says allow); other non-zero codes and errors = **deny (fail-closed)**; **timeout = fail-open** (the call goes through normal permissions); HTTP hooks fail-open
- `ask` in **autopilot / `-p` = deny**; in **cloud agent `ask` = deny** ("no user is available"); in ACP the client is asked
- several hooks: the most restrictive one wins (FROM DOCS, documented for Local; for Copilot it follows from the deny behavior)
- Claude-compatible plugin hooks with `Bash`/`Read`/`*` matchers work (changelog fix).
- VS Code: the "Hooks" status in the cheat-sheet is **P (preview)**; `chat.useHooks=false` (User) turns off repo hooks; policy `allowManagedHooksOnly` can block non-managed ones. The old Local harness has a different payload (`hookSpecificOutput`), which is irrelevant once Local is dropped.

## 5. MCP / models (brief)
FROM CODE: workspace MCP = `.mcp.json` or `.github/mcp.json` (key `mcpServers`; `.vscode/mcp.json` is NOT read by the CLI); plugin `mcpServers`. Cloud agent: MCP from the repo settings on GitHub.com (FROM DOCS). Model: `--model`, `/model`, `model` in `.agent.md`, repo default `/model --repo` (FROM CODE). Not needed for the ck core.

---

## Recommended Copilot adapter (what `ck install --adapter copilot` generates)

The neutral source stays as is: `AGENTS.md`, `.agents/skills/<name>/SKILL.md`. Copilot (A/B/C) reads both **natively**, so no copies are needed.

1. **Nothing for instructions**: `AGENTS.md` is enough. Optionally `.github/copilot-instructions.md` only if it is needed for Copilot code review / older IDEs (e.g. a short "follow AGENTS.md" pointer). Do not duplicate content (everything is loaded together).
2. **Content skills**: `.agents/skills/*`, read natively (CLI tested, cloud agent per docs). Do not copy them to `.github/skills` (`.github/skills` would win over `.agents/skills` on a name clash, which is a source of drift).
3. **`/ck*` commands = a `ck` plugin generated into the repo** (e.g. `.ck/adapters/plugin/ck/`):
   - `.claude-plugin/plugin.json` (`name: "ck"`), plus optionally a root `plugin.json` in Agent Plugins 1.0 format later
   - `skills/ck/SKILL.md` → `/ck`, `skills/init/` → `/ck:init`, `skills/module/` → `/ck:module`, `skills/help/` → `/ck:help`; later `skills/<mod>/` → `/ck:<mod>`; each with `disable-model-invocation: true` and a body of "run `ck <cmd> $ARGUMENTS`"
   - `hooks/hooks.json` with the guards (below)
   - a marketplace at the repo root: `.claude-plugin/marketplace.json` (or `.github/plugin/marketplace.json`) → `{"name":"ck-local","plugins":[{"name":"ck","source":"./.ck/adapters/plugin/ck"}]}`
   - enablement: `.github/copilot/settings.json` `{"extraKnownMarketplaces":{"ck-local":{"source":{"source":"directory","path":"."}}},"enabledPlugins":{"ck@ck-local":true}}`. The same keys in `.claude/settings.json` are also read by Copilot (TESTED), so **one package and one enablement can cover Claude Code and Copilot**. Treat this as a hypothesis to confirm on the Claude Code side (S-x for Claude).
4. **Guards**: in the plugin's `hooks/hooks.json` (portable) **or** in `.github/hooks/ck.json` (needed by the cloud agent if it does not load plugins):
   ```json
   {"version":1,"hooks":{"preToolUse":[
     {"type":"command","command":"ck guard bash","matcher":"bash|powershell"},
     {"type":"command","command":"ck guard paths","matcher":"create|edit|apply_patch|str_replace_editor"}]}}
   ```
   `ck guard` must: accept both payload shapes (camelCase `toolName/toolArgs` and Claude `tool_name/tool_input`, with names `bash` vs `Bash`); answer `{"permissionDecision":"allow|ask|deny","permissionDecisionReason":"…"}`; use exit 2 for a hard deny; be fast (timeout = fail-open). For paths: `toolArgs.path`, and for `apply_patch` parse the paths out of the patch.
   **Watch for double hooks**: Copilot also runs the hooks in `.claude/settings.json`. If the Claude adapter writes guards there and the Copilot adapter writes `.github/hooks/ck.json`, the guard runs twice under Copilot. Use one place (the shared plugin), or make the guard idempotent and accept that cost.
5. **Cloud agent (C)**: `AGENTS.md` + `.agents/skills` + `.github/hooks/ck.json` on the default branch + `copilot-setup-steps.yml` installing `ck` (otherwise the `ck guard` hook fails, and a failure = deny of everything). No `/ck:*` commands, since there is no slash UI.

## Not achievable / risks
- **`/ck:init` without a plugin**: a colon in a skill name is officially forbidden (it "silently fails to load" in VS Code). Without a plugin the closest form is `/ck-init` (a skill in `.agents/skills/ck-init`). The plugin needs folder trust and (in VS Code) `chat.plugins.enabled`.
- **Prompt files** (`.github/prompts`) are a dead end: not read by the CLI, and VS Code Local is removed in February 2027.
- **`ask` in the cloud agent and autopilot/-p = deny.** There is no interactive confirmation; guards in those modes effectively become allow/deny.
- **Timeout = fail-open**: the guard is not a hard barrier if it hangs (default 30 s).
- **Repo hooks/plugins require a trusted folder**, and VS Code `chat.useHooks=false` or enterprise policy (`allowManagedHooksOnly`, disabled Claude/Codex harnesses) can turn them off. ck can only detect and warn about this (`ck info`).
- No precedence between AGENTS.md/CLAUDE.md/GEMINI.md/copilot-instructions; all load together.
- Nested AGENTS.md: the CLI `instruction list` shows it only from cwd (lazy loading by path per docs, not tested).
- Cloud agent + `enabledPlugins`/local marketplace: **undocumented**. Assume it does not work and keep guards in `.github/hooks/`.
- Not tested at runtime (no auth): actual hook firing, actual `/ck:init` invocation, and the `$ARGUMENTS` substitution.

## Fixtures / artifacts
- `/tmp/claude-0/s/401313789594/scratchpad/s6/repo` – a .github/.agents/.claude fixture + a ck plugin + a local marketplace + `.github/copilot/settings.json`
- `/tmp/claude-0/s/401313789594/scratchpad/s6/repo2` – the Claude-format variant (`.claude/settings.json`, `.claude-plugin/marketplace.json`)
- `/tmp/claude-0/s/401313789594/scratchpad/s6/topics/*.txt` – `copilot help <topic>` dumps (hooks, skills, agents, config, permissions, …)
- `/tmp/claude-0/s/401313789594/scratchpad/s6/vscode-docs` – the VS Code docs clone (docs/agent-customization, docs/agents/reference)
