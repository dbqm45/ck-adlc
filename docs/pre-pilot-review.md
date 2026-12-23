# Review before the pilot (2026-12-20)

Four independent code reviews (guard and secrets; lifecycle; settings, policy and modules; CLI, adapters and
templates) plus a walk through the pilot participant's path from scratch. Every finding reproduced; the most important ones checked
a second time independently. Version state: 0.2.0.

**State: A and B fixed** (each with a regression test in `tests/test_prepilot.py`; release 0.3.0). C stays for
after the pilot. Commits: `fix(lifecycle)` ×2 (A1–A5, B8), `fix(config)` (A6–A8), `fix(guard)` (A9–A11, B1–B4, B9),
`fix(init)` (B5–B7).

The participant's path (bootstrap script → `ck install` → `ck info` → `ck init` → commit with an AWS key) works:
installation 6 s, commit with a secret stopped.

## A. Before the pilot: data loss and gaps the pilot will really hit

| # | Area | Problem | Where |
| --- | --- | --- | --- |
| A1 | modules | Names of module files from git are not checked: `..`, an absolute path or `\` write and delete files outside the repo; writing also goes through existing symlinks in the repo | `modules.py` fetch_remote, cache_get; `lifecycle.py` execute; `fsutil.write_bytes` |
| A2 | lifecycle | `ck install --force` on your own untracked file, then `ck uninstall`: the file disappears without a backup | `lifecycle.py` plan, `_purge` |
| A3 | lifecycle | `ck uninstall` deletes files tracked by git (taken over because identical or after `--force`) | `lifecycle.py` plan, uninstall |
| A4 | lifecycle | The symlink `CLAUDE.md -> AGENTS.md` is turned into a regular file (it stays after `uninstall`) | `fsutil.write_bytes` |
| A5 | lifecycle | Worktree: shared `info/exclude` and `hooks/`; an installation in one worktree exposes the files of another, `uninstall` takes the hook away from all of them; the same with a global `core.hooksPath` | `lifecycle._plan_exclude`, `repo.exclude_path`, `hooks.py` |
| A6 | settings | When the organization policy cannot be loaded (no cached copy, changed `extends` in the same repo, broken `me.json`), the guard loosens to the defaults or to the project's `allow` | `config.py` load, `guard.py` |
| A7 | settings | Part of an object key from `enforced`/`locked` disappears when a string or `null` is given above it instead of an object | `config.py` object merge |
| A8 | settings | A broken `adlc.lock.json` is silently ignored: the policy detachment check is skipped, `ck info` says nothing | `config.py`, `info.py` |
| A9 | adapters | Built-in search (Claude `Grep`/`Glob`, Gemini `grep_search`/`glob`, Copilot `grep`/`glob`) does not reach `ck guard paths`: the agent reads `.env` through Grep | `adapters.py` matchers |
| A10 | secrets | The scan misses the most common formats: `DB_PASSWORD=...`, unquoted `AWS_SECRET_ACCESS_KEY=...`, YAML `password:`, `.properties`, `glpat-`, Slack webhook, `AccountKey=`, `postgres://u:p@h` | `secrets.py` RULES |
| A11 | guard | Natural writes outside the repo pass: `$HOME/...`, `${HOME}`, `cd .. && ...`, `pushd ~`; protected paths compared case-sensitively (`.Claude/`, `.GIT/hooks` on macOS and Windows); `git commit -nm`, `--no-veri`, `git push -fu` | `guard.py` |

## B. Before the pilot: false alarms and wrong hints that will discourage participants

| # | Area | Problem |
| --- | --- | --- |
| B1 | guard | The pattern of files with secrets is unanchored and applied to the full path: refusal for `CredentialsProvider.java`, `credentials.ts`, `en.keys.json`, `*.keymap.ts`, a whole repo in the directory `credentials-api/` |
| B2 | guard | `cp .env.example .env`, `node --env-file=.env` always refused, with no way to loosen it |
| B3 | guard | The scan on `git commit` covers untracked files from outside the commit |
| B4 | guard | `git branch -d` (safe) asks like `-D`; `sudo`/`kubectl` in the text of a commit message or `grep` ask |
| B5 | `ck init` | Invalid UTF-8 in `AGENTS.md` breaks Polish characters without a warning; a section file that is not UTF-8 gives a traceback; `--section -` reads stdin in the system encoding (Windows) |
| B6 | `ck init --facts` | `package.json` with a BOM not recognized; `packageManager: pnpm@…` gives `npm`; Nx without `scripts`, Gradle with only `settings.gradle.kts`, `go.work`, `.sln` in `src/` not recognized; Python dependencies by substring (`mypy-boto3-s3` → mypy); Polish directory names as `\305\272...` |
| B7 | `ck info` | A failed release check is not remembered: behind a company proxy every `ck info` waits 5 s |
| B8 | lifecycle | `core.autocrlf=true` (Windows) in shared mode gives a false conflict; without git in `PATH` private mode changes tracked files, and in a worktree it ends with a traceback |
| B9 | guard (Windows) | `Remove-Item`, `New-Item`, `Copy-Item`, `del /s`, `rd /s`, `curl -o`, `wget -O`, `tar -C`, `unzip -d` are not write targets |

## C. After the pilot (known, less urgent)

State: fixed on 2026-12-20 (release 0.3.2), with tests in `tests/test_review_c.py`. Rollback leaves files changed after the update (`--force` restores them too), and `ck info` recognizes the team's `AGENTS.md` after `git pull` in private mode.

- Guard: writes in `bash -c "…"`, `eval`, `python -c` and small workarounds for reading secrets (`. .env`, `git show HEAD:.env`, `vim .env`). According to [security.md](security.md#3-what-the-core-does-not-protect-against) the patterns are a heuristic, not a sandbox.
- `ck update --rollback` overwrites changes made after the update; in private mode `git pull` overwrites the `AGENTS.md` created by ck (to be described in the documentation).
- Minor: missing final `\n` in `info/exclude` after `uninstall`; `git_host()` for `CK_GIT_BASE=file://`; a misleading message for keys with a dot in the policy; typos in `locked`; a broken cached copy of a module is not repaired; a wrong hint for a required module without a pin; `ck init`/`ck config` with `--json` without an error object; Claude trust with `CLAUDE_CONFIG_DIR`.

## Checked and fine

All generated tool files parse, and the real Claude Code loads `/ck*` and the skill. Broken guard input
gives a refusal. Large commands finish in <0.4 s. There are no false alarms in 21 real lockfiles.
These work: the full private cycle with existing settings files, CRLF and BOM in `AGENTS.md`, submodules and paths with
spaces and Polish characters, a repo without commits. `enforced`/`locked` blocks for simple values and lists, `modules.sources`,
verification of policy and module sums from the lock, and clean errors for bad manifests also work.
