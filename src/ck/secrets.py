"""Skan sekretów (plan, sekcja 11; z `tf` `core/hooks/scan_secrets.py`).

Skanuje tylko to, co wchodzi: linie dodane w commicie (`--staged`, hook `pre-commit`), w zakresie commitów
(`--since <ref>`, CI) albo treść zapisywaną przez agenta (`ck guard paths`). Istniejące linie nie blokują
pracy. Wynik nigdy nie zawiera samego sekretu: ścieżka, linia, rodzaj i odcisk (`sha256:` z 16 znaków).

Wyjątki (fałszywe trafienia) są tylko w ustawieniach projektu albo organizacji, `safety.secretAllow`:
odcisk (`sha256:…`) albo wzorzec ścieżki (`tests/fixtures/**`). Osoba nie dodaje wyjątków, a skanu nie da się
wyłączyć (`safety.secretScan` jest stałe).
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ck.fsutil import sha256

RULES = [
    ("klucz AWS", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("klucz prywatny", r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP |ENCRYPTED )?PRIVATE KEY( BLOCK)?-----"),
    ("token GitHub", r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    ("token Slack", r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    ("klucz API Anthropic", r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"),
    ("klucz API (styl OpenAI)", r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}\b"),
    ("klucz API Google", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("klucz Stripe (live)", r"\b(sk|rk)_live_[0-9a-zA-Z]{20,}\b"),
    ("token npm", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("token PyPI", r"\bpypi-AgE[A-Za-z0-9_-]{40,}"),
    ("JWT", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ("token GitLab", r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    ("webhook Slack", r"https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]{20,}"),
    ("klucz konta Azure Storage", r"\bAccountKey=[A-Za-z0-9+/=]{40,}"),
    ("hasło w adresie URL",
     r"\b[a-z][a-z0-9+.-]*://[^\s:/@'\"]+:[^\s@/'\"]{6,}@(?!(localhost|127\.0\.0\.1|0\.0\.0\.0|host\.docker\.internal)\b)"
     r"[^\s'\"]+"),
    # Nazwa klucza z hasłem albo sekretem (także z przedrostkiem: DB_PASSWORD, AWS_SECRET_ACCESS_KEY, spring.x.password)
    # i wartość: w cudzysłowie dowolna od 12 znaków; bez cudzysłowu (.env, YAML, .properties) od 12 znaków z literą
    # i cyfrą, bez nawiasów i bez adresu (to zwykle wywołanie albo odwołanie, nie sekret).
    ("hasło albo sekret w kodzie",
     r"(?i)(?<![\w.-])[\w.-]*(password|passwd|pwd|haslo|hasło|secret|api[_-]?key|access[_-]?key|access[_-]?token|"
     r"auth[_-]?token|client[_-]?secret|private[_-]?key)[\w.-]*['\"]?\s*[:=]\s*"
     r"(['\"][^'\"\s]{12,}['\"]|(?![a-z][a-z0-9+.-]*://)(?=[^\s'\"]*\d)(?=[^\s'\"]*[A-Za-z])[^\s'\"(){}<>,;]{12,}(?=\s|$|#))"),
]
_RULES = [(label, re.compile(rx)) for label, rx in RULES]
GENERIC = RULES[-1][0]
# Klucze, które tylko nazywają albo wskazują sekret (secretName, password_file, api_key_env, token_url).
NOT_SECRET_KEY = re.compile(r"(?i)^[\w.-]*?(name|ref|id|file|path|length|len|hint|url|uri|arn|type|env|var|header|"
                            r"field|prefix|policy|version|count)['\"]?\s*[:=]")
PLACEHOLDER = re.compile(r"(?i)(example|changeme|change_me|placeholder|your[_-]|xxx|dummy|test|fake|<|\$\{|"
                         r"process\.env|os\.environ)")
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".jar", ".woff", ".woff2"}
MAX_LINE = 10_000                     # linie dłuższe (zminifikowane pliki) są skanowane tylko do tej długości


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
    """`lines`: pary (numer linii, tekst). Zwraca trafienia bez wyjątków z `allow`."""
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
    """Tekst z sekretami zastąpionymi znacznikiem (np. wyjście testów przed pokazaniem go modelowi)."""
    def repl(label: str):
        def sub(m: re.Match) -> str:
            value = m.group(0)
            if PLACEHOLDER.search(value) or (label == GENERIC and NOT_SECRET_KEY.search(value)):
                return value
            return f"<ukryty sekret: {label}>"
        return sub
    for label, rx in _RULES:
        text = rx.sub(repl(label), text)
    return text


def _path_allowed(path: str, allow: list[str]) -> bool:
    p = path.replace("\\", "/")
    return any(not a.startswith("sha256:") and (fnmatch.fnmatchcase(p, a) or fnmatch.fnmatchcase(p, a.rstrip("/") + "/*"))
               for a in allow)


# ---------------------------------------------------------------- linie dodane w gicie

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _unquote(name: str) -> str:
    """Ścieżka z nagłówka diffa; git cytuje nazwy z nietypowymi znakami jak w C."""
    if not (name.startswith('"') and name.endswith('"')):
        return name
    raw = name[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
    return raw.encode("latin-1", "replace").decode("utf-8", "replace")


def added_lines(diff: str) -> dict[str, list[tuple[int, str]]]:
    """Linie dodane w diffie (`-U0`), z numerami w nowej wersji pliku."""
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
        raise RuntimeError((r.stderr.strip().splitlines() or ["git diff: błąd"])[-1])
    return r.stdout


def scan_staged(root: Path, allow: list[str] | None = None) -> list[Finding]:
    return _scan_diff(_diff(root, ["--cached"]), allow)


def scan_commit_candidates(root: Path, allow: list[str] | None = None, scope: str = "all") -> list[Finding]:
    """To, co może trafić do najbliższego commita, dla guarda poleceń (Gemini CLI wyłącza hooki gita).
    `scope`: `index` (sam indeks), `tracked` (też zmiany w plikach śledzonych, `commit -a`), `all` (też nowe pliki
    bez ignorowanych, gdy w tym samym poleceniu jest `git add`)."""
    found = _scan_diff(_diff(root, ["--cached"]), allow)
    if scope in ("tracked", "all"):
        found += _scan_diff(_diff(root, []), allow)
    if scope == "all":
        r = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", "ls-files", "--others",
                            "--exclude-standard", "-z"], capture_output=True, check=False)
        if r.returncode != 0:
            raise RuntimeError("git ls-files: błąd")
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
        raise RuntimeError(f"niepoprawna wersja: {ref}")
    return _scan_diff(_diff(root, [f"{ref}...HEAD", "--"]), allow)


# Plik .env w commicie to sekret sam w sobie (wzory: .env.example, .env.sample, .env.template, .env.dist).
ENV_FILE = re.compile(r"(^|/)\.env(\.(?!(example|sample|template|dist)$)[\w.-]+)?$", re.I)


def env_file(path: str) -> Finding:
    return Finding(path, 1, "plik .env (zmienne z sekretami; do repo tylko .env.example)", fingerprint(path))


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
        "Usuń sekret i czytaj wartość ze zmiennej środowiskowej. Prawdziwy sekret, który trafił do pliku, trzeba "
        "unieważnić i wygenerować nowy (rotacja).",
        "Fałszywe trafienie: dopisz odcisk albo ścieżkę do safety.secretAllow w adlc.config.json "
        f"(np. \"{findings[0].fingerprint}\") i przekaż zmianę do review.",
    ]
