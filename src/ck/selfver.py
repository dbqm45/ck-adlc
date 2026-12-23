"""Latest ck-adlc release: `vX.Y.Z` tags in the package repo (`git ls-remote`, the same rule as the install scripts).

`ck info` checks them at most once a day (result in `~/.ck-adlc/latest.json`), with a short time limit and without
an error when there is no network. In CI and with `CK_NO_UPDATE_CHECK=1` it does not check at all. `ck update --self`
always asks.

Repo address: `CK_SELF_REPO` (e.g. a company mirror); `REPO` by default.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time

from ck import __version__, config, migrations

REPO = "https://github.com/dbqm45/ck-adlc"
TAG = re.compile(r"refs/tags/v(\d+\.\d+\.\d+)$")
TTL = 24 * 3600


def repo_url() -> str:
    return os.environ.get("CK_SELF_REPO") or REPO


def source(version: str) -> str:
    """Package source for `uv tool install` / `pipx install` (as in install.sh)."""
    return f"git+{repo_url()}@v{version}"


def newest(tags_output: str) -> str | None:
    found = [m.group(1) for line in tags_output.splitlines() if (m := TAG.search(line.strip()))]
    return max(found, key=migrations.vtuple) if found else None


def newer(latest: str | None, current: str = __version__) -> bool:
    return bool(latest) and migrations.vtuple(latest) > migrations.vtuple(current)


def disabled() -> bool:
    return bool(os.environ.get("CK_NO_UPDATE_CHECK") or os.environ.get("CI"))


def fetch(timeout: float = 10) -> str | None:
    """Latest version from the repo, or None (no git, network, response in time or tags)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        r = subprocess.run(["git", "ls-remote", "--tags", "--refs", repo_url(), "v*"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
                           stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return newest(r.stdout) if r.returncode == 0 else None


def _cache_file():
    return config.home_dir() / "latest.json"


def latest(*, refresh: bool = False, timeout: float = 5) -> str | None:
    """Latest version: from the cache (up to a day, for the same repo) or the network; saves every result."""
    path = _cache_file()
    if not refresh:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("repo") == repo_url() and 0 <= time.time() - float(data.get("checked", 0)) < TTL:
                return data.get("latest")
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    found = fetch(timeout)
    # A failed check is saved too (latest: null): behind a company proxy without repo access `ck info` does not wait
    # on every run, only once a day. `ck update --self` (refresh) always asks.
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"repo": repo_url(), "latest": found, "checked": time.time()}) + "\n",
                        encoding="utf-8")
    except OSError:
        pass
    return found
