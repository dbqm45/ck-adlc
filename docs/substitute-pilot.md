# Substitute pilot

There is no pilot with people for now (no participants). Instead we check the Phase 4 criterion without people: edge cases moved from the `tf` tests (what proved itself there in real use) and an automated participant's path on real public repos. The pilot with people stays in the plan for when participants are found.

## What is checked

**Cases from `tf`** ([tests/test_tf_edges.py](../tests/test_tf_edges.py), transfer register T15). Moved from `test_install_edges.py`, `test_install_update.py`, `test_uninstall.py` and `test_windows_paths.py`:

- a truncated, empty or lost manifest;
- a lock with a merge conflict;
- read-only files;
- a path with spaces and Polish letters;
- rollback twice and with a broken backup;
- stray files in the backup directory;
- `ck` in a subdirectory;
- a clone of a repo with a shared installation;
- a missing file;
- `uninstall` without an installation;
- portability (POSIX paths, writing bytes, links in tests).

**The participant's path** ([scripts/pilot.py](../scripts/pilot.py), workflow `pilot`). Ten repos pinned to commits: Node (npm, pnpm with turbo, Nx with yarn), Python (two), Go, Rust, Java (Maven, Gradle), .NET. On each one:

| Step | Criterion |
| --- | --- |
| installation with the bootstrap script | under 5 minutes (measured in the workflow) |
| `ck install` for four tools | works, without conflicts and collisions |
| `ck info` | no problems |
| `ck init --facts` | the right stack and test, build, lint commands |
| typical repo commands through `ck guard bash` | zero false blocks |
| risky commands | stopped (a refusal or a question to the human) |
| commit with a key | stopped by `pre-commit` |
| `ck update`, `ck uninstall` | the repo as before the installation |
| the same in shared mode | the repo as before the installation |

Running it locally: `python scripts/pilot.py` (ck from `src/`), `--repos express,cobra`, `--ck ck` for the installed one. The workflow runs on Linux, macOS and Windows after changes in `src/`, once a week and on demand; the table goes to the run summary.

## Result (2026-12-20)

The cases from `tf` found five bugs, all fixed with tests:

1. After the manifest was lost (an interrupted installation, or a broken manifest deleted as the message advised) `ck install` took ck files for the human's files, and `uninstall` left 14 files. Now ck recognizes its files by content; a file in a commit stays a team file.
2. The `adapters` setting was in the schema, but `ck install` did not read it: a clone of the team's repo got only the tools detected locally. Now shared mode writes the adapters to `adlc.config.json`, and the installation reads them. A clone also does not get a request to commit files that are already in git.
3. A merge conflict in a JSON file was "invalid JSON", and `ck info` pointed to `ck update`, which also refused. Now the message names the conflict and says what to do.
4. A broken latest backup made rollback silently return to an older one. Now rollback refuses and changes nothing, and a stray file in the backup directory no longer ends with a traceback.
5. ck's own read-only file stopped `ck update --force` (visible only on CI, without root).

The participant's path: 10 of 10 repos without remarks on Linux, macOS and Windows. The bootstrap script installed ck in 2–8 s, and `ck install` took under 1 s.

On Windows nx-examples ended shared mode with `M CLAUDE.md` every few runs. It was a bug of the pilot, not of `ck`: the script set `core.autocrlf=false` after a checkout with the system's `true`, so files with CRLF differed from the commit, and git showed it only when `ck` rewrote the file (the same bytes, a new time). The pilot now leaves the system's git settings, as on a human's machine; a test in `test_tf_edges.py` checks that in a repo with `autocrlf=true` and a `CLAUDE.md` with CRLF shared mode gives the file back byte for byte.

## What this does not check

- Whether a team will accept the `AGENTS.md` from `/ck:init`. The model writes the project section, and the human decides whether it is good.
- Working with a model for a week: false blocks in commands the corpus does not know, and the convenience of `/ck` in daily work.
- Copilot in the real CLI (S6, S9).

These points stay for the pilot with people.
