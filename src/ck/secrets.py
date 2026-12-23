"""Secret scan (plan, section 11; from `tf` `core/hooks/scan_secrets.py`).

Scans only what comes in: lines added in a commit (`--staged`, the `pre-commit` hook), in a commit range
(`--since <ref>`, CI) or content written by the agent (`ck guard paths`). Existing lines do not block
work. The result never contains the secret itself: path, line, kind and fingerprint (`sha256:` plus 16 characters).

Exceptions (false positives) exist only in the project or organization settings, `safety.secretAllow`:
a fingerprint (`sha256:…`) or a path pattern (`tests/fixtures/**`). A person does not add exceptions, and the scan
cannot be disabled (`safety.secretScan` is fixed).
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ck.fsutil import sha256

RULES = [
    ("AWS key", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("private key", r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP |ENCRYPTED )?PRIVATE KEY( BLOCK)?-----"),
    ("GitHub token", r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    ("Slack token", r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    ("Anthropic API key", r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"),
    ("API key (OpenAI style)", r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}\b"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("Stripe key (live)", r"\b(sk|rk)_live_[0-9a-zA-Z]{20,}\b"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("PyPI token", r"\bpypi-AgE[A-Za-z0-9_-]{40,}"),
    ("JWT", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    ("Slack webhook", r"https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]{20,}"),
    ("Azure Storage account key", r"\bAccountKey=[A-Za-z0-9+/=]{40,}"),
    ("password in a URL",
     r"\b[a-z][a-z0-9+.-]*://[^\s:/@'\"]+:[^\s@/'\"]{6,}@(?!(localhost|127\.0\.0\.1|0\.0\.0\.0|host\.docker\.internal)\b)"
     r"[^\s'\"]+"),
    # A key name with a password or secret (also with a prefix: DB_PASSWORD, AWS_SECRET_ACCESS_KEY, spring.x.password)
    # and a value: in quotes any from 12 characters; without quotes (.env, YAML, .properties) from 12 characters with
    # a letter and a digit, without brackets and not an address (usually a call or a reference, not a secret).
    ("password or secret in code",
     r"(?i)(?<![\w.-])[\w.-]*(password|passwd|pwd|haslo|hasło|secret|api[_-]?key|access[_-]?key|access[_-]?token|"
     r"auth[_-]?token|client[_-]?secret|private[_-]?key)[\w.-]*['\"]?\s*[:=]\s*"
     r"(['\"][^'\"\s]{12,}['\"]|(?![a-z][a-z0-9+.-]*://)(?=[^\s'\"]*\d)(?=[^\s'\"]*[A-Za-z])[^\s'\"(){}<>,;]{12,}(?=\s|$|#))"),
]
_RULES = [(label, re.compile(rx)) for label, rx in RULES]
GENERIC = RULES[-1][0]
# Keys that only name or point to a secret (secretName, password_file, api_key_env, token_url).
NOT_SECRET_KEY = re.compile(r"(?i)^[\w.-]*?(name|ref|id|file|path|length|len|hint|url|uri|arn|type|env|var|header|"
                            r"field|prefix|policy|version|count)['\"]?\s*[:=]")
PLACEHOLDER = re.compile(r"(?i)(example|changeme|change_me|placeholder|your[_-]|xxx|dummy|test|fake|<|\$\{|"
                         r"process\.env|os\.environ)")
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".jar", ".woff", ".woff2"}
MAX_LINE = 10_000                     # longer lines (minified files) are scanned only up to this length


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    fingerprint: str

    def text(self) -> str:
        return f"{self.path}:{self.line}: {self.rule} ({self.fingerprint})"


def fingerprint(value: str) -> str:
    return "sha256:" + sha256(value.encode("utf-8"))[:16]


def scan_lines(path: str, lines, allow: list[str] | None = None) -> list[Finding]:
    """`lines`: pairs (line number, text). Returns hits without the exceptions from `allow`."""
    if Path(path).suffix.lower() in SKIP_EXT:
        return []
    allow = allow or []
    if _path_allowed(path, allow):
        return []
    out = []
    for lineno, line in lines:
        line = line[:MAX_LINE]
        for label, rx in _RULES:
            for m in rx.finditer(line):
                value = m.group(0)
                if PLACEHOLDER.search(value) or (label == GENERIC and NOT_SECRET_KEY.search(value)):
                    continue
                fp = fingerprint(value)
                if fp not in allow:
                    out.append(Finding(path, lineno, label, fp))
    return out


def scan_text(path: str, text: str, allow: list[str] | None = None) -> list[Finding]:
    return scan_lines(path, enumerate(text.splitlines(), 1), allow)


def mask(text: str) -> str:
    """Text with secrets replaced by a marker (e.g. test output before it is shown to the model)."""
    def repl(label: str):
        def sub(m: re.Match) -> str:
            value = m.group(0)
            if PLACEHOLDER.search(value) or (label == GENERIC and NOT_SECRET_KEY.search(value)):
                return value
            return f"<hidden secret: {label}>"
        return sub
    for label, rx in _RULES:
        text = rx.sub(repl(label), text)
    return text


def _path_allowed(path: str, allow: list[str]) -> bool:
    p = path.replace("\\", "/")
    return any(not a.startswith("sha256:") and (fnmatch.fnmatchcase(p, a) or fnmatch.fnmatchcase(p, a.rstrip("/") + "/*"))
               for a in allow)


# ---------------------------------------------------------------- lines added in git

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _unquote(name: str) -> str:
    """Path from a diff header; git quotes names with unusual characters as in C."""
    if not (name.startswith('"') and name.endswith('"')):
        return name
    raw = name[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
    return raw.encode("latin-1", "replace").decode("utf-8", "replace")


def added_lines(diff: str) -> dict[str, list[tuple[int, str]]]:
    """Lines added in a diff (`-U0`), with numbers in the new version of the file."""
    files: dict[str, list[tuple[int, str]]] = {}
    current, lineno = None, 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[4:]
            current = None if name == "/dev/null" else _unquote(name)
            if current is not None:
                current = current[2:] if current.startswith(("b/", '"b/')) else current
                files.setdefault(current, [])
        elif line.startswith("@@"):
            m = _HUNK.match(line)
            lineno = int(m.group(1)) if m else 0
        elif line.startswith("+") and current is not None:
            files[current].append((lineno, line[1:]))
            lineno += 1
    return files


def _diff(root: Path, args: list[str]) -> str:
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff",
                        "--unified=0", "--diff-filter=ACMR", "--src-prefix=a/", "--dst-prefix=b/", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if r.returncode != 0:
        raise RuntimeError((r.stderr.strip().splitlines() or ["git diff: error"])[-1])
    return r.stdout


def scan_staged(root: Path, allow: list[str] | None = None) -> list[Finding]:
    return _scan_diff(_diff(root, ["--cached"]), allow)


def scan_commit_candidates(root: Path, allow: list[str] | None = None, scope: str = "all") -> list[Finding]:
    """What may go into the next commit, for the command guard (Gemini CLI disables git hooks).
    `scope`: `index` (only the index), `tracked` (also changes in tracked files, `commit -a`), `all` (also new files
    except ignored ones, when the same command contains `git add`)."""
    found = _scan_diff(_diff(root, ["--cached"]), allow)
    if scope in ("tracked", "all"):
        found += _scan_diff(_diff(root, []), allow)
    if scope == "all":
        r = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", "ls-files", "--others",
                            "--exclude-standard", "-z"], capture_output=True, check=False)
        if r.returncode != 0:
            raise RuntimeError("git ls-files: error")
        new = [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]
        found += scan_files(root, [str(root / p) for p in new], allow)
        found += [env_file(p) for p in new if ENV_FILE.search(p) and not _path_allowed(p, allow or [])]
    seen, out = set(), []
    for f in found:
        key = (f.path, f.line, f.fingerprint)
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def scan_since(root: Path, ref: str, allow: list[str] | None = None) -> list[Finding]:
    if ref.startswith("-"):
        raise RuntimeError(f"invalid revision: {ref}")
    return _scan_diff(_diff(root, [f"{ref}...HEAD", "--"]), allow)


# A .env file in a commit is a secret in itself (templates: .env.example, .env.sample, .env.template, .env.dist).
ENV_FILE = re.compile(r"(^|/)\.env(\.(?!(example|sample|template|dist)$)[\w.-]+)?$", re.I)


def env_file(path: str) -> Finding:
    return Finding(path, 1, ".env file (variables with secrets; only .env.example goes to the repo)", fingerprint(path))


def _scan_diff(diff: str, allow: list[str] | None) -> list[Finding]:
    out = []
    for path, lines in added_lines(diff).items():
        out += scan_lines(path, lines, allow)
        if ENV_FILE.search(path) and not _path_allowed(path, allow or []) and fingerprint(path) not in (allow or []):
            out.append(env_file(path))
    return out


def scan_files(root: Path, paths: list[str], allow: list[str] | None = None) -> list[Finding]:
    out = []
    for p in paths:
        fp = Path(p) if Path(p).is_absolute() else Path.cwd() / p
        try:
            rel = fp.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = Path(p).as_posix()
        try:
            if fp.stat().st_size > 5_000_000:
                continue
            text = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        out += scan_text(rel, text, allow)
    return out


def advice(findings: list[Finding]) -> list[str]:
    return [
        "Remove the secret and read the value from an environment variable. A real secret that got into a file must be "
        "revoked and a new one generated (rotation).",
        "False positive: add the fingerprint or path to safety.secretAllow in adlc.config.json "
        f"(e.g. \"{findings[0].fingerprint}\") and send the change for review.",
    ]
