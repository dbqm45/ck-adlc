# Register of transfers from `tf`

Every element moved from the `tf` factory has an entry here before it is moved. Process: [plan, section 16](plan.md#16-rejestr-transferu-z-tf-rdzeń) and [module sketch, section 8](moduly-szkic.md).

Reference version: `tf` 25.48.0.

Status: `planned` → `in progress` (PR) → `transferred` (date, PR) or `rejected` (reason).

| # | `tf` element | Path in `tf` | Target in ck-adlc | Phase | Claude Code assumptions to remove | Status | PR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T1 | installer, exclude, private and shared mode | `core/factory/install.py`, `target_managed.py` | `ck install` | 1 | `.claude/`, `CLAUDE.local.md`, `settings.local.json` as the only target | transferred 2026-12-18 (`src/ck/lifecycle.py`; without `target_managed.py`, which concerns managed agents, and without plugin mode) | |
| T2 | update, backup, rollback, migrations | `core/factory/update.py`, `migrations.py` | `ck update` | 1 | | transferred 2026-12-18 (`lifecycle.py` backup and rollback, `migrations.py` empty registry; without self-update and the CI workflow) | |
| T3 | uninstall | `core/factory/uninstall.py` | `ck uninstall` | 1 | | transferred 2026-12-18 (`plan_uninstall`; since Phase 3 also merged tool settings, restored byte for byte) | |
| T4 | diagnosis | `core/factory/check.py`, `hooks_status.py` | `ck info` | 1 | Claude hooks only | transferred 2026-12-18 (`src/ck/info.py`: drift, mode, system, settings, required modules, state of the `pre-commit` hook, folder trust in the tools, latest release) | |
| T5 | settings layers | `core/factory/packs.py`, `test_config_layers.py` | `ck config` | 1 | YAML → JSON; 6 layers → 3 | transferred 2026-12-18 (`src/ck/config.py`, `schema.json`, `tests/test_config.py`) | |
| T6 | pack format | `pack.yaml`, `PUBLIC_API.md` | `ck-module.json` (model) | 2 | | transferred 2026-12-18 (`src/ck/modules.py` `validate`, `docs/modules.md`; without `PUBLIC_API.md`) | |
| T7 | skill audit | `core/factory/skill_audit.py`, `SKILL_SECURITY.md` | `ck module add` | 2 | Claude tool names in the rules | transferred 2026-12-18 (`modules.audit`: high/medium patterns without the provenance level, the verdict register and `audit-ok`) | |
| T8 | skill visibility | `docs/inactive-skills.md`, `skill_visibility` | namespace | 2 | `disable-model-invocation` only where the tool supports it | transferred 2026-12-18 (`skills.nameOnlyPrefixes`: a short fixed description in every tool, without `disable-model-invocation`) | |
| T9 | secret scan, guards | `core/hooks/scan_secrets.py`, `guard_bash.py`, `guard_paths.py` | `ck guard` | 3 | Claude hook input format → four formats (plan 10.1) | transferred 2026-12-18 (`src/ck/secrets.py`, `guard.py`, `hooks.py`; scan of added lines in `pre-commit` instead of PostToolUse; without TDD, development servers, isolation and the `tf` task oracles; hooked into the tools by the adapters, `docs/adapters.md`) | |
| T10 | repo facts | `core/factory/facts.py`, `profile.py`, `repo_init.py` | `ck init --facts`, `/ck:init` | 4 | | transferred 2026-12-18 (`src/ck/facts.py`: command detection from `knowledge/project.py`, plus CI, commit style, structure; without fetching documentation, file patterns, standards pages and cost profiles) | |
| T11 | `/tf`, `/tf-init` | `core/skills/tf`, `tf-init` | `/ck`, `/ck:init` | 4 | Claude tools in the skill steps | transferred 2026-12-18 (`assets/commands/init.md`: steps without tool names, writing through `ck init --section`; without background questions to the model and MCP reads) | |
| T12 | agent security, instructions | `core/skills/core-agent-security`, `core-agent-instructions` | block in `AGENTS.md` | 3 | | transferred 2026-12-18 (the "Security" section of the block: origin of commands, review before running, secrets, blocks, signs of a break-in, third-party skills) | |
| T13 | releases | `scripts/release.py`, `conventional.py`, `release_notes.py`, `check_commit_message.py`, `core-semver/scripts/semver.py`, `.githooks/commit-msg`, `tests/test_release.py` | `scripts/`, `.githooks/`, `tests/test_release.py` | 0 | none; changes: version in `src/ck/__init__.py`, `CHANGELOG.md` in the root, first release without a tag, without widening `requires.core` of the packs | transferred 2026-12-17 | |
| T14 | PyYAML (bundled) | `core/factory/_vendor/yaml` | `src/ck/_vendor/yaml` (ADR-0005) | 0 | none | transferred 2026-12-17 | |
| T15 | installation edge cases and portability | `tests/test_install_edges.py` (IE-1…IE-15), `test_install_update.py` (U-6, C-1…C-4), `test_uninstall.py` (UN-11), `test_windows_paths.py` | `tests/test_tf_edges.py` | 4 | without plugin registration, the `tf.cmd` launcher and pack sources (they do not concern ck) | transferred 2026-12-20 (five fixes: recognizing ck files without a manifest, team adapters in a clone, a merge conflict in JSON, a broken latest backup, a stray file in the backup directory) | |
