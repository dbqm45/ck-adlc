# ck-adlc

A harness for agentic tools: a small core that everyone installs with one command, and modules added to suit the way of working. Works with Claude Code, Codex, Gemini and GitHub Copilot, and on Linux, macOS and Windows.

Status: Phases 0–3 finished, Phase 4 without a pilot with people ([substitute pilot](docs/substitute-pilot.md) on ten public repos, three systems). Working: `ck install`, `update`, `info`, `uninstall`, `config`, `init`, `module` and `guard` (secret scan in `pre-commit`, command and path guards). The Claude Code, Codex, Gemini and Copilot adapters provide the commands `/ck`, `/ck:init`, `/ck:module` and `/ck:help`, skills and connected guards ([docs/adapters.md](docs/adapters.md)). Modules from a git repo, pinned in `adlc.lock.json`, provide skills, commands and agents ([docs/modules.md](docs/modules.md)).

## Installation

Linux, macOS:

```bash
curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.ps1 | iex
```

The script installs `uv` if it is missing (`uv` downloads Python itself), and then the `ck` command from the latest release (tag `vX.Y.Z`; [CHANGELOG](CHANGELOG.md)). Another package source: the `CK_SOURCE` variable or a script argument, e.g. `CK_SOURCE=git+https://github.com/dbqm45/ck-adlc@v0.1.0`.

A pinned version with a checksum, without `curl | sh`: [docs/installation.md](docs/installation.md#a-pinned-version-without-curl--sh).

Then in the project repository:

```bash
ck install
```

`ck install` asks for the mode (private or for the team) and gives a recommendation; `--yes` accepts the recommendation without asking, `--dry-run` shows the plan without writing.

| Command | What it does |
| --- | --- |
| `ck info` | version and latest release (once a day; `--offline` without network), installation state, file drift, settings violations; code `1` when there is something to fix; in CI `--verify-org` and `--require-org` check the organization's policy in its repo |
| `ck update` | refreshes the harness files; leaves manually changed ones (`--force` overwrites after a backup), `--rollback` undoes; `--self` installs the latest `ck` release first |
| `ck config` | settings with the layer they come from (core, organization, project, person); `ck config set <key> <value> [--project \| --me]`; description: [docs/org-settings.md](docs/org-settings.md) |
| `ck module` | modules: `available` (catalog), `add <source>`, `remove`, `update`, `list`, `check`, `new <directory>`; description: [docs/modules.md](docs/modules.md) |
| `ck guard` | `secrets --staged` (`pre-commit` hook, installed by `ck install`), `secrets --since <ref>` (CI); `bash` and `paths` for the hooks of agentic tools; description: [docs/security.md](docs/security.md) |
| `ck init` | facts about the repo for `/ck:init` (stack, commands, CI, commit style, structure; read only); `--section FILE` writes the project section in `AGENTS.md` and shows the differences |
| `ck uninstall` | removes the harness; afterwards `git status` is the same as before the installation (`--keep-config` keeps the settings) |

## Documentation

- [Installation in 5 minutes](docs/installation.md)
- [Core plan](docs/plan.md)
- [Substitute pilot](docs/substitute-pilot.md)
- [Settings: layers, organization policy, keys](docs/org-settings.md)
- [Security: secret scan, guards](docs/security.md)
- [Architecture (C4)](docs/architecture/README.md)
- [Decisions (ADR)](docs/adr/)
- [Register of transfers from tf](docs/transfer-register.md)
- [Tool adapters](docs/adapters.md)
- [Modules](docs/modules.md)
- [Teams](docs/teams.md)
- [Adapter checks](docs/research/adapters/README.md)
- [Module sketch (postponed)](docs/moduly-szkic.md)

## Repositories

| Repo | What | Target |
| --- | --- | --- |
| [dbqm45/ck-adlc](https://github.com/dbqm45/ck-adlc) | core (`ck`) | `<org>/ck-adlc` |
| [dbqm45/ck-adlc-modules](https://github.com/dbqm45/ck-adlc-modules) | shared module repo, tags `module-<name>/vX.Y.Z` (ADR-0008) | `<org>/ck-adlc-modules` |
| [dbqm45/ck-adlc-policy](https://github.com/dbqm45/ck-adlc-policy) | organization policy `org.json`, tags `v1`, … (ADR-0006) | `<org>/ck-adlc-policy` |

## Development

[CONTRIBUTING.md](CONTRIBUTING.md)
