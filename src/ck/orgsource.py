"""Organization policy from another repository (ADR-0006, step 2).

`"extends": "github:<owner>/<repo>/<file path>@<version>"` in `adlc.config.json`. The file is fetched
only in `ck install` and `ck update` (git, shallow fetch of one commit, existing git credentials),
saved in the copy `~/.ck-adlc/cache/org/<sha256>.json` and pinned in `adlc.lock.json`:

    "org": {"extends": "...", "commit": "<commit sha>", "sha256": "<content checksum>"}

Reading settings (`ck config`, `ck info`, guards) uses only the copy named by the lock: no network,
the same offline as online. `ck install` honours the pin (like `npm ci`), `ck update` checks the version
again and shows the differences.

Repo address: `CK_GIT_BASE` + `<owner>/<repo>.git`; by default `https://github.com/`. For SSH:
`CK_GIT_BASE=git@github.com:`, for GitHub Enterprise: `https://github.company.com/`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ck import config
from ck.fsutil import JsonError, read_json, sha256, write_bytes

PREFIX = "github:"
LOCK_FILE = "adlc.lock.json"
MAX_BYTES = 256 * 1024
FLOATING_REFS = ("main", "master", "HEAD", "develop", "trunk")
MAJOR_TAG = re.compile(r"^v\d+$")         # moving major version tag (v1 → latest v1.x.y), as in GitHub Actions
_SHA = re.compile(r"^[0-9a-f]{40}$")


class OrgSourceError(Exception):
    """The policy could not be fetched; the message says why and what to do."""


@dataclass(frozen=True)
class Remote:
    owner: str
    repo: str
    path: str
    ref: str | None

    @property
    def url(self) -> str:
        return f"{os.environ.get('CK_GIT_BASE', 'https://github.com/')}{self.owner}/{self.repo}.git"

    @property
    def floating(self) -> bool:
        """A version that can change without a change of the reference (no version or a branch)."""
        return self.ref is None or self.ref in FLOATING_REFS

    @property
    def moving(self) -> bool:
        """Major version tag (`v1`): moves to newer releases of the same line, but no further."""
        return self.ref is not None and bool(MAJOR_TAG.match(self.ref))


def is_remote(ref) -> bool:
    return isinstance(ref, str) and ref.startswith(PREFIX)


def parse(ref: str) -> Remote:
    """`github:owner/repo/path/file.json@version` → Remote; a malformed one is a ValueError with an example."""
    body = ref[len(PREFIX):]
    body, at, version = body.rpartition("@") if "@" in body else (body, "", "")
    parts = [p for p in body.split("/")]
    if len(parts) < 3 or not all(parts) or (at and not version) or ".." in parts:
        raise ValueError(f"extends: invalid reference {ref!r}; expected "
                         "github:<owner>/<repo>/<file path>@<version>, "
                         "e.g. github:circlek-global/ck-adlc-policy/org.json@v1")
    return Remote(parts[0], parts[1], "/".join(parts[2:]), version or None)


def cache_dir() -> Path:
    return config.home_dir() / "cache" / "org"


def cache_path(digest: str) -> Path:
    return cache_dir() / f"{digest}.json"


def cached(digest: str) -> bytes | None:
    """Content from the copy, only if the checksum matches (a damaged copy counts as no copy)."""
    p = cache_path(digest)
    try:
        data = p.read_bytes()
    except OSError:
        return None
    return data if sha256(data) == digest else None


def store(data: bytes) -> str:
    digest = sha256(data)
    if cached(digest) is None:
        write_bytes(cache_path(digest), data)
    return digest


def _git(args: list[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env, check=False)
    except subprocess.TimeoutExpired:
        raise OrgSourceError(f"git {args[0]}: no reply within {int(timeout)} s") from None
    except OSError as e:
        raise OrgSourceError(f"cannot run git: {e}") from None


def fetch(remote: Remote, commit: str | None = None, timeout: float = 60) -> tuple[str, bytes]:
    """Fetches the policy file: from the given commit (pin from the lock) or from `remote.ref`.
    Returns (commit sha, content). Writes nothing outside a temporary directory."""
    want = commit or remote.ref or "HEAD"
    with tempfile.TemporaryDirectory(prefix="ck-org-") as tmp:
        work = Path(tmp)
        _git(["init", "-q"], work, timeout)
        base = ["fetch", "-q", "--depth", "1", "--no-tags", remote.url, want]
        r = _git([base[0], *base[1:3], "--filter=blob:none", *base[3:]], work, timeout)
        if r.returncode != 0:                      # server without partial clone: one full commit
            r = _git(base, work, timeout)
        if r.returncode != 0:
            tail = (r.stderr.strip().splitlines() or ["(no message)"])[-1]
            raise OrgSourceError(f"could not fetch {remote.url} @ {want}: {tail}. Check access to the repo "
                                 "(git ls-remote) and the version in extends")
        # ^{commit}: an annotated tag points to a tag object, and we always pin a commit.
        rev = _git(["rev-parse", "FETCH_HEAD^{commit}"], work, timeout).stdout.strip()
        show = subprocess.run(["git", "show", f"FETCH_HEAD:{remote.path}"], cwd=work, capture_output=True,
                              timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, check=False)
        if show.returncode != 0:
            raise OrgSourceError(f"{remote.owner}/{remote.repo} @ {want} has no file {remote.path}")
        data = show.stdout
    if len(data) > MAX_BYTES:
        raise OrgSourceError(f"the policy file has {len(data)} B, limit {MAX_BYTES} B")
    try:
        policy = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise OrgSourceError(f"{remote.path} @ {rev[:12]}: invalid JSON ({e})") from None
    if not isinstance(policy, dict):
        raise OrgSourceError(f"{remote.path} @ {rev[:12]}: expected a JSON object")
    return rev, data


def pin_of(lock: dict | None, extends: str) -> dict | None:
    """The pin from the lock, if it is for the same reference."""
    pin = (lock or {}).get("org")
    if isinstance(pin, dict) and pin.get("extends") == extends and isinstance(pin.get("sha256"), str):
        return pin
    return None


def same_source(a, b) -> bool:
    """The same remote policy: the same organization repo (path and version may change through ck update)."""
    try:
        ra, rb = parse(a), parse(b)
    except (ValueError, TypeError, AttributeError):
        return False
    return (ra.owner.lower(), ra.repo.lower()) == (rb.owner.lower(), rb.repo.lower())


def detached(extends, lock: dict | None) -> str | None:
    """A policy from another repo is one-way: when the lock pins `github:`, `extends` must not
    remove it or replace it with a file in the repo or another repo. Returns a description of the violation or None."""
    pin = (lock or {}).get("org")
    old = pin.get("extends") if isinstance(pin, dict) else None
    if not is_remote(old) or same_source(old, extends):
        return None
    now = "removed" if extends is None else f"changed to {extends}"
    return (f"extends: organization policy {old} is pinned in adlc.lock.json, but the reference was {now}; "
            "a policy from the organization repo cannot be detached or replaced locally. Restore extends or, if the "
            "organization is moving the policy, run ck update --detach-org and submit the change for approval")


@dataclass
class Check:
    problems: list[str]
    warnings: list[str]


def verify(root: Path, require: str | None = None, timeout: float = 60) -> Check:
    """Check for CI (`ck info --verify-org`, `--require-org`): compares the pin from the lock with what is
    really in the organization repo. Detects a replaced copy, checksum or a commit outside the given version."""
    c = Check([], [])
    try:
        project = read_json(root / config.PROJECT_FILE, {}) or {}
        lock = read_json(root / LOCK_FILE, {}) or {}
    except JsonError as e:
        c.problems.append(f"organization: {e}")
        return c
    ref = project.get("extends") if isinstance(project, dict) else None
    if require is not None:
        try:
            want = parse(require)
        except ValueError as e:
            c.problems.append(f"--require-org: {e}")
            return c
        ok = is_remote(ref) and same_source(ref, require) and parse(ref).path == want.path
        if not ok:
            c.problems.append(f"organization: the project must inherit {PREFIX}{want.owner}/{want.repo}/{want.path}"
                              f" (extends in {config.PROJECT_FILE}: {ref or 'none'})")
            return c
        if want.ref and parse(ref).ref != want.ref:
            c.problems.append(f"organization: required version {want.ref}, the project has {parse(ref).ref or 'none'}")
    if not is_remote(ref):
        if require is None:
            c.warnings.append("organization: the policy does not come from an organization repo (no extends github:); "
                              "there is nothing to check over the network")
        return c
    try:
        remote = parse(ref)
    except ValueError as e:
        c.problems.append(str(e))
        return c
    pin = pin_of(lock, ref)
    if pin is None:
        c.problems.append(f"organization: no pin for {ref} in {LOCK_FILE}; run ck update and add the lock to a commit")
        return c
    commit = pin.get("commit")
    try:
        tip, data = fetch(remote, None, timeout)
        if commit != tip:
            older = (isinstance(commit, str) and bool(_SHA.match(commit))
                     and (remote.floating or remote.moving) and _ancestor(remote, commit, tip, timeout))
            if not remote.floating and not older:
                c.problems.append(f"organization: {LOCK_FILE} pins commit {str(commit)[:12]}, but {ref} points to "
                                  f"{tip[:12]}; the pin does not come from this version (run ck update)")
                return c
            if not older:
                c.problems.append(f"organization: pinned commit {str(commit)[:12]} is not in the history of {ref}")
                return c
            c.warnings.append(f"organization: a newer version of policy {ref} is available ({tip[:12]}); run ck update")
            _commit, data = fetch(remote, commit, timeout)
    except OrgSourceError as e:
        c.problems.append(f"organization: cannot check the policy: {e}")
        return c
    if sha256(data) != pin["sha256"]:
        c.problems.append(f"organization: the checksum in {LOCK_FILE} does not match the content of {remote.path} @ "
                          f"{str(commit)[:12]} in the organization repo; the pin was changed by hand")
    return c


def _ancestor(remote: Remote, commit: str, tip: str, timeout: float) -> bool:
    """Whether `commit` is in the branch history (commit history only, no files)."""
    with tempfile.TemporaryDirectory(prefix="ck-org-") as tmp:
        work = Path(tmp)
        _git(["init", "-q"], work, timeout)
        want = remote.ref or "HEAD"
        r = _git(["fetch", "-q", "--no-tags", "--filter=tree:0", remote.url, want], work, timeout)
        if r.returncode != 0:
            r = _git(["fetch", "-q", "--no-tags", remote.url, want], work, timeout)
        if r.returncode != 0:
            raise OrgSourceError(f"could not fetch the history of {remote.url} @ {want}")
        return _git(["merge-base", "--is-ancestor", commit, tip], work, timeout).returncode == 0


def diff(old: bytes | None, new: bytes, label: str) -> list[str]:
    """Policy differences to show to the human (JSON sorted, so that key order makes no noise)."""
    import difflib

    def norm(data: bytes | None) -> list[str]:
        if data is None:
            return []
        try:
            return json.dumps(json.loads(data.decode("utf-8-sig")), ensure_ascii=False, indent=2,
                              sort_keys=True).splitlines()
        except (UnicodeDecodeError, ValueError):
            return data.decode("utf-8", "replace").splitlines()
    return list(difflib.unified_diff(norm(old), norm(new), f"{label} (pinned)", f"{label} (new)", lineterm=""))


@dataclass
class Resolution:
    pin: dict | None                  # new pin to save in the lock (None: no change or no policy)
    notes: list[str]


def resolve_for(root: Path, *, refresh: bool, timeout: float = 60) -> Resolution:
    """For `ck install` (`refresh=False`: honours the lock, network only when there is no copy) and `ck update`
    (`refresh=True`: checks the version again). A network error does not stop the command: the pinned version stays,
    and `ck info` will report the missing copy."""
    try:
        project = read_json(root / config.PROJECT_FILE, {}) or {}
        lock = read_json(root / LOCK_FILE, {}) or {}
    except JsonError as e:
        return Resolution(None, [f"organization policy: {e}"])
    ref = project.get("extends") if isinstance(project, dict) else None
    if not is_remote(ref):
        return Resolution(None, [])
    try:
        remote = parse(ref)
    except ValueError as e:
        return Resolution(None, [str(e)])
    pin = pin_of(lock, ref)
    notes = []
    if remote.floating:
        notes.append(f"extends {ref}: version not pinned (branch or no @version); a tag or commit SHA is recommended")
    try:
        if pin and not refresh:
            if cached(pin["sha256"]) is not None:
                return Resolution(None, notes)
            commit, data = fetch(remote, pin.get("commit"), timeout)
            if sha256(data) != pin["sha256"]:
                raise OrgSourceError(f"content of {remote.path} @ {commit[:12]} "
                                     "does not match the checksum in adlc.lock.json")
            store(data)
            return Resolution(None, notes + [f"organization policy fetched: {ref} @ {commit[:12]}"])
        commit, data = fetch(remote, None, timeout)
    except OrgSourceError as e:
        return Resolution(None, notes + [f"organization policy: {e}"])
    digest = store(data)
    if pin and pin["sha256"] == digest:
        return Resolution(None if pin.get("commit") == commit else {**pin, "commit": commit}, notes)
    # Comparison with the previous pin, also when only the reference changed (e.g. @v1 → @v2).
    prev = (lock or {}).get("org") if isinstance((lock or {}).get("org"), dict) else None
    change = [f"organization policy: {'new version' if prev else 'pinned'} {ref} @ {commit[:12]}"]
    if prev:
        old = cached(prev["sha256"]) if isinstance(prev.get("sha256"), str) else None
        change += [f"    {line}" for line in diff(old, data, remote.path)] or \
            ["    (no copy of the previous version to compare with)"]
    return Resolution({"extends": ref, "commit": commit, "sha256": digest}, notes + change)
