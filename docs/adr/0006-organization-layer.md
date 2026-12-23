# ADR-0006: Organization layer in the core, referenced by `extends`

Status: accepted, 18 Dec 2026; step 1, step 2 and policy protection delivered 18 Dec 2026. Changes ADR-0004 (settings layers) and ADR-0003 (`type: org` in the module format).

## Context

ADR-0004 deferred the organization layer to a `type: org` module. But a module is enabled by the project or the person, so
the one being restricted would decide whether to install the restrictions: `ck module remove` would remove the limits
of the organization. Without an organization layer a project can today loosen the guards and the model list; the organization
enforces nothing. We need settings that the organization considers necessary (providers and models, module sources,
guard minimum) and that do not slow down daily work.

## Decision

1. **The organization layer is in the core**, between the core and the project: core → organization → project → person.
2. **The project references the policy file with the `extends` key** in `adlc.config.json` (modeled on `extends` in tsconfig and ESLint,
   Renovate presets, `uses` in GitHub Actions). The file format is the same at the start and in the target state; only
   the reference changes:
   - step 1: a path in the repo, e.g. `"extends": "./adlc.org.json"`;
   - step 2: another repo with a pinned version, e.g. `"extends": "github:circlek-global/ck-adlc-policy/org.json@v1"`.
3. **The policy file** has the sections `defaults` (recommendations, the project and the person can change them) and `enforced` (limits):
   - `narrow` lists (`models.allowed`, `modules.sources`): lower layers only narrow them;
   - `tighten` (`safety.guards.*`): the value is a minimum for the project too;
   - `grow` (`modules.required`): lower layers can only append;
   - objects (`models.tiers`): the parts given are locked;
   - other keys: locked for the project and the person;
   - the core's `fixed` keys are out of reach of the organization too; `locked` is not an organization key.
4. **A violation of `enforced` is a problem** (`ck info` code 1, `ck config set` refuses with an explanation); the value
   from the lower layer is skipped, so work continues with the organization's value.
5. **Enforcement through repo management, not through the machine.** The reference sits in the repo, so the project can remove it.
   Recommended approach: CODEOWNERS on `adlc.config.json` (a change of `extends` is approved by the platform team) and a required
   check in CI with `ck info` (code 1 when the policy is missing or violated). A file managed on the machines (MDM) can
   later point to the same reference, without changing the format.
6. **Step 2 (remote source):** fetching only in `ck install` and `ck update` (git, shallow fetch of one
   commit, existing credentials; address from `CK_GIT_BASE`, GitHub by default), a copy in `~/.ck-adlc/cache/org/`,
   a pin `{extends, commit, sha256}` in `adlc.lock.json`. `ck install` honors the pin (fetches the pinned
   commit when there is no copy), `ck update` resolves the version again and shows the differences. A network error does not abort the command. Commands and guards read only the local copy: they work offline and do not slow work down.
   Modules (Phase 2) use the same source notation, `CK_GIT_BASE` and lock; directories are fetched by `src/ck/modules.py`.
7. **Protection of the remote policy.** A file in the repo stays editable (preparation mode). A `github:` policy is
   one-way: when the lock pins it and `extends` does not point to it (a file in the repo, another repo, missing), the
   pinned policy stays in force, `ck info` reports the `org-detached` problem, and `install`/`update` refuse without
   `--detach-org`. A change of version or path within the same organization repo goes through a normal `ck update`.
   Manual changes to the lock and the copy are detected in CI by `ck info --verify-org` (network: checksum, commit matching the version, for
   a branch membership in its history). Removing the policy together with the pin is detected by `ck info --require-org`
   run from an organization workflow that the project does not edit. The developer's machine is not a trust
   boundary; the repo is (review, required checks).

## Consequences

- `type: org` disappears from the module format and from the module draft (`module-org`). Organization content (company skills,
  templates) is an ordinary module; the policy can require it through `modules.required`.
- `ck config` and `ck info` show the `organization` layer, the policy file and the enforced keys.
- Example file: [docs/examples/adlc.org.json](../examples/adlc.org.json). Description for users: [docs/org-settings.md](../org-settings.md).
