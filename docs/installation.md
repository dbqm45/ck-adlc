# Installation in 5 minutes

For a person who wants to use ck-adlc in their repo. You only need `git` and one of the tools: Claude Code,
Codex, Gemini CLI or GitHub Copilot. You do not need to install Python: the script does it through `uv`.

## 1. The `ck` command (once per computer, about 1 min)

Linux, macOS:

```bash
curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.ps1 | iex
```

### A pinned version, without `curl | sh`

The commands above run a script from the `main` branch, which can be different tomorrow. When you want to know exactly what gets in, install by the
full commit id. It is a checksum of the content: git refuses anything else under this id. You need
[uv](https://docs.astral.sh/uv/getting-started/installation/), for example from your package manager.

```bash
uv tool install --python ">=3.10" "git+https://github.com/dbqm45/ck-adlc@e5e9c8f6dd8301b24487fa9df689905b7ce68f51"
```

This is release 0.12.0. For another one take the commit from its page in
[Releases](https://github.com/dbqm45/ck-adlc/releases), or:

```bash
git ls-remote https://github.com/dbqm45/ck-adlc 'refs/tags/v0.12.0^{}'
```

With the script: download it and check its sum. When the sum is wrong, stop.

```bash
curl -LsSfO https://raw.githubusercontent.com/dbqm45/ck-adlc/e5e9c8f6dd8301b24487fa9df689905b7ce68f51/install.sh
echo "577b8f1bd917a1da37a9202b3d5bfe9b8041bcb013355f9824d6ece92bc407df  install.sh" | sha256sum -c   # macOS: shasum -a 256 -c
```

Read `install.sh`, then run it:

```bash
CK_SOURCE="git+https://github.com/dbqm45/ck-adlc@e5e9c8f6dd8301b24487fa9df689905b7ce68f51" sh install.sh
```

What stays open:

- when `uv` is missing, the script gets it with an unpinned `curl | sh` from its authors, so install `uv` first;
- `ck` has no dependencies, but `uv` builds it with `hatchling` from PyPI, and that version is not pinned;
- `ck update --self` moves to the latest release, so after it the version is no longer the one you pinned.

After a direct `uv tool install` run `uv tool update-shell` once, so that the terminal finds `ck`.

Check: `ck --version`. If the terminal does not see `ck`, open a new terminal window (the script added the `uv` tool
directory to `PATH`).

## 2. The harness in the repo (about 1 min)

In the project repo directory:

```bash
ck install
```

`ck` detects the tools on the computer and asks about the mode:

- **private**: harness files only on your side (in `.git/info/exclude`), the team sees nothing;
- **shared**: `adlc.config.json`, `adlc.lock.json` and the block in `AGENTS.md` go into a commit.

If you do not know what to choose, stay with the recommendation `ck` shows. You can change the mode later (`ck install --shared`).
When the organization has its own policy, the project points to it in `adlc.config.json` (`extends`); the person who
got the policy address does this ([org-settings.md](org-settings.md)).

## 3. Trust in the tool (about 1 min)

Tools ignore project settings, including the `ck` guards, until you trust the folder.

| Tool | What to do on the first run in the repo |
| --- | --- |
| Claude Code | accept the trust dialog |
| Codex | accept the trust question, then type `/hooks` and approve the `ck guard` hooks |
| Gemini CLI | trust the folder (`/permissions`); approve module agents in the dialog at startup |
| Copilot CLI | accept the trust question at startup |

## 4. Check (about 30 s)

```bash
ck info
```

Expected: `trusted` next to each tool and `✓ no problems` at the end. Every problem comes with
the command that fixes it.

The line `sandbox:` says whether the sandbox of each tool is on in its settings. ck does not turn it on; `ck install` says how you do it, and
[security.md](security.md#4-the-sandbox-of-the-tools) what it stops.

## 5. First command (about 2 min)

In the tool run `/ck:init` (in Codex `$ck:init`, in Copilot `/ck-init`). The agent gathers facts about the repo
(`ck init --facts`), proposes a project section in `AGENTS.md` (commands, conventions, pitfalls) and saves it
only after your consent.

Next:

- `/ck`: a conversation in the harness and the installation state;
- `/ck:module`: modules you can add (the organization's catalog);
- `/ck:help`: commands in this tool.

## When something does not work

| Symptom | What to do |
| --- | --- |
| `ck: command not found` | a new terminal window; if it still does not work: run the script from step 1 again |
| `/ck:init` does not exist in the tool | a new tool session (commands are loaded at startup); then `ck info` |
| the guard does not block (e.g. `cat .env` passes) | the folder is not trusted or, in Codex, `/hooks` not approved; `ck info` will show it |
| a commit with a secret was stopped | good: remove the secret from the file; add a false positive to `safety.secretAllow` ([security.md](security.md)) |
| `ck info`: "a newer ck-adlc release is available" | `ck update --self` in the repo: a new version of `ck` and refreshed harness files. From `ck` 0.1.0 run the script from step 1 again (0.1.0 cannot move to a newer tag) |
| you want to undo everything | `ck uninstall`: `git status` returns to the state before the installation |
