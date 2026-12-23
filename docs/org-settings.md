# ck-adlc settings: layers, organization policy and keys

This document describes how to configure ck-adlc at the organization, project and person level, how the organization policy (`extends`) works and which setting keys exist. The design decisions are in [ADR-0004](adr/0004-settings-layers.md) and [ADR-0006](adr/0006-organization-layer.md).

## In short

- Settings come in four layers: **core → organization → project → person**. A lower layer changes a higher one unless the higher one has locked it.
- The **organization** publishes a policy file, and the project points to it with the `extends` key in `adlc.config.json`, e.g. `"extends": "github:acme/ck-adlc-policy/org.json@v1"`.
- The policy has two sections: **`defaults`** (recommendations that the project and the person can change) and **`enforced`** (limits that neither the project nor the person can bypass).
- `ck config` shows every value and the layer it comes from; `ck info` reports violations (code `1`, suitable for a CI check).
- A policy from GitHub is fetched only in `ck install` and `ck update`, pinned in `adlc.lock.json` and read from a local copy. Daily work does not wait for the network.
- A policy file in the project repo can be edited (for the preparation period). A policy from the organization's repo cannot be changed or detached locally; manual workarounds are detected by `ck info --verify-org` / `--require-org` in CI.

## 1. Layers and files

| # | Layer | File | Who sets it | In git |
| --- | --- | --- | --- | --- |
| 1 | core | `schema.json` in the `ck` package | ck-adlc authors | - |
| 2 | organization | policy file pointed to by `extends` (sections `defaults` and `enforced`) | platform team | in the policy repo or in the project repo |
| 3 | project | `adlc.config.json` in the repo root | project team | yes, in shared mode |
| 4 | person | `~/.ck-adlc/config.json` (all repos), then `.ck-adlc/me.json` (this repo only) | developer | no |

The final value of a key comes from applying layers 1 to 4. Objects are deep-merged, while simple values and lists are replaced, with the exceptions described in section 3 (key rules) and section 4 (`enforced`).

## 2. How to set a value

### With the `ck config` command

```bash
ck config                                  # all keys: value, layer, markers
ck config safety                           # keys starting with "safety."
ck config --json                           # the same as JSON (e.g. for scripts)
```

```bash
ck config set language pl                  # person, all repos (~/.ck-adlc/config.json)
ck config set language pl --me             # person, this repo only (.ck-adlc/me.json)
ck config set models.allowed "claude-*,gpt-*" --project   # project (adlc.config.json)
ck config unset language --me              # removes the value from the layer
```

The value is read as JSON and, if that fails, as text. Lists can be given comma-separated (`a,b,c`) or as JSON (`'["a","b"]'`), objects as JSON (`'{"claude": {"deep": "opus"}}'`).

`ck config set` checks a write with the same rules as a read. If the value would be ignored (key locked, list widened, guard loosened), the write is rejected with an explanation, e.g.:

```
✗ safety.guards.bash: organization minimum is 'ask'; allowed: ['ask', 'deny']
```

Organization layers are not set with a command: the platform team edits the policy file in its own repo.

### By editing a file

Settings files are plain JSON with keys nested along the dots. `safety.guards.bash` is:

```json
{ "safety": { "guards": { "bash": "deny" } } }
```

Example `adlc.config.json`:

```json
{
  "extends": "github:acme/ck-adlc-policy/org.json@v1",
  "adapters": ["claude", "codex"],
  "language": "pl",
  "modules": { "enabled": ["module-review"], "required": ["module-review"] },
  "models": { "allowed": ["claude-*"] },
  "locked": ["models.allowed", "safety"]
}
```

After editing by hand run `ck config` or `ck info` to see the result and any violations.

## 3. Key rules

Every key in the schema has a type and can have one of the rules:

| Rule | What it means | Keys |
| --- | --- | --- |
| `fixed` | a fixed core key (security minimum); no layer changes it, not even the organization | `safety.secretScan` |
| `narrow` | a list of patterns that can only be narrowed. The default value (core, the organization's `defaults`) restricts nothing. The first layer above the person that sets it (the organization's `enforced` or the project) determines the list; every lower one only narrows it. The person always only narrows | `models.allowed`, `modules.sources` |
| `tighten` | a choice from an ordered list (from the loosest to the strictest). The person picks only a value stricter than the current one; a value from the organization's `enforced` is the minimum for the project too | `safety.guards.bash`, `safety.guards.paths` |
| `grow` | after the organization's `enforced`, lower layers can only append items | `modules.required`, `modules.catalog` |
| `projectOnly` | the person does not set the key (only the organization or the project) | `modules.required`, `locked` |

Patterns in `narrow` lists use `*` (any string), `?` (one character) and `[...]`. A single `*` means "everything". A pattern in a lower layer passes only when it is literally the same as in the higher one: `claude-sonnet-4-*` does not widen `claude-sonnet-4-?`. A plain name passes when it matches a pattern of the higher layer (`claude-opus` fits in `claude-*`).

**Project locks (`locked`).** The project puts in `locked` the keys or key prefixes that the person does not change: `"locked": ["language", "safety"]` locks `language` and all `safety.*` keys. In an object key a part can be locked: `"locked": ["models.tiers.claude"]`.

## 4. Organization policy (`extends`)

### Policy file

```json
{
  "name": "Acme",
  "description": "ck-adlc policy for Acme teams.",
  "defaults": {
    "language": "pl",
    "models": { "tiers": { "claude": { "fast": "haiku", "std": "sonnet", "deep": "opus" } } }
  },
  "enforced": {
    "models": { "allowed": ["claude-*", "gpt-*", "gemini-*"] },
    "modules": { "sources": ["git:github.com/acme/*"], "required": ["module-security"] },
    "safety": { "guards": { "bash": "ask", "paths": "deny-outside-repo" } }
  }
}
```

Allowed sections: `name`, `description`, `$schema`, `defaults`, `enforced`. Any other section is a warning in `ck info`. Template: [examples/adlc.org.json](examples/adlc.org.json).

- **`defaults`**: recommended values. They replace the core defaults; the project and the person can change them. `narrow` lists from `defaults` restrict nothing.
- **`enforced`**: limits. What exactly enforcement means depends on the key's rule:

| Key in `enforced` | Effect for the project and the person |
| --- | --- |
| `narrow` list (`models.allowed`, `modules.sources`) | they can only narrow it |
| `tighten` (`safety.guards.*`) | the organization's value is the minimum; a stricter one can be chosen |
| `grow` (`modules.required`) | they can only append modules |
| object (`models.tiers`) | the given parts are locked; the rest can be set |
| any other key | the value is locked |

The organization does not change `fixed` keys and does not use `locked` (it locks through `enforced`). A policy file cannot have its own `extends`.

When the project or the person tries to bypass `enforced`, their value is ignored and the organization's value applies, so work goes on. The violation is reported as a problem: `ck info` ends with code `1`, and `ck config set` refuses the write.

### Where to take the policy from

**A file in the project repo** (to start with, to try it out):

```json
{ "extends": "./adlc.org.json" }
```

The path is relative to the repo root and must stay inside it (`../` outside the repo is rejected).

**A file in another GitHub repo** (the target setup):

```json
{ "extends": "github:<owner>/<repo>/<path to the file>@<version>" }
{ "extends": "github:acme/ck-adlc-policy/org.json@v1" }
{ "extends": "github:acme/ck-adlc-policy/teams/payments.json@3f2c9a1d0e4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d" }
```

`<version>` is a tag, a branch or a full commit SHA. A tag or a SHA is recommended. A branch (`@main`) or a missing `@version` works, but `ck info` warns that the version is not pinned: a change in the policy repo reaches the project at the next `ck update` without a change of the reference.

A major version tag (`@v1`) moves, as in GitHub Actions: the policy repo moves it to the latest `v1.x.y` release. The project then gets new releases of that line on `ck update` (with a diff for review), and moves to `v2`, i.e. a change that narrows the limits, deliberately. A full version tag (`@v1.2.0`) does not move.

Other sources (`https:`, `git:`) are not supported; `ck info` says so directly.

### How fetching works

1. **`ck install`** reads `extends`. If `adlc.lock.json` already has a pin for this reference, it uses it:
   - there is a local copy with this sum: it fetches nothing;
   - there is no copy (new machine, CI): it fetches the **pinned commit**, even if the tag or branch has moved on, and checks the sum.

   Without a pin it fetches the given version and pins it.
2. **`ck update`** always checks the version again. When the content has changed, it shows the diff and writes the new pin:

   ```
   organization policy: new version github:acme/ck-adlc-policy/org.json@v2 @ 2b1042c554b9
       --- org.json (pinned)
       +++ org.json (new)
       @@ -4,7 +4,8 @@
              "allowed": [
       -        "claude-*"
       +        "claude-*",
       +        "gemini-*"
              ]
   ```

   `ck update --dry-run` shows the diff without writing; `ck update --rollback` restores the previous pin.
3. **The pin** is in `adlc.lock.json`:

   ```json
   { "lockVersion": 1, "modules": {}, "org": { "extends": "github:acme/ck-adlc-policy/org.json@v1",
     "commit": "<commit sha>", "sha256": "<content sum>" } }
   ```

   In shared mode this file is in git, so a policy change in the project goes through a PR. In private mode it is local (in `.git/info/exclude`).
4. **The local copy** is in `~/.ck-adlc/cache/org/<sha256>.json`. `ck config`, `ck info` and the guards read only it, without the network. A copy with a mismatched sum is ignored (`ck install` will fetch it again).
5. **A network or access error** does not interrupt `ck install` or `ck update`: the command prints the reason, the previous pin stays, and `ck info` reports the missing policy until it can be fetched.

Fetching uses `git` (a shallow fetch of a single commit) and your usual git credentials. A private policy repo works if `git ls-remote` works for that repo, e.g. after `gh auth setup-git` or with an SSH key.

| Variable | What it changes | Example |
| --- | --- | --- |
| `CK_GIT_BASE` | the address to which `<owner>/<repo>.git` is appended (by default `https://github.com/`) | SSH: `git@github.com:`; GitHub Enterprise: `https://github.acme.com/` |
| `CK_HOME` | the person's directory (by default `~/.ck-adlc`): the person's settings and the policy copy | `/tmp/ck-test` |

### Policy protection: what can be changed locally

The two policy sources work differently, on purpose:

- **A file in the repo (`./adlc.org.json`) is editable.** This is the mode for the preparation period: until the project lands in its target repo and the organization has a policy repo, you change the file like any other. `ck info` marks it as `[file in the repo, editable]`. It can also be detached or replaced with `github:…`.
- **A policy from the organization's repo (`github:…`) is one-way.** Once pinned in `adlc.lock.json` it cannot be changed from the project or from a developer's machine:

| Attempt | What happens |
| --- | --- |
| changing the content of the copy in `~/.ck-adlc/cache/org/` | a copy with a mismatched sum is ignored; `ck install` fetches the pinned version again |
| bypassing `enforced` in the project or by the person | the value is ignored, the organization's applies; `ck info` code `1`, `ck config set` refuses |
| `extends` changed to a file in the repo, to another repo, or removed | the pinned policy still applies; `ck info` reports the problem `org-detached`, `ck install` and `ck update` refuse |
| a different version or path in the **same** organization repo (`@v1` → `@v2`) | allowed: `ck update` fetches it, shows the diff and pins it; the lock change goes to review |
| changing the commit or sum in `adlc.lock.json` by hand (together with the copy) | cannot be told apart locally without the network; `ck info --verify-org` in CI detects it |
| removing `extends` **and** the pin from the lock | the project looks like a project without a policy; `ck info --require-org` in the organization's workflow detects it |

Detaching or moving the policy (e.g. the organization changes its policy repo) is possible only explicitly: `ck update --detach-org`. The change to `adlc.config.json` and `adlc.lock.json` goes through review anyway.

Nothing that runs on a developer's machine is a hard block: the developer has access to the files and can change them. `ck` makes sure a local workaround does not work silently. Only the repo gives a guarantee: review and the required checks below.

### How to enforce the policy in a repo

1. **CODEOWNERS:** the platform team approves changes to `extends` and the pin.

   ```
   /adlc.config.json  @<organization>/<platform-team>
   /adlc.lock.json    @<organization>/<platform-team>
   ```

2. **Check in the project's CI:** `ck info --verify-org` ends with code `1` when the policy is missing, the project violates it, or the pin in the lock does not match the organization's repo: a different sum, a commit from outside the given version (for a full version tag and a SHA the commit must be exactly the one the version points to; for a branch and a moving major version tag `@v1` it must belong to its history, and a newer commit is a warning). Only `--verify-org` and `--require-org` connect to the network; plain `ck info` works offline.

   ```yaml
   - name: ck-adlc
     run: |
       curl -LsSf https://raw.githubusercontent.com/dbqm45/ck-adlc/main/install.sh | sh
       ck install --yes
       ck info --verify-org
   ```

3. **Organization workflow:** `ck info --require-org github:<organization>/<repo>/<file>[@<version>]` additionally requires the project to inherit exactly this policy (the same repo and file; with `@version` also that version). This step should live in the organization's repo, not in the project repo, so that the project cannot change it. In GitHub this is done with an organization ruleset with a required workflow rule (availability depends on the GitHub plan).

Git credentials in CI must have access to the policy repo if it is private. In CI do not set `CK_GIT_BASE` from the project repo: the address of the organization's repo should come from the organization's configuration.

## 5. Setting keys

| Key | Type | Default | Rule | Who sets it | What for | Works since |
| --- | --- | --- | --- | --- | --- | --- |
| `adapters` | list: `claude`, `codex`, `gemini`, `copilot` | `["claude"]` | | everyone | agent tools for which `ck` generates files | `ck install` without `--adapter` takes the list from the settings (project, organization, person), then the detected tools; shared mode writes the choice to `adlc.config.json`, so a clone of the repo gets the same tools |
| `language` | text | `"auto"` | | everyone | language of the replies; `auto`: the language the human writes in | `auto` works (a rule in the `AGENTS.md` block); another value is stored, but not applied yet |
| `modules.enabled` | list of module names | `[]` | | everyone | enabled modules (`ck module add` appends) | works ([modules.md](modules.md)) |
| `modules.required` | list of module names | `[]` | `projectOnly`, `grow` | organization, project | modules the person cannot disable; `ck info` reports missing ones | works |
| `modules.catalog` | list of `github:<owner>/<repo>` | `[]` | `grow` | everyone | repos with modules that `ck module available` and `/ck:module` show for enabling (usually the organization's shared module repo); it does not grant the right to install, `modules.sources` does | works ([modules.md](modules.md#module-catalog)) |
| `modules.sources` | list of source patterns | `["git:github.com/circlek-global/*"]` | `narrow` | everyone | where modules may be installed from; the pattern also covers the path in the repo, e.g. `git:github.com/<org>/ck-adlc-modules/*` for the shared module repo only ([ADR-0008](adr/0008-shared-module-repo.md)); a local path is `path:…` | works |
| `skills.nameOnlyPrefixes` | list of prefixes | `[]` | | everyone | skills visible to the model by name only (a short fixed description in the catalog; [modules.md](modules.md#name-only-skills)) | Phase 2 |
| `models.tiers` | object `{adapter: {fast, std, deep}}` | `{}` | parts can be locked | everyone | which models correspond to the `fast`, `std`, `deep` tiers in each tool; the adapter writes them to module agents (`tier`) | works (agents) |
| `models.allowed` | list of model name patterns | `["*"]` | `narrow` | everyone | allowed models (e.g. approved vendors only); an agent's model outside the list is skipped with a note | works (agents) |
| `safety.secretScan` | `true` / `false` | `true` | `fixed` | nobody | secret scan in `pre-commit`; false positives through `safety.secretAllow`, not by turning it off ([security.md](security.md)) | works |
| `safety.secretAllow` | list: `sha256:…` fingerprint or path pattern | `[]` | `projectOnly` | organization, project | exceptions to the secret scan (false positives); the change goes to review | works |
| `safety.guards.bash` | `allow` < `ask` < `deny` | `"ask"` | `tighten` | everyone (the person only tightens) | what `ck guard bash` does with a risky shell command (dangerous ones are always rejected) | `ck guard` works; hooked into the tools by the adapters |
| `safety.guards.paths` | `allow` < `deny-outside-repo` | `"deny-outside-repo"` | `tighten` | everyone (the person only tightens) | whether the agent can write outside the repo (files with secrets are always protected) | `ck guard` works; hooked into the tools by the adapters |
| `context.budget` | object `{rulesLines, skillChars: {tool: characters}}` | `{"rulesLines": 200, "skillChars": {"claude": 8000, "codex": 8000}}` | object (merged) | everyone | budget of the always-loaded layer: lines of `AGENTS.md` and characters of the skill list; `module add` refuses when the change exceeds it | now (action plan 1.3) |
| `hooks.maxAttempts` | `"3"` < `"2"` < `"1"` | `"2"` | `tighten` | everyone (the person only tightens) | how many times in a row a module hook blocks the end of a turn before the matter goes to the human | `ck hook` (ADR-0011) |
| `locked` | list of keys or prefixes | `[]` | `projectOnly` | project | keys the person does not change | now |

"Works since" says when a key starts to control behavior. All keys are already checked today (type, rules, locks) and visible in `ck config`, so a policy can be prepared in advance.

Installed modules add their own keys in their namespace (`module-workflow` → `workflow.*`, [modules.md](modules.md#module-settings)); the organization can set them in `defaults` and `enforced` like core keys. A key outside the core and module schemas is the warning `unknown key (skipped)`; a key in the namespace of a module that is not in the repo gets the hint `ck update`.

## 6. Diagnosis

| Message (`ck info`, `ck config`) | Meaning | What to do |
| --- | --- | --- |
| `extends: policy … has not been fetched yet; run ck update` | new or changed reference | `ck update` |
| `extends: no local copy of policy … run ck install` | the lock is there, the copy is not (new machine, CI) | `ck install --yes` |
| `could not fetch …` | no access or wrong version | `git ls-remote <address>`; check `@version` and `CK_GIT_BASE` |
| `organization policy … is pinned …, but the reference was …` (`org-detached`) | `extends` detached from the organization's repo; the pinned policy still applies | restore `extends`; to move the policy: `ck update --detach-org` and review |
| `the checksum in adlc.lock.json does not match …` (`--verify-org`) | pin changed by hand | `ck update` and commit the lock |
| `… pins commit …, but … points to …` / `is not in the history of …` (`--verify-org`) | commit from outside the given version | `ck update` and commit the lock |
| `a newer version of policy … is available` (warning, `--verify-org`) | the policy branch has moved on | `ck update` |
| `the project must inherit …` / `required version …` (`--require-org`) | project without the required policy | set `extends` and `ck update` |
| `policy version not pinned` (warning) | `@main` or no version | use a tag or a SHA |
| `… set by the organization (enforced in the policy file)` | the project or the person bypasses `enforced` | remove the value or agree on a policy change |
| `the list can only be narrowed; outside the higher layer's list (…)` | value outside the higher layer's list | narrow the list |
| `organization minimum is …` / `a person can only tighten` | loosened guard | choose a stricter value |
| `key locked by the project (locked)` | the person changes a key from `locked` | change it through the project |
| `fixed core key` | attempt to change `safety.secretScan` | not possible; exceptions for false positives go through the exception list |

Exit codes: `0` OK, `1` a problem to fix (violation, missing policy, missing required module), `2` usage error.
