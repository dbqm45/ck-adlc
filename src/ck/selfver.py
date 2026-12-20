"""Najnowsze wydanie ck-adlc: tagi `vX.Y.Z` w repo pakietu (`git ls-remote`, ta sama reguła co skrypty instalacji).

`ck info` sprawdza je najwyżej raz na dobę (wynik w `~/.ck-adlc/latest.json`), z krótkim limitem czasu i bez
błędu, gdy sieci nie ma. W CI i z `CK_NO_UPDATE_CHECK=1` nie sprawdza wcale. `ck update --self` pyta zawsze.

Adres repo: `CK_SELF_REPO` (np. lustro w firmie); domyślnie `REPO`.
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
    """Źródło pakietu dla `uv tool install` / `pipx install` (jak w install.sh)."""
    return f"git+{repo_url()}@v{version}"


def newest(tags_output: str) -> str | None:
    found = [m.group(1) for line in tags_output.splitlines() if (m := TAG.search(line.strip()))]
    return max(found, key=migrations.vtuple) if found else None


def newer(latest: str | None, current: str = __version__) -> bool:
    return bool(latest) and migrations.vtuple(latest) > migrations.vtuple(current)


def disabled() -> bool:
    return bool(os.environ.get("CK_NO_UPDATE_CHECK") or os.environ.get("CI"))


def fetch(timeout: float = 10) -> str | None:
    """Najnowsza wersja z repo albo None (brak gita, sieci, odpowiedzi w czasie albo tagów)."""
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
    """Najnowsza wersja: z pamięci (do doby, dla tego samego repo) albo z sieci; zapisuje wynik każdego sprawdzenia."""
    path = _cache_file()
    if not refresh:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("repo") == repo_url() and 0 <= time.time() - float(data.get("checked", 0)) < TTL:
                return data.get("latest")
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    found = fetch(timeout)
    # Zapis także nieudanego sprawdzenia (latest: null): za firmowym proxy bez dostępu do repo `ck info` nie czeka
    # przy każdym uruchomieniu, tylko raz na dobę. `ck update --self` (refresh) pyta zawsze.
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"repo": repo_url(), "latest": found, "checked": time.time()}) + "\n",
                        encoding="utf-8")
    except OSError:
        pass
    return found
