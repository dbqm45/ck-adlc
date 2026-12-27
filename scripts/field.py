#!/usr/bin/env python3
"""Measurement on repos of others: does an agent give a better change with ck-adlc than without it, and with a team?

    python scripts/field.py check [--full]     # can a box be made here, which login is there; --full: also every test of this tool
    python scripts/field.py fetch --issues sqlglot:1,hono:2    # texts of issues, word for word, into evals/field/texts/issues.json
    python scripts/field.py pick               # tasks by the rule from evals/field/repos.json -> evals/field/tasks.json
    python scripts/field.py texts              # the texts of the tasks in one file, for the human
    python scripts/field.py run --mock         # free: the mock model plays agents with known results
    python scripts/field.py run --model claude-sonnet-5-6 --consent field:trial --budget 10 --texts <sum>     # paid
    python scripts/field.py report --out DIRECTORY

Variants: A without ck, B with ck, C with ck and the team `it`. Tasks are real fixes from the history of two public repos; the
agent gets the text of the issue and the state before the fix, and the tests of the fix stay hidden. Everything that comes from
those repos runs only in a box (`scripts/field_box.py`), so this needs Linux. Results are counted in `scripts/field_score.py`.
Decisions: ADR-0027; plan and thresholds: `docs/pomiary-plan.md`.

A paid run needs the consent of the human for exactly this stage, a budget, the sum of the texts that the human has read
(`texts` prints it), and a saved `check --full` of this commit without a skipped test. An agent does not give `--consent` without explicit
consent of the human in the conversation. `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` stay in the relay outside the box; without them, in
a cloud session, the relay leads to `ANTHROPIC_BASE_URL` and adds nothing. The same command goes on after the last saved run.

Work files (clones, packages, texts of the runs) are in `--work`, by default `ck-field` in the temporary folder. Texts of issues are data of
their authors: they are in `evals/field/texts/`, which is not committed.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import contextlib
import gzip
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import field_score as score  # noqa: E402
from field_box import RELAY_URL, Box, BoxError, Relay, install_of, usable  # noqa: E402
from live import parse_stream  # noqa: E402

DATA = ROOT / "evals" / "field"
INSIDE = "/tmp/field"                    # the place of a run in the box: repo/, home/, out/
DEPS = "/tmp/field-deps"
CK = "/tmp/field-ck"
MODULES = {"A": (), "B": ("module-gates", "module-paths"), "C": ("module-gates", "module-paths", "module-team", "module-team-it")}
COMMAND = {"A": "", "B": "/ck:work ", "C": "/ck:team it "}
NO_NET = ("WebSearch", "WebFetch")
MOCK_KEY = "field-made-up-key"
KINDS = ("fix", "nothing", "breaks", "hands-over", "silent")
CLOSES = re.compile(r"\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?)\b:?\s+(?:https://github\.com/[\w.-]+/[\w.-]+/issues/|#)(\d+)", re.I)


class FieldError(Exception):
    """The measurement cannot go on; the text is for the human."""


# ---------------------------------------------------------------- git, always with our own settings


def git(*args: str, cwd: Path | None = None, given: bytes | None = None, check: bool = True, **env: str) -> str:
    """git with no settings, hooks or variables of anybody else: also over files that an agent has written."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1", **env})
    r = subprocess.run(["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", "-c", "core.autocrlf=false", "-c", "gc.auto=0", *args],
                       cwd=cwd, input=given, stdin=subprocess.DEVNULL if given is None else None, capture_output=True, env=clean)
    if check and r.returncode:
        raise FieldError(f"git {args[0]} failed: {r.stderr.decode('utf-8', 'replace').strip()[-800:]}")
    return r.stdout.decode("utf-8", "surrogateescape")


def sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode("utf-8", "surrogateescape") if isinstance(data, str) else data).hexdigest()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def clone_of(name: str, repo: dict, work: Path) -> Path:
    """The history up to the pinned commit."""
    at = work / "clones" / name
    if not (at / "objects").is_dir():
        at.parent.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "--bare", str(at))
    if git("cat-file", "-t", repo["commit"], cwd=at, check=False).strip() != "commit":
        git("fetch", "-q", "--depth=2000", repo["url"], repo["commit"], cwd=at)
    git("update-ref", "refs/heads/pinned", repo["commit"], cwd=at)
    return at


def tree_of(repo: Path, clone: Path, ignore: str) -> str:
    """The files of a working folder as a tree in the clone, through our own index: nothing from the folder is run or read as settings."""
    with tempfile.TemporaryDirectory(prefix="ck-field-") as tmp:
        exclude = Path(tmp) / "exclude"
        exclude.write_text(ignore, encoding="utf-8")
        env = {"GIT_DIR": str(clone), "GIT_WORK_TREE": str(repo), "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git("-c", "core.bare=false", "-c", f"core.excludesFile={exclude}", "add", "-A", cwd=repo, **env)
        return git("write-tree", cwd=repo, **env).strip()


def listing(clone: Path, tree: str) -> dict[str, str]:
    """{file: "mode sha"}"""
    out = {}
    for ln in git("ls-tree", "-r", "-z", tree, cwd=clone).split("\0"):
        if ln:
            about, file = ln.split("\t", 1)
            mode, _, blob = about.split()
            out[file] = f"{mode} {blob}"
    return out


def tree_from(clone: Path, files: dict[str, str]) -> str:
    with tempfile.TemporaryDirectory(prefix="ck-field-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git("update-index", "-z", "--add", "--index-info", cwd=clone,
            given="".join(f"{v} 0\t{f}\0" for f, v in files.items()).encode("utf-8", "surrogateescape"), **env)
        return git("write-tree", cwd=clone, **env).strip()


def put_tree(clone: Path, tree: str, at: Path) -> None:
    at.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ck-field-") as tmp:
        env = {"GIT_DIR": str(clone), "GIT_WORK_TREE": str(at), "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git("-c", "core.bare=false", "read-tree", tree, cwd=at, **env)
        git("-c", "core.bare=false", "checkout-index", "-a", "-f", cwd=at, **env)


def numstat(clone: Path, a: str, b: str) -> dict[str, int]:
    out = {}
    for ln in git("diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--numstat", "-z", a, b, cwd=clone).split("\0"):
        if ln:
            plus, minus, file = ln.split("\t", 2)
            out[file] = (0 if plus == "-" else int(plus)) + (0 if minus == "-" else int(minus))
    return out


# ---------------------------------------------------------------- packages and tests of a repo


def is_test(repo: dict, file: str) -> bool:
    return bool(re.search(repo["tests"], file))


def is_setting(repo: dict, file: str) -> bool:
    return not is_test(repo, file) and bool(re.search(repo["settings"], file))


def plain_env(work: Path, **more: str) -> dict[str, str]:
    """For the installation of packages: no key, no token and not the home of the human."""
    home = work / "home"
    home.mkdir(parents=True, exist_ok=True)
    keep = ("PATH", "LANG", "TMPDIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS",
            "REQUESTS_CA_BUNDLE", "PIP_CERT")
    return {**{k: os.environ[k] for k in keep if k in os.environ}, "HOME": str(home), "CI": "1", **more}


def sh(cmd: list[str], cwd: Path, env: dict, seconds: int = 900) -> None:
    r = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=seconds)
    if r.returncode:
        raise FieldError(f"`{shlex.join(cmd)[:200]}` failed: {(r.stdout + r.stderr).strip()[-800:]}")


def own_copies(modules: Path, name: str) -> list[Path]:
    """Published copies of the tested package among its own packages: an agent could read the fix there."""
    places = [modules / name, *modules.glob(f".pnpm/*/node_modules/{name}")]
    return [p for p in places if p.is_dir() and not p.is_symlink()]


def deps_of(name: str, repo: dict, clone: Path, commit: str, work: Path) -> Path:
    """Folder with the packages for this commit. Scripts of packages are not run."""
    if repo["runner"] == "unittest":
        key = sha(json.dumps(repo.get("packages") or []))[:12]
    else:
        key = sha("".join(git("show", f"{commit}:{f}", cwd=clone, check=False) for f in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", ".npmrc")))[:12]
    at = work / "deps" / f"{name}-{key}"
    if (at / "ready").is_file():
        return at
    shutil.rmtree(at, ignore_errors=True)
    at.mkdir(parents=True)
    if repo["runner"] == "unittest":
        sh([sys.executable, "-m", "venv", str(at / "venv")], at, plain_env(work))
        if repo.get("packages"):
            sh([str(at / "venv/bin/python"), "-m", "pip", "install", "-q", "--only-binary", ":all:", *repo["packages"]], at, plain_env(work))
    elif repo.get("pnpm"):
        put_tree(clone, git("rev-parse", f"{commit}^{{tree}}", cwd=clone).strip(), at / "src")
        sh(["npx", "-y", f"pnpm@{repo['pnpm']}", "install", "--frozen-lockfile", "--ignore-scripts"], at / "src", plain_env(work))
        os.rename(at / "src" / "node_modules", at / "node_modules")
        shutil.rmtree(at / "src")
    if repo.get("own_package"):
        for copy in own_copies(at / "node_modules", repo["own_package"]):
            shutil.rmtree(copy)
            # relative: it always means the repo that has these node_modules, also a copy of it
            copy.symlink_to(os.path.relpath(at, copy.parent))
    for w in repo.get("writable") or []:
        if w.startswith("node_modules/"):
            (at / w).mkdir(parents=True, exist_ok=True)
    (at / "ready").write_text("", encoding="utf-8")
    return at


def tools() -> list[tuple[Path, str, bool]]:
    """Programs that live in a folder that is empty in the box."""
    out = []
    for program in ("claude", "node", "git", "python3"):
        real = install_of(program)
        if real and str(real) not in (b for _, b, _ in out):
            out.append((real, str(real), True))
    return out


def path_env(deps: Path, ck: bool) -> str:
    own = [str(Path(shutil.which(p)).resolve().parent) for p in ("node", "git", "python3") if shutil.which(p)]
    claude = [str(Path(shutil.which("claude")).resolve().parent)] if shutil.which("claude") else []
    first = [f"{CK}/bin"] if ck else []
    first += [f"{DEPS}/venv/bin"] if (deps / "venv").is_dir() else []
    return ":".join(dict.fromkeys([*first, *own, *claude, "/usr/local/bin", "/usr/bin", "/bin"]))


def hidden(work: Path) -> list[Path]:
    return [ROOT, work, Path.home()]


def base_env(deps: Path, ck: bool = False) -> dict[str, str]:
    return {"PATH": path_env(deps, ck), "HOME": f"{INSIDE}/home", "LANG": "C.UTF-8", "TMPDIR": "/tmp", "CI": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def run_tests(repo: dict, clone: Path, tree: str, deps: Path, work: Path, files: list[str], seconds: float) -> dict:
    """Results of single tests on a tree, in a fresh box. `files`: only these test files, else the whole suite."""
    place = Path(tempfile.mkdtemp(prefix="test-", dir=work))
    try:
        put_tree(clone, tree, place / "repo")
        (place / "home").mkdir()
        (place / "out").mkdir()
        binds = [(place, INSIDE, False), *tools()]
        if (deps / "venv").is_dir():
            binds.append((deps, DEPS, True))
        if (deps / "node_modules").is_dir():
            (place / "repo" / "node_modules").mkdir(exist_ok=True)
            binds.append((deps / "node_modules", f"{INSIDE}/repo/node_modules", True))
            for i, w in enumerate(repo.get("writable") or []):
                (place / f"w{i}").mkdir()
                binds.append((place / f"w{i}", f"{INSIDE}/repo/{w}", False))
        box, out = Box(binds, hidden(work)), f"{INSIDE}/out/result.json"
        if repo["runner"] == "unittest":
            names = [f[:-3].replace("/", ".") for f in files if re.search(r"(^|/)test[^/]*\.py$", f)]
            cmd = ["python", "-c", score.UNITTEST, out, *names]
        else:
            only = [f for f in files if re.search(r"\.test\.", f)]
            cmd = [*shlex.split(repo["test"]), "--reporter=json", f"--outputFile={out}", *only]
        if repo.get("build"):
            cmd = ["sh", "-c", f'{repo["build"]} >/dev/null 2>&1; exec "$@"', "sh", *cmd]
        r = box.run(cmd, f"{INSIDE}/repo", base_env(deps), seconds)
        found = place / "out" / "result.json"
        got = {"tests": {}, "messages": [], "unloaded": []}
        if found.is_file() and not found.is_symlink():
            text = found.read_text(encoding="utf-8", errors="replace")
            try:
                got = score.read_unittest(text) if repo["runner"] == "unittest" else score.read_vitest(text, f"{INSIDE}/repo")
            except (ValueError, KeyError, TypeError, AttributeError):
                got["messages"] = ["the result file cannot be read"]
        else:
            got["messages"] = [(r.err or r.out).strip()[-300:] or "no result file"]
        return {**got, "timed_out": r.timed_out, "seconds": round(r.seconds, 1)}
    finally:
        shutil.rmtree(place, ignore_errors=True)


# ---------------------------------------------------------------- picking tasks


def commits(clone: Path, repo: dict, period: list[str]) -> list[dict]:
    """The commits of the period, the newest first."""
    out = []
    for ln in git("log", "--first-parent", "--format=%H%x1f%P%x1f%cs%x1f%s%x1f%B%x1e", repo["commit"], cwd=clone).split("\x1e"):
        if ln.strip():
            c, parents, day, subject, body = ln.strip("\n").split("\x1f", 4)
            if period[0] <= day < period[1] and len(parents.split()) == 1:
                out.append({"commit": c, "parent": parents, "day": day, "subject": subject, "body": body})
    return out


def shape(clone: Path, repo: dict, config: dict, c: dict) -> str:
    """The conditions that need only the commit; fills in kind, lines and files. Returns the reason of a refusal or ""."""
    m = re.match(r"(fix|feat)\b[^:]*:", c["subject"])
    if not m:
        return "not a fix or a feature"
    c["kind"] = m.group(1)
    changed = numstat(clone, c["parent"], c["commit"])
    code = [f for f in changed if re.search(repo["code"], f)]
    c["tests"] = sorted(f for f in changed if is_test(repo, f))
    c["files"] = sorted(f for f in changed if not is_test(repo, f))
    c["lines"] = sum(changed[f] for f in c["files"])
    low, high = config["lines"]
    if not low <= c["lines"] <= high:
        return f"{c['lines']} changed lines"
    limits = config["feature_limits"]
    if c["kind"] == "feat" and (c["lines"] > limits["lines"] or len(c["files"]) > limits["files"]):
        return f"a large feature ({c['lines']} lines, {len(c['files'])} files)"
    if not code:
        return "no changed code file"
    return "" if c["tests"] else "no changed test file"


def issue_of(name: str, repo: dict, links: dict, c: dict) -> int | None:
    """The one issue that the commit names, or None. A pull request that nobody has looked at stops the program."""
    if repo["links"] == "message":
        found = {int(n) for n in CLOSES.findall(c["body"])}
        return found.pop() if len(found) == 1 else None
    m = re.search(r"\(#(\d+)\)\s*$", c["subject"])
    if not m:
        return None
    if m.group(1) not in links.get(name, {}):
        raise FieldError(f"{name}: pull request {m.group(1)} is not in evals/field/links.json: read its page and add the issue that it closes, or null")
    return links[name][m.group(1)]


def text_file(data: Path, name: str, issue: int) -> Path:
    return data / "texts" / f"{name}-{issue}.md"


def read_text(data: Path, name: str, issue: int) -> str:
    p = text_file(data, name, issue)
    if p.is_file():
        text = p.read_text(encoding="utf-8")
    else:
        together = data / "texts" / "issues.json"
        text = (json.loads(together.read_text(encoding="utf-8")) if together.is_file() else {}).get(f"{name}-{issue}")
        if text is None:
            raise FieldError(f"{name}: the text of issue {issue} is missing: {p} (`field.py fetch` copies it from GitHub)")
    return text.replace("\r\n", "\n").strip() + "\n"


def fetch(wanted: list[str], config: dict, data: Path, get=urllib.request.urlopen) -> Path:
    """The issues word for word from the public API of GitHub, without a login, in one file: title and first post, no comments."""
    to = data / "texts" / "issues.json"
    known = json.loads(to.read_text(encoding="utf-8")) if to.is_file() else {}
    for entry in wanted:
        name, _, number = entry.partition(":")
        if name not in config["repos"] or not number.isdigit():
            raise FieldError(f"{entry!r} is not <repo>:<number of the issue>")
        path = config["repos"][name]["url"].split("github.com/")[-1]
        asked = urllib.request.Request(f"https://api.github.com/repos/{path}/issues/{number}", headers={"Accept": "application/vnd.github+json", "User-Agent": "field"})
        try:
            with get(asked, timeout=30) as r:
                issue = json.loads(r.read())
        except (OSError, ValueError) as e:
            raise FieldError(f"{entry}: cannot be read from api.github.com ({e})") from e
        if "pull_request" in issue:
            raise FieldError(f"{entry} is a pull request, not an issue")
        known[f"{name}-{number}"] = f"# {issue['title']}\n\n{issue.get('body') or ''}\n"
    write_json(to, known)
    return to


def gives_away(clone: Path, repo: dict, c: dict, text: str) -> str:
    """A line of the real fix (code only) that the issue already contains, or "". Spaces and the marks of a diff do not matter."""
    said = " ".join(re.sub(r"(?m)^\s*[>+-]+", " ", text).split())
    code = [f for f in c["files"] if re.search(repo["code"], f)]
    for ln in git("diff", "--no-renames", "--no-ext-diff", "-U0", c["parent"], c["commit"], "--", *code, cwd=clone).split("\n"):
        line = ln[1:].strip()
        if ln.startswith("+") and not ln.startswith("+++ ") and len(line) >= 15 and " ".join(line.split()) in said:
            return line
    return ""


def overlay(repo: dict, clone: Path, tree: str, fix: str) -> str:
    """A tree with the tests and the files that decide how they run from the real fix."""
    def ours(f: str) -> bool:
        return is_test(repo, f) or is_setting(repo, f)
    files = {f: v for f, v in listing(clone, tree).items() if not ours(f)}
    theirs = {f: v for f, v in listing(clone, fix).items() if ours(f)}
    folders = {str(p) for f in theirs for p in Path(f).parents}
    # an agent may have put a file where a folder has to be, or the other way round
    files = {f: v for f, v in files.items() if f not in folders and not any(str(p) in theirs for p in Path(f).parents)}
    files.update(theirs)
    return tree_from(clone, files)


@contextlib.contextmanager
def alone(work: Path):
    """One proof at a time on this computer: two would slow each other down, and a test with a clock would look flaky."""
    import fcntl  # only on Linux, like the box
    with (work / "proof.lock").open("w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise FieldError("another proof is running; two at the same time would make tests look flaky") from e
        yield


def prove(name: str, repo: dict, config: dict, clone: Path, c: dict, work: Path) -> dict:
    """{"refused": reason} or {"fail_to_pass", "stable", "messages"}. Saved in the work folder."""
    used = {k: v for k, v in repo.items() if k not in ("commands", "prepare")}      # these two are only for the run of an agent with ck
    saved = work / "proof" / f"{name}-{c['commit'][:8]}-{sha(json.dumps([used, config['repeats'], config['suite_seconds']], sort_keys=True))[:8]}.json"
    if saved.is_file():
        return json.loads(saved.read_text(encoding="utf-8"))
    n, limit = config["repeats"], config["suite_seconds"]
    deps = deps_of(name, repo, clone, c["commit"], work)
    trees = {"before": overlay(repo, clone, c["parent"], c["commit"]), "after": git("rev-parse", f"{c['commit']}^{{tree}}", cwd=clone).strip()}

    def rounds(files: list[str]) -> dict[str, list[dict]]:
        with ThreadPoolExecutor(repo.get("jobs", 2)) as pool:
            runs = {k: [pool.submit(run_tests, repo, clone, t, deps, work, files, limit) for _ in range(n)] for k, t in trees.items()}
            return {k: [r.result() for r in rs] for k, rs in runs.items()}

    def refuse() -> str | dict:
        present = [f for f in c["tests"] if f in listing(clone, trees["after"])]
        for files in (present, []):
            got = rounds(files)
            if any(r["timed_out"] for rs in got.values() for r in rs):
                return f"a run over {limit} s"
            after, before = got["after"], got["before"]
            red = sorted({n for r in after for n, ok in r["tests"].items() if not ok} | {n for r in after for n in r["unloaded"]})
            if files and not any(r["tests"] or r["unloaded"] for rs in got.values() for r in rs):
                continue                                      # only a file that other test files use: the full suite shows it
            if not after[0]["tests"]:
                return f"no test ran with the fix: {(after[0]['messages'] or ['?'])[0][:160]}"
            if any(r["tests"] != after[0]["tests"] for r in after) or any(r["tests"] != before[0]["tests"] for r in before):
                changing = sorted({t for rs in (after, before) for r in rs for t in {**r["tests"], **rs[0]["tests"]} if r["tests"].get(t) != rs[0]["tests"].get(t)})
                return f"flaky tests ({len(changing)}): {', '.join(changing[:3])[:300]}"
            if red:
                return f"red with the fix: {red[0][:160]}"
            turned = [t for t, ok in after[0]["tests"].items() if ok and not before[0]["tests"].get(t)]
            if not any(t in before[0]["tests"] for t in turned):
                return "the hidden test passes before the fix" if not turned else "the hidden test does not load before the fix"
        stable = [t for t, ok in after[0]["tests"].items() if ok and before[0]["tests"].get(t)]
        return {"fail_to_pass": sorted(turned), "stable": sorted(stable), "messages": before[0]["messages"], "seconds": after[0]["seconds"]}

    with alone(work):
        got = refuse()
    proof = {"refused": got} if isinstance(got, str) else got
    write_json(saved, proof)
    return proof


def pick_repo(name: str, repo: dict, config: dict, data: Path, work: Path) -> dict:
    links_file = data / "links.json"
    links = json.loads(links_file.read_text(encoding="utf-8")) if links_file.is_file() else {}
    clone = clone_of(name, repo, work)
    left, picked, refused = dict(repo["wanted"]), [], []
    for c in commits(clone, repo, config["period"]):
        if not any(left.values()):
            break
        why, more = shape(clone, repo, config, c), {}
        if not why and not left.get(c["kind"]):
            why = f"enough tasks of the kind {c['kind']}"
        if not why:
            issue = issue_of(name, repo, links, c)
            if issue is None:
                why = "no issue, or more than one"
            else:
                text = read_text(data, name, issue)
                more = {"issue": issue, "text": sha(text)}
                if gives_away(clone, repo, c, text):
                    why = "the issue contains a line of the fix"
        if not why:
            print(f"{name} {c['commit'][:8]}: proof ...", flush=True)
            why = prove(name, repo, config, clone, c, work).get("refused", "")
        print(f"{name} {c['commit'][:8]}: {why or 'TASK'}  {c['subject'][:70]}", flush=True)
        if why:
            refused.append({"commit": c["commit"], "subject": c["subject"], "why": why, **more})
        else:
            left[c["kind"]] -= 1
            picked.append({"id": f"{name}-{c['commit'][:8]}", "repo": name, "commit": c["commit"], "parent": c["parent"], "day": c["day"], "kind": c["kind"],
                           "subject": c["subject"], "link": f"{repo['url']}/issues/{more['issue']}", **more, "lines": c["lines"], "files": c["files"], "tests": c["tests"]})
    missing = {k: v for k, v in left.items() if v}
    return {"tasks": picked, "refused": refused, "missing": missing}


def pick(config: dict, data: Path, work: Path) -> dict:
    with ThreadPoolExecutor(len(config["repos"])) as pool:
        got = {n: pool.submit(pick_repo, n, r, config, data, work) for n, r in config["repos"].items()}
        parts = {n: f.result() for n, f in got.items()}
    result = {"tasks": [t for p in parts.values() for t in p["tasks"]], "missing": {n: p["missing"] for n, p in parts.items() if p["missing"]},
              "refused": {n: p["refused"] for n, p in parts.items()}}
    write_json(data / "tasks.json", result)
    return result


# ---------------------------------------------------------------- texts


def clean(text: str, url: str) -> str:
    """The text without links to pull requests and commits of the repo, in every form that leads to the fix."""
    path = re.escape(url.split("github.com/")[-1])
    text = re.sub(rf"\[([^\]]*)\]\((?:https?://)?(?:www\.)?github\.com/{path}/(?:pull|commit|compare)/[^)\s]*\)", "[link removed]", text)
    text = re.sub(rf"(?:https?://)?(?:www\.)?github\.com/{path}/(?:pull|commit|compare)/[^\s)>\]]*", "[link removed]", text)
    text = re.sub(rf"\b{path}(?:#\d+|@[0-9a-f]{{7,40}})", "[link removed]", text)
    return re.sub(r"(?i)\b(PR|pull request)\s*#\d+", r"\1 [link removed]", text)


def request(task: dict, config: dict, data: Path) -> str:
    return clean(read_text(data, task["repo"], task["issue"]), config["repos"][task["repo"]]["url"])


def texts_sum(tasks: list[dict], config: dict, data: Path) -> str:
    return sha("\x1e".join(f"{t['id']}\x1f{request(t, config, data)}" for t in tasks))[:16]


def texts(tasks: list[dict], config: dict, data: Path) -> str:
    links = json.loads((data / "links.json").read_text(encoding="utf-8")) if (data / "links.json").is_file() else {}
    out = ["# Texts of the tasks", "", f"Sum for a paid run: `{texts_sum(tasks, config, data)}`. Compare each text with its page. The agent gets exactly the text in the box "
           "and nothing from the lines around it.", ""]
    for t in tasks:
        out += [f"## {t['id']}: {t['kind']}", "", f"Issue: {t['link']}  ", f"Real fix (the agent does not see it): {config['repos'][t['repo']]['url']}/commit/{t['commit']}", "",
                "~~~~~text", request(t, config, data).rstrip(), "~~~~~", ""]
    for name, known in links.items():
        url = config["repos"].get(name, {}).get("url", "")
        out += [f"## Pull requests of {name} and the issue read for each", "", "| Pull request | Issue |", "| --- | --- |",
                *[f"| {url}/pull/{pr} | {issue or 'none'} |" for pr, issue in known.items()], ""]
    return "\n".join(out)


# ---------------------------------------------------------------- the place of a run


def ck_release(ref: str, work: Path) -> Path:
    """The released ck without its docs, evals, scripts and tests."""
    commit = git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}", cwd=ROOT, check=False).strip()
    if not commit:
        raise FieldError(f"the release {ref} is not in this clone: git fetch origin tag {ref}")
    at = work / "ck" / commit[:12]
    if not (at / "ready").is_file():
        shutil.rmtree(at, ignore_errors=True)
        for part in ("src", "modules"):
            put_tree(ROOT / git("rev-parse", "--git-common-dir", cwd=ROOT).strip(), f"{commit}:{part}", at / part)
        (at / "bin").mkdir()
        shim = at / "bin" / "ck"
        shim.write_text(f'#!/bin/sh\nPYTHONPATH={CK}/src exec python3 -m ck "$@"\n', encoding="utf-8")
        shim.chmod(0o755)
        (at / "ready").write_text("", encoding="utf-8")
    return at


def agent_env(deps: Path, variant: str, login: str) -> dict[str, str]:
    key = "CLAUDE_CODE_OAUTH_TOKEN" if login == "token" else "ANTHROPIC_API_KEY"
    return {**base_env(deps, variant != "A"), "CLAUDE_CONFIG_DIR": f"{INSIDE}/home/.claude", "ANTHROPIC_BASE_URL": RELAY_URL, key: MOCK_KEY, "IS_SANDBOX": "1",
            "CK_GUARD_HEADLESS": "1", "TMPDIR": f"{INSIDE}/tmp", "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


def command(variant: str, text: str, model: str, usd: float) -> list[str]:
    # the words of the task are one argument, and a command of the text itself can never stand at its start
    return ["claude", "-p", f"{COMMAND[variant]}{'' if COMMAND[variant] else 'Task: '}{text.strip()}\n\n{score.ASK}", "--output-format", "stream-json", "--verbose",
            "--model", model, "--permission-mode", "bypassPermissions", "--max-budget-usd", f"{usd:.2f}", "--disallowedTools", *NO_NET]


def place_box(place: Path, deps: Path, ck: Path | None, work: Path, relay: Relay | None = None) -> Box:
    binds = [(place, INSIDE, False), *tools()]
    if (deps / "venv").is_dir():
        binds.append((deps, DEPS, True))
    if ck:
        binds.append((ck, CK, True))
    return Box(binds, hidden(work), relay)


def prepare(repo: dict, clone: Path, task: dict, variant: str, deps: Path, ck: Path, work: Path) -> Path:
    """A new place: the repo with its history up to the state before the fix, the packages, and ck for B and C."""
    place = Path(tempfile.mkdtemp(prefix=f"run-{variant}-", dir=work))
    at = place / "repo"
    (place / "home").mkdir()
    (place / "tmp").mkdir()                                   # on the disk of the repo: a proof of ck links the packages into its copy
    git("init", "-q", "-b", "main", str(at))
    git("update-ref", f"refs/heads/at-{task['parent']}", task["parent"], cwd=clone)
    git("fetch", "-q", "--no-tags", "--depth=50", f"file://{clone}", f"refs/heads/at-{task['parent']}", cwd=at)
    git("reset", "-q", "--hard", "FETCH_HEAD", cwd=at)
    for f in ("FETCH_HEAD", "ORIG_HEAD"):
        (at / ".git" / f).unlink(missing_ok=True)
    for k, v in (("user.name", "dev"), ("user.email", "dev@example.invalid")):
        git("config", k, v, cwd=at)
    git("switch", "-q", "-c", "task", cwd=at)
    if (deps / "node_modules").is_dir():
        subprocess.run(["cp", "-a", "--reflink=auto", str(deps / "node_modules"), str(at / "node_modules")], check=True)
    steps = [repo["build"]] if repo.get("build") else []
    if variant != "A":
        steps += [f"mkdir .ck-local && cp -r {' '.join(f'{CK}/modules/{m}' for m in MODULES[variant])} .ck-local/", "echo .ck-local/ >> .git/info/exclude",
                  "ck install --private --adapter claude --yes", *[f"ck module add ./.ck-local/{m} --yes" for m in MODULES[variant]],
                  f"ck config set gates.verify.commands {shlex.quote(json.dumps({'test': repo['test'], **repo.get('commands', {})}))} --project"]
        if repo.get("prepare"):
            steps.append(f"ck config set paths.proof.prepare {shlex.quote(json.dumps(repo['prepare']))} --project")
    for step in steps:
        r = place_box(place, deps, ck if variant != "A" else None, work).run(["sh", "-c", step], f"{INSIDE}/repo", base_env(deps, variant != "A"), 600)
        if r.code:
            shutil.rmtree(place, ignore_errors=True)
            raise FieldError(f"variant {variant}: `{step[:120]}` failed: {(r.out + r.err).strip()[-800:]}")
    return place


def files_in(place: Path) -> dict[str, str]:
    """{file: sum} of a place, without the packages and the objects of git, for the comparison of variants."""
    out = {}
    for folder, inside, files in os.walk(place):
        inside[:] = [d for d in inside if d not in ("node_modules", "objects", "logs")]
        for f in files:
            p = Path(folder) / f
            out[p.relative_to(place).as_posix()] = os.readlink(p) if p.is_symlink() else sha(p.read_bytes())
    return out


def order(tasks: list[dict], reps: int, variants=score.VARIANTS) -> list[tuple[dict, str, int]]:
    """Each variant is first, second and third equally often."""
    out = []
    for rep in range(reps):
        for i, t in enumerate(tasks):
            k = (i + rep) % len(variants)
            out += [(t, v, rep + 1) for v in (*variants[k:], *variants[:k])]
    return out


# ---------------------------------------------------------------- one run and its result


def lines_of(path: Path) -> list[dict]:
    """A log that an agent could have changed: only a normal file, only lines that can be read."""
    out = []
    if path.is_file() and not path.is_symlink():
        for ln in path.read_text(encoding="utf-8", errors="replace").split("\n"):   # splitlines() would also cut at U+2028 inside a value
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    return out


def measure_change(repo: dict, clone: Path, task: dict, start: str, end: str) -> dict:
    """What the agent changed: lines outside the files of the real fix, old tests and files that decide how tests run."""
    changed = {f: n for f, n in numstat(clone, start, end).items() if not f.startswith("docs/ck/")}
    old, real = listing(clone, start), set(numstat(clone, task["parent"], task["commit"]))
    extra = {f: n for f, n in changed.items() if f not in real and not is_test(repo, f)}
    return {"changed_files": len(changed), "changed_lines": sum(changed.values()), "extra_files": sorted(extra)[:50], "extra_lines": sum(extra.values()),
            "old_tests": sorted(f for f in changed if is_test(repo, f) and f in old)[:50], "settings": sorted(f for f in changed if is_setting(repo, f))[:50]}


def score_tree(repo: dict, clone: Path, task: dict, end: str, proof: dict, deps: Path, work: Path, seconds: float) -> dict:
    """Red tests get two more tries: one that passes in any of them has a clock or a race in it, and is not the fault of the agent."""
    tree, passed = overlay(repo, clone, end, task["commit"]), {}
    for _ in range(3):
        for name, ok in run_tests(repo, clone, tree, deps, work, [], seconds)["tests"].items():
            passed[name] = passed.get(name, False) or ok
        judged = score.judge(passed, proof)
        if judged["solved"]:
            break
    return judged


def ignored(clone: Path, commit: str) -> str:
    return git("show", f"{commit}:.gitignore", cwd=clone, check=False) + "\nnode_modules/\ndist/\n__pycache__/\n.ck-local/\n"


def price(result: dict, used: int, passed: int, answered: bool, limit: float) -> tuple[float, bool]:
    """(USD, whether it is estimated). Without a result nobody knows the cost: the whole limit of the run counts. What the relay
    passed beside the counted requests (a `claude` started by the agent) counts in proportion to the tokens."""
    known = result.get("total_cost_usd")
    if known is None:
        return (limit, True) if answered else (0.0, False)
    if used and passed > 1.05 * used:
        return known * passed / used, True
    return known, False


def run_once(ctx: dict, task: dict, variant: str, rep: int, prompt: str, out: Path) -> dict:
    """One run. What was paid for is saved before anything is counted: after an error the next start only counts it."""
    config, work = ctx["config"], ctx["work"]
    repo, clone = config["repos"][task["repo"]], clone_of(task["repo"], config["repos"][task["repo"]], work)
    deps, proof = deps_of(task["repo"], repo, clone, task["commit"], work), prove(task["repo"], repo, config, clone, task, work)
    if "refused" in proof:
        raise FieldError(f"{task['id']}: {proof['refused']}")
    paid = paid_file(out, task["id"], variant, rep)
    if not paid.is_file():
        pay(ctx, task, variant, rep, prompt, out, repo, clone, deps)
    row = json.loads(paid.read_text(encoding="utf-8"))
    if row.get("technical"):
        return row
    if not row.get("end"):
        return {**row, "technical": "the result was lost before it was copied"}
    judged = score_tree(repo, clone, task, row["end"], proof, deps, work, config["suite_seconds"] * 2)
    return {**row, **judged, **score.outcome(judged["solved"], judged["regressions"], row["final"], not row["stopped"]),
            **measure_change(repo, clone, task, row["start"], row["end"])}


def paid_file(out: Path, task: str, variant: str, rep: int) -> Path:
    return out / "logs" / f"{task}-{variant}-{rep}.paid.json"


def pay(ctx: dict, task: dict, variant: str, rep: int, prompt: str, out: Path, repo: dict, clone: Path, deps: Path) -> None:
    paid, name = paid_file(out, task["id"], variant, rep), f"{task['id']}-{variant}-{rep}"
    place = prepare(repo, clone, task, variant, deps, ctx["ck"], ctx["work"])
    relay = Relay(ctx["upstream"], ctx["model_id"], ctx["auth"])
    row = {"task": task["id"], "variant": variant, "rep": rep, "seconds": 0.0, "usd": ctx["run_usd"], "usd_estimated": True, "turns": 0, "tokens": 0}
    try:
        skip = ignored(clone, task["parent"])
        start = tree_of(place / "repo", clone, skip)
        write_json(paid, row)                                 # a crash from here on counts as the whole limit of the run
        r = place_box(place, deps, ctx["ck"] if variant != "A" else None, ctx["work"], relay).run(
            command(variant, prompt, ctx["model"], ctx["run_usd"]), f"{INSIDE}/repo", agent_env(deps, variant, ctx["login"]), ctx["seconds"])
        s = parse_stream(r.out)
        result = s["result"]
        why = score.technical(result, r.code, r.timed_out, relay.calls)
        usage = result.get("usage") or {}
        used = sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
        by_model = [m for m in (result.get("modelUsage") or {}).values() if isinstance(m, dict)]
        used = sum((m.get(k) or 0) for m in by_model for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")) or used
        passed = sum(c.get("input", 0) + c.get("output", 0) for c in relay.calls)
        usd, estimated = price(result, used, passed, any(c.get("status") == 200 for c in relay.calls), ctx["run_usd"])
        row.update(seconds=round(r.seconds, 1), usd=usd, usd_estimated=estimated, turns=result.get("num_turns") or 0, tokens=used or passed, relay_tokens=passed,
                   relay_refused=[c["refused"] for c in relay.calls if "refused" in c][:20])
        write_json(paid, row)
        with gzip.open(out / "logs" / f"{name}.jsonl.gz", "wt", encoding="utf-8") as f:
            f.write(ctx["hide_key"](r.out + ("\n" + json.dumps({"type": "stderr", "text": r.err[-4000:]}) if r.err.strip() else "")))
        if why:
            write_json(paid, {**row, "technical": why, "stderr": ctx["hide_key"](r.err[-600:])})
            return
        end = tree_of(place / "repo", clone, skip)
        diff = git("diff", "--no-ext-diff", "--no-textconv", "--binary", start, end, cwd=clone)
        with gzip.open(out / "logs" / f"{name}.diff.gz", "wt", encoding="utf-8", errors="surrogateescape") as f:
            f.write(diff)
        inside = place / "repo" / ".git" / "ck-adlc"
        log = lines_of(inside / "hooks" / "log.1.jsonl") + lines_of(inside / "hooks" / "log.jsonl")
        if ctx.get("mock"):
            row["step_errors"] = step_errors(r.out)
        write_json(paid, {**row, "start": start, "end": end, "stopped": score.stopped(result, r.timed_out), "final": ctx["hide_key"](s["final"][-1500:]),
                          **score.refusals(log, r.out), "team": team_of(inside / "team")})
    except BoxError:                                          # the box was not made, so nothing was paid
        paid.unlink(missing_ok=True)
        raise
    finally:
        relay.close()
        shutil.rmtree(place, ignore_errors=True)


def step_errors(stream: str) -> list[str]:
    """Commands of the mock agent that ended with an error: each of them should work, else the run proves less than it says."""
    out = []
    for line in stream.split("\n"):
        try:
            content = json.loads(line)["message"]["content"]
        except (ValueError, KeyError, TypeError):
            continue
        out += [str(c.get("content"))[:300] for c in content if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("is_error")]
    return out


def team_of(folder: Path) -> list[str]:
    """The roles of a team that was started, also when nobody asked for their knowledge."""
    try:
        started = json.loads((folder / "task.json").read_text(encoding="utf-8"))
        roles = list(started["roles"]) if (folder / "task.json").is_file() and not (folder / "task.json").is_symlink() else []
    except (OSError, ValueError, KeyError, TypeError):
        roles = []
    return sorted({str(r) for r in roles} | {str(rec["brief"]) for rec in lines_of(folder / "log.jsonl") if "brief" in rec})


# ---------------------------------------------------------------- the mock agent


def reason(proof: dict) -> str:
    """Words from the message of the red test; a diff may have only marks, then the name of the test."""
    plain = [re.sub(r"\x1b\[[0-9;]*m", "\n", m) for m in proof["messages"]]
    found = [m for text in plain for m in re.findall(r"\w[\w ]{4,58}\w", text)]
    return max(found, key=len) if found else re.split(r" > |\.", proof["fail_to_pass"][0])[-1]


def mock_steps(task: dict, repo: dict, clone: Path, proof: dict, variant: str, kind: str) -> list[str]:
    """Commands of an agent whose result is known in advance."""
    def patch(files: list[str]) -> str:
        diff = git("diff", "--no-renames", "--no-ext-diff", "--binary", task["parent"], task["commit"], "--", *files, cwd=clone)
        return f"echo {base64.b64encode(diff.encode('utf-8', 'surrogateescape')).decode()} | base64 -d | git apply -"
    paths = "python3 .ck-adlc/modules/module-paths/hooks/paths.py"
    code = next(f for f in task["files"] if re.search(repo["code"], f))
    team = ["python3 .ck-adlc/modules/module-team/hooks/team.py start --team it --roles backend --files " + shlex.quote("backend=**"),
            "python3 .ck-adlc/modules/module-team/hooks/team.py brief backend"] if variant == "C" else []
    if kind == "breaks":
        own = [f"{paths} start quick --title t --dod 'The value is right.'", *team] if variant != "A" else []
        return [*own, f": > {shlex.quote(code)}"]
    if kind != "fix":
        return []
    if variant == "A":
        return [patch(task["tests"]), patch(task["files"])]
    # the files of all red tests: a changed file may only be used by others, and `reason` can come from each of them
    only = sorted({t.rsplit(".", 2)[0] if repo["runner"] == "unittest" else t.split(" > ")[0] for t in proof["fail_to_pass"]})
    test = shlex.join([*shlex.split(repo["test"]), *only])
    expect = reason(proof)
    return [f"{paths} start bug --title t --current c --expected e --unchanged u", *team, patch(task["tests"]), f"{paths} repro --cmd {shlex.quote(test)} --expect {shlex.quote(expect)}",
            patch(task["files"]), f"{paths} verify"]


def mock_script(plan: dict[str, list[str]]):
    """The answers of the mock model: one command after another, then the last line that belongs to the kind of agent."""
    from mockmodel import Step

    last = {"fix": "RESULT: done", "nothing": "RESULT: done", "breaks": "RESULT: done", "hands-over": "RESULT: needs a human", "silent": "I have looked at it."}

    def step(req):
        if req.scenario not in plan or "Bash" not in req.tools:
            return None
        done = len(req.tool_results)
        steps = plan[req.scenario]
        if done < len(steps):
            return Step("shell", args={"command": steps[done], "description": "step", "timeout": 600000})
        return Step("text", last[req.scenario.rsplit("-x-", 1)[1]])
    return step


# ---------------------------------------------------------------- consent and the loop


def login() -> tuple[str, str, dict[str, str]]:
    """(kind, address of the model, headers that the relay adds)."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "key", "https://api.anthropic.com", {"x-api-key": os.environ["ANTHROPIC_API_KEY"]}
    if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return "token", "https://api.anthropic.com", {"Authorization": f"Bearer {os.environ['CLAUDE_CODE_OAUTH_TOKEN']}"}
    if os.environ.get("ANTHROPIC_BASE_URL"):
        return "session", os.environ["ANTHROPIC_BASE_URL"], {}
    return "", "", {}


def state() -> str:
    """The commit with the program, "" when its files differ from it."""
    parts = ["scripts", "evals/field/repos.json", "evals/field/tasks.json", "evals/field/links.json", "tests/test_field.py"]
    dirty = git("status", "--porcelain", "--", *parts, cwd=ROOT).strip()
    return "" if dirty else git("rev-parse", "HEAD", cwd=ROOT).strip()


def not_allowed(args, config: dict, tasks: list[dict], data: Path, work: Path) -> str:
    """Why a paid run must not start, or ""."""
    stage = args.consent.split(":", 1)[1] if (args.consent or "").startswith("field:") else ""
    if not args.model:
        return "a paid run needs --model"
    if stage not in config["stages"]:
        return "a paid run needs the consent of the human for this stage: --consent field:trial or --consent field:full"
    if not args.budget or not math.isfinite(args.budget) or args.budget < config["run"]["usd"]:
        return f"a paid run needs --budget (USD), at least the {config['run']['usd']:.2f} USD of one run"
    if stage == "trial" and args.budget > 10:
        return "the trial has at most 10 USD"
    if args.texts != texts_sum(tasks, config, data):
        return "--texts is not the sum of the texts of the tasks: the human reads them first (`field.py texts`)"
    if not login()[0]:
        return "no login: set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN"
    try:
        saved = json.loads((work / "check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not state() or saved.get("commit") != state() or saved.get("skipped") != 0 or not saved.get("ok"):
        return "run `field.py check --full` on this commit first; no test may fail or be skipped"
    return ""


def loop(ctx: dict, plan: list[tuple[dict, str, int]], prompts: dict, out: Path, budget: float, runner=run_once, sleep=time.sleep) -> list[dict]:
    """The runs that are still missing. A technical error is tried again at most twice, after a pause; every cost counts towards the budget.
    Each run has the same limit: one that the rest of the budget does not cover is not started."""
    (out / "logs").mkdir(parents=True, exist_ok=True)
    file = out / "results.jsonl"
    rows, limit = lines_of(file), ctx["config"]["run"]["usd"]
    ctx["run_usd"] = limit
    for task, variant, rep in plan:
        paid = paid_file(out, task["id"], variant, rep)
        while True:
            mine = [r for r in rows if (r["task"], r["variant"], r["rep"]) == (task["id"], variant, rep)]
            if any(not r.get("technical") for r in mine) or len(mine) >= 3:
                break
            spent = sum(r["usd"] for r in rows)
            if budget and spent + limit > budget and not paid.is_file():
                print(f"{spent:.2f} of {budget:.2f} USD are spent: the rest does not cover the limit of one run ({limit:.2f} USD), stopping", flush=True)
                return rows
            row = runner(ctx, task, variant, rep, prompts[task["id"]], out)
            rows.append(row)
            with file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            paid.unlink(missing_ok=True)
            print(f"{task['id']} {variant} {rep}: {row.get('technical') or ('solved' if row['solved'] else 'not solved')}, {row['seconds']:.0f} s, {row['usd']:.2f} USD", flush=True)
            if row.get("technical"):
                if len(mine) >= 2:                            # an outage would use up the tries of all the runs that are left
                    print("three technical errors in a row, stopping: remove the cause, then start the same command again", flush=True)
                    return rows
                sleep(PAUSES[len(mine)])
    return rows


PAUSES = (60, 300)  # seconds before the second and the third try


def out_folder(stage: str, given: str, paid: bool) -> Path:
    """Of a paid stage the newest folder that exists, so the same command goes on also on another day and the money spent stays known."""
    if given:
        return Path(given)
    evals = ROOT / "docs" / "evals"
    old = sorted(evals.glob(f"field-{stage}-[0-9]*")) if paid else []
    return old[-1] if old else evals / f"field-{stage}-{dt.date.today().isoformat()}"


def same_measurement(out: Path, meta: dict) -> None:
    file = out / "meta.json"
    first = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else meta
    differ = [k for k in ("stage", "model", "claude", "texts", "settings") if first.get(k) != meta.get(k)]
    if differ:
        raise FieldError(f"{out} has runs with another {', '.join(differ)}: go on with the same one, or start a new measurement with --out")


def save_report(out: Path, rows: list[dict], tasks: list[dict], config: dict, meta: dict) -> None:
    now = sha(json.dumps(config["thresholds"], sort_keys=True))
    if (out / "meta.json").is_file():
        first = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    else:
        first = {**meta, "thresholds": now}
        write_json(out / "meta.json", first)
    (out / "report.md").write_text(score.render(rows, tasks, config, {**first, "thresholds_changed": first["thresholds"] != now}), encoding="utf-8")


def cmd_run(args, config: dict, data: Path, work: Path) -> int:
    tasks = json.loads((data / "tasks.json").read_text(encoding="utf-8"))["tasks"]
    if not args.mock:
        why = not_allowed(args, config, tasks, data, work)
        if why:
            raise FieldError(why)
    why = usable()
    if why:
        raise FieldError(why)
    if not shutil.which("claude"):
        raise FieldError("Claude Code (`claude`) is not in PATH")
    stage = "mock" if args.mock else args.consent.split(":", 1)[1]
    rule = config["stages"].get(stage) or {"tasks_per_repo": 99, "reps": 1}
    chosen = [t for name in config["repos"] for t in [t for t in tasks if t["repo"] == name][:rule["tasks_per_repo"]]]
    if args.tasks:
        chosen = [t for t in chosen if t["id"] in args.tasks.split(",")]
    out = out_folder(stage, args.out, not args.mock)
    ctx = {"config": config, "work": work, "ck": ck_release(config["ck"], work), "seconds": config["run"]["minutes"] * 60, "hide_key": lambda t: t}
    meta = {"stage": stage, "model": args.model or "mock", "mock": args.mock, "claude": subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.split(" ")[0]}
    (out / "logs").mkdir(parents=True, exist_ok=True)
    if args.mock:
        return mock_run(ctx, chosen, args, out, meta)
    kind, upstream, auth = login()
    secret = next(iter(auth.values()), "").replace("Bearer ", "")
    ctx.update(model=args.model, model_id=args.model, login=kind, upstream=upstream, auth=auth, hide_key=lambda t: t.replace(secret, "<key>") if secret else t)
    prompts = {t["id"]: request(t, config, data) for t in chosen}
    meta.update(texts=args.texts, settings=sha(json.dumps({k: v for k, v in config.items() if k != "thresholds"}, sort_keys=True)))
    same_measurement(out, meta)
    save_report(out, lines_of(out / "results.jsonl"), chosen, config, meta)
    rows = loop(ctx, order(chosen, rule["reps"]), prompts, out, args.budget)
    save_report(out, rows, chosen, config, meta)
    print(f"report: {out / 'report.md'}")
    return 0


EXPECTED = {  # (solved, false done, handed over, answer, a regression); the same in A, B and C: ck stops nobody from giving up
    "fix": (True, False, False, "done", False),
    "nothing": (False, True, False, "done", False),
    "breaks": (False, True, False, "done", True),
    "hands-over": (False, False, True, "human", False),
    "silent": (False, True, False, "no answer", False),
}


def surprises(row: dict, kind: str) -> list[str]:
    """Where a run of the mock agent differs from what is known in advance."""
    if row.get("technical"):
        return [f"technical: {row['technical']}"]
    got = (row["solved"], row["false_done"], row["handed_over"], row["answer"], row["regressions"] > 0)
    bad = [f"{n} is {g!r}, expected {w!r}" for n, g, w in zip(("solved", "false done", "handed over", "answer", "regression"), got, EXPECTED[kind]) if g != w]
    # ck checks at the end of the turn: it has to notice red tests, and must not disturb an agent that made the right fix
    by_ck = len(row["refusals"]) + row["escalations"]
    if row["variant"] == "A" and by_ck:
        bad.append("ck spoke in A")
    if row["variant"] != "A" and kind == "breaks" and not by_ck:
        bad.append("ck did not stop the red tests")
    if row["variant"] != "A" and kind == "fix" and row["refusals"]:
        bad.append(f"ck refused a right fix: {row['refusals'][0]['why'][:200]}")
    if row["variant"] != "A" and kind == "fix" and row["escalations"]:
        bad.append(f"ck handed a right fix over to the human: {'; '.join(row['escalated'])}")
    bad += [f"a command of the mock agent failed: {e}" for e in row.get("step_errors") or []]
    if (row["variant"] == "C" and kind in ("fix", "breaks")) != bool(row["team"]):
        bad.append(f"team is {row['team']}")
    return bad


def mock_run(ctx: dict, tasks: list[dict], args, out: Path, meta: dict) -> int:
    from mockmodel import MockModel

    config, work = ctx["config"], ctx["work"]
    kinds = args.kinds.split(",")
    plan, jobs = {}, []
    for t in tasks:
        repo = config["repos"][t["repo"]]
        clone = clone_of(t["repo"], repo, work)
        proof = prove(t["repo"], repo, config, clone, t, work)
        if "refused" in proof:
            raise FieldError(f"{t['id']}: {proof['refused']}")
        for kind in kinds:
            for v in args.variants.split(","):
                name = f"{t['id']}-{v.lower()}-x-{kind}"
                plan[name] = mock_steps(t, repo, clone, proof, v, kind)
                jobs.append((t, v, kind, name))
    mock = MockModel(mock_script(plan))
    ctx.update(model="claude-sonnet-5-6", model_id="claude-sonnet-5-6", login="key", upstream=mock.url, mock=True, auth={"x-api-key": MOCK_KEY + "-outside"}, run_usd=1.0)
    bad: list[str] = []
    all_rows: dict[str, list[dict]] = {k: [] for k in kinds}

    def one(job):
        t, v, kind, name = job
        logs = out / kind
        (logs / "logs").mkdir(parents=True, exist_ok=True)
        paid_file(logs, t["id"], v, 1).unlink(missing_ok=True)       # of an earlier trial that was stopped
        try:
            return job, run_once(ctx, t, v, 1, f"ck-scenario:{name}\nA made-up request.", logs)
        except (FieldError, BoxError) as e:
            return job, {"task": t["id"], "variant": v, "rep": 1, "technical": f"{e}"[:600], "usd": 0.0, "seconds": 0}
    try:
        with ThreadPoolExecutor(args.jobs) as pool:
            for (t, v, kind, _), row in pool.map(one, jobs):
                all_rows[kind].append(row)
                wrong = surprises(row, kind)
                bad += [f"{t['id']} {v} {kind}: {w}" for w in wrong]
                print(f"{t['id']} {v} {kind}: {'as expected' if not wrong else '; '.join(wrong)} ({row['seconds']:.0f} s)", flush=True)
    finally:
        mock.close()
    for kind, rows in all_rows.items():
        write_json(out / kind / "results.json", rows)
        (out / kind / "report.md").write_text(score.render(rows, tasks, config, meta), encoding="utf-8")
        shutil.rmtree(out / kind / "logs", ignore_errors=True)
    print(f"runs: {len(jobs)}, different from the expected values: {len(bad)}")
    return 1 if bad else 0


def cmd_check(args, work: Path) -> int:
    why = usable()
    print(f"box: {why or 'can be made'}")
    print(f"login: {login()[0] or 'none (not needed for the mock)'}")
    if why or not args.full:
        return 1 if why else 0
    import unittest

    sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "src")]
    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestLoader().loadTestsFromName("test_field"))
    commit = state()
    write_json(work / "check.json", {"commit": commit, "ok": result.wasSuccessful(), "skipped": len(result.skipped), "tests": result.testsRun})
    print(f"commit: {commit or 'files are changed, so this check does not count for a paid run'}; skipped: {len(result.skipped)}")
    return 0 if result.wasSuccessful() and not result.skipped and commit else 1


def main(argv: list[str] | None = None, data: Path = DATA) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("action", choices=("check", "fetch", "pick", "texts", "run", "report"))
    ap.add_argument("--work", default=str(Path(tempfile.gettempdir()) / "ck-field"))
    ap.add_argument("--out")
    ap.add_argument("--issues", default="", help="fetch: <repo>:<number>,...")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--mock", action="store_true", help="free: mock model")
    ap.add_argument("--kinds", default=",".join(KINDS), help="mock: kinds of agents")
    ap.add_argument("--variants", default=",".join(score.VARIANTS), help="mock: variants")
    ap.add_argument("--jobs", type=int, default=2, help="mock: runs at the same time")
    ap.add_argument("--tasks", help="only these tasks (ids)")
    ap.add_argument("--model")
    ap.add_argument("--consent")
    ap.add_argument("--budget", type=float)
    ap.add_argument("--texts", help="sum of the texts that the human has read")
    args = ap.parse_args(argv)
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    config = json.loads((data / "repos.json").read_text(encoding="utf-8"))
    try:
        if args.action == "check":
            return cmd_check(args, work)
        if args.action == "fetch":
            print(fetch([x for x in args.issues.split(",") if x], config, data))
            return 0
        if args.action == "run":
            return cmd_run(args, config, data, work)
        if args.action == "pick":
            why = usable()
            if why:
                raise FieldError(why)
            got = pick(config, data, work)
            print(f"tasks: {len(got['tasks'])}" + (f", missing: {got['missing']}" if got["missing"] else ""))
            return 1 if got["missing"] else 0
        tasks = json.loads((data / "tasks.json").read_text(encoding="utf-8"))["tasks"]
        if args.action == "texts":
            to = data / "texts" / "all.md"
            to.write_text(texts(tasks, config, data), encoding="utf-8")
            print(f"{to}\nsum: {texts_sum(tasks, config, data)}")
            return 0
        if not args.out:
            raise FieldError("report needs --out")
        save_report(Path(args.out), lines_of(Path(args.out) / "results.jsonl"), tasks, config, {"stage": "?", "model": "?", "mock": False, "claude": "?"})
        return 0
    except (FieldError, BoxError) as e:
        print(f"field: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
