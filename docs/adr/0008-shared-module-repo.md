# ADR-0008: Organization modules in a shared repo, versions per module

Status: accepted, 18 Dec 2026. Supplements ADR-0003 (module format).

## Context

A module is a directory with `ck-module.json` (ADR-0003). We need to decide where organization modules live: each in
its own repo or all in one. Separate repos mean separate CI, CODEOWNERS and branch protection for every module;
the reference `github:owner/repo/path@version` (ADR-0006) already points to a directory in a repo, not to the whole repo.

## Decision

1. **Organization modules are in one repo** `<org>/ck-adlc-modules`, each in a `module-<name>/` directory.
2. **Versions per module**: tags `module-<name>/vX.Y.Z` and a `CHANGELOG.md` in the module directory. Releasing one module
   does not change the version of the others; the release script gets a mode for a single directory.
3. **Reference**: `ck module add github:<org>/ck-adlc-modules/module-sdd@module-sdd/v1.2.0`, and in `adlc.lock.json`
   the pinned commit and the checksum of the directory content (as with the organization policy).
4. **`ck module add` supports both layouts**: a directory in the shared repo and a separate repo (team and external modules).
5. **`modules.sources` also matches the path in the repo**: `git:github.com/<org>/*` covers the whole organization,
   `git:github.com/<org>/ck-adlc-modules/*` only the shared repo.
6. **The organization policy stays in a separate repo** (`<org>/ck-adlc-policy`): different owners, a different pace of change,
   and `ck info --require-org` checks exactly the repo and the file.

## Consequences

- DevOps sets up one repo with one CI; conformance tests run on all modules at once, a change to several modules
  is one PR.
- GitHub grants write access to the whole repo: module owners are defined by CODEOWNERS per directory and required review,
  not by repo permissions.
- `ck` fetches only the given tag and directory (`git fetch --depth 1`), so the size of the repo does not slow down installation.
