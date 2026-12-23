# Releases

Versions follow [SemVer 2.0.0](https://semver.org), commit descriptions follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org). Tools carried over from `tf` 25.48.0 (transfer register, T13).

## Commits

Format: `<type>(<scope>)!: <description>`, types: `feat`, `fix`, `perf`, `refactor`, `test`, `docs`, `style`, `build`, `ci`, `chore`, `revert`. Description up to 72 characters, no period at the end. Breaking change: `!` after the type or a `BREAKING CHANGE: <what and how to migrate>` footer.

Checking on every commit (once per clone):

```bash
git config core.hooksPath .githooks
```

Manually: `python scripts/check_commit_message.py "feat(install): ask for the installation mode"`.

## How a version is determined

| Commits since the last tag | Version `1.y.z` and up | Phase `0.y.z` |
| --- | --- | --- |
| breaking change | major | minor |
| `feat` | minor | patch |
| `fix`, `perf` | patch | patch |
| only `docs`, `test`, `ci`, `chore`… | no release | no release |

`1.0.0` only explicitly: `python scripts/release.py 1.0.0`.

## Release

1. On a branch with a clean tree: `python scripts/release.py` (preview: `--dry-run`). The script sets `__version__` in `src/ck/__init__.py` and adds an entry at the top of `CHANGELOG.md`. The first release (no tag) is the current version with an entry from all commits.
2. Review the entry in `CHANGELOG.md`, run the tests.
3. `git commit -am "chore(release): X.Y.Z"` and bring the commit to `main`.
4. The `release` workflow on `main` creates the tag `vX.Y.Z` and a GitHub Release from the entry in `CHANGELOG.md`.

The install scripts without `CK_SOURCE` install the latest `vX.Y.Z` tag (no release: the main branch). Installing a specific version: `CK_SOURCE=git+https://github.com/dbqm45/ck-adlc@vX.Y.Z sh install.sh`.
