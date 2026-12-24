# Developing ck-adlc

## Rules

- **Only the Python 3.10+ standard library** in `src/ck/`. Exceptions (e.g. a bundled frontmatter parser) through an ADR.
- **Linux, macOS and Windows on equal terms.** Paths through `pathlib`, files always with `encoding="utf-8"`, processes through `subprocess` with a list of arguments (no shell), no symbolic links. CI checks the three systems.
- **`ck` commands are deterministic**: they do not call a model, they work in CI. Exit codes: `0` OK, `1` a problem to fix, `2` usage error.
- **Transfer from `tf`** only through the [register](docs/transfer-register.md): entry, code with tests, `tf` version.

## Tests

```bash
python scripts/verify.py test
```

The script runs the test classes in parallel and prints only what failed. CI uses it too, on Windows in two parts
(`--part 1/2`). One module: `PYTHONPATH=src:tests:scripts python -m unittest test_x` (in PowerShell
`$env:PYTHONPATH="src;tests;scripts"` first).

## Commits and versions

Conventional Commits, checked by a hook: `git config core.hooksPath .githooks`. SemVer versions, the number is in `src/ck/__init__.py`. Releases: [docs/RELEASING.md](docs/RELEASING.md).

## Bundled libraries

`src/ck/_vendor/` (PyYAML, tomli) only through `ck.formats`; we do not edit them, the rules are in [VENDOR.md](src/ck/_vendor/VENDOR.md) and ADR-0005.
