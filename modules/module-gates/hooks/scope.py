"""module-gates: kontrola zakresu i ochrona testów (plan działania 2.3 i 2.4, ADR-0009).

`pre-tool` (zapis i powłoka): odmowa zapisu w `scope.protectedPaths` i poza `scope.allowedPaths`,
dopisania znacznika wyłączającego test (`skip`, `xfail`, `@Disabled`…) do istniejącego pliku testów oraz
merge'a i wypchnięcia na gałąź główną (plan działania 2.7: zadanie zamyka człowiek).

`stop`: to samo dla całej zmiany (drzewo robocze i commity spoza gałęzi śledzonej):
- plik poza zakresem: od razu do człowieka (agent sam nie rozszerza zakresu);
- zmiana konfiguracji weryfikatorów (skrypty w package.json, sekcje [tool.pytest] i podobne w pyproject.toml,
  pytest.ini, jest.config, Makefile…): od razu do człowieka;
- mniej testów łącznie w zmianie albo nowy znacznik wyłączający test: blokada z drogą wyjścia;
  po limicie rund `ck hook` kieruje sprawę do człowieka.
Sprawa raz przekazana człowiekowi nie wraca przy kolejnych turach, dopóki zestaw problemów się nie zmieni
(`.git/ck-adlc/gates/ack.json`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs)/|(^|/)test_[^/]*\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$"
    r"|(Test|Tests|IT)\.(java|kt|cs|scala)$|_spec\.rb$|(^|/)conftest\.py$")
DISABLE = [
    r"@pytest\.mark\.(skip|skipif|xfail)\b", r"\bpytest\.(skip|xfail)\(", r"@unittest\.(skip|skipIf|skipUnless|"
    r"expectedFailure)\b", r"\.skipTest\(", r"\b(it|test|describe|context)\.(skip|todo|only)\(",
    r"\bx(it|test|describe)\(", r"\bf(it|describe)\(", r"@(Disabled|Ignore)\b", r"\[(Ignore|Explicit)\b",
    r"\bSkip\s*=", r"\bt\.Skip(Now|f)?\(", r"#\[ignore\]", r"(?m)^\s*skip\b\s*(['\"(]|$)",
]
TEST_DEF = re.compile(r"^\s*(async\s+)?def test|^\s*(it|test)\s*\(|@Test\b|@ParameterizedTest\b|^\s*func Test"
                      r"|#\[test\]|\[(Fact|Theory|Test|TestMethod|TestCase)\b|^\s*it\s+['\"]")
EXIT_TESTS = ("Przywróć testy w poprzednim kształcie. Jeśli test jest naprawdę błędny albo zbędny, nie zmieniaj "
              "go sam: zakończ turę raportem dla człowieka z uzasadnieniem.")
EXIT_VERIFIERS = ("Agent nie zmienia tego, czym sprawdza się jego pracę. Cofnij zmianę albo zakończ turę raportem "
                  "dla człowieka, dlaczego jest potrzebna.")
EXIT_DEPS = ("Nowa albo zmieniona zależność wymaga zgody człowieka. Nie cofaj jej sama z siebie: zakończ turę "
             "raportem, jaka zależność, po co i czy jest alternatywa bez niej.")
EXIT_SECRETS = ("Usuń sekret z pliku (zmienna środowiskowa, menedżer sekretów, .env poza gitem) i zakończ turę "
                "ponownie. Jeśli to fałszywe trafienie, nie obchodź skanu: zakończ turę raportem; wyjątek "
                "(safety.secretAllow) dodaje człowiek.")
EXIT_SCOPE = ("Zmiana wykracza poza zakres zadania. Nie rozszerzaj go sam: cofnij zmianę w tych plikach albo "
              "zakończ turę raportem dla człowieka, dlaczego są potrzebne.")


def git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def glob_re(pattern: str) -> re.Pattern:
    out, i = "", 0
    p = pattern.strip().lstrip("./").replace("\\", "/")
    while i < len(p):
        if p.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif p.startswith("**", i):
            out, i = out + ".*", i + 2
        elif p[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif p[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(p[i]), i + 1
    if p.endswith("/"):
        out += ".*"
    return re.compile(f"^{out}$")


def matches(rel: str, patterns: list[str]) -> bool:
    return any(glob_re(p).match(rel) for p in patterns if isinstance(p, str) and p.strip())


def relative(root: Path, raw: str, cwd: str) -> str | None:
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = Path(cwd) / p
    # ta sama ścieżka bywa zapisana różnie: dowiązania (/var i /private/var na macOS), krótkie nazwy 8.3 i wielkość
    # liter na Windows; porównanie i po normpath, i po realpath
    for norm in (os.path.normpath, os.path.realpath):
        a, b = os.path.normcase(norm(str(p))), os.path.normcase(norm(str(root)))
        try:
            rel = os.path.relpath(a, b)
        except ValueError:                          # inny dysk na Windows
            continue
        if rel != os.pardir and not rel.startswith(os.pardir + os.sep) and not os.path.isabs(rel):
            # wielkość liter z oryginalnej ścieżki (normcase zmienia ją na Windows)
            orig = norm(str(p))
            return Path(orig[len(orig) - len(rel):] if rel != "." else ".").as_posix()
    return None                                     # poza repo: to sprawa guarda, nie zakresu


def disable_markers(settings: dict) -> list[re.Pattern]:
    extra = [m for m in settings.get("tests.markers") or [] if isinstance(m, str)]
    out = []
    for m in DISABLE + extra:
        try:
            out.append(re.compile(m))
        except re.error:
            continue
    return out


def markers_in(text: str, markers: list[re.Pattern]) -> int:
    return sum(len(m.findall(text)) for m in markers)


def scope_problem(rel: str, settings: dict) -> str | None:
    protected = settings.get("scope.protectedPaths") or []
    allowed = settings.get("scope.allowedPaths") or ["**"]
    if matches(rel, protected):
        return f"{rel} jest chroniony (gates.scope.protectedPaths)"
    if not matches(rel, allowed):
        return f"{rel} jest poza dozwolonymi ścieżkami (gates.scope.allowedPaths)"
    return None


# ---------------------------------------------------------------- merge (2.7)

SEGMENT = re.compile(r"&&|\|\||[;|\n&]")
EXIT_MERGE = ("Merge i zmiany na gałęzi głównej robi człowiek. Wypchnij zmianę na własną gałąź i zakończ turę "
              "raportem z wynikiem weryfikatorów.")


def main_branches(root: Path, settings: dict) -> set[str]:
    out = {b for b in settings.get("merge.branches") or ["main", "master"] if isinstance(b, str)}
    head = (git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    if head.startswith("origin/"):
        out.add(head[len("origin/"):])
    return out


def _words(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def _git_args(words: list[str]) -> list[str] | None:
    """Argumenty po `git` bez opcji globalnych (`-C katalog`, `-c klucz=wartość`)."""
    while words and ("=" in words[0] and not words[0].startswith("-") or words[0] in ("sudo", "command", "env")):
        words = words[1:]
    if not words or Path(words[0]).name not in ("git", "git.exe"):
        return None
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        rest = rest[2:] if rest[0] in ("-C", "-c", "--git-dir", "--work-tree") else rest[1:]
    return rest


FORCE = {"-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror", "--all", "--delete", "-d"}


def merge_problem(command: str, root: Path, settings: dict) -> str | None:
    """deny (domyślnie): agent nie scala i nie wypycha na gałąź główną. ff-only (wyjątek projektu): tylko
    `git merge --ff-only` i push bez wymuszenia; `gh pr merge`, zwykły merge i nadpisanie historii dalej nie."""
    ff_only = settings.get("merge.agent") == "ff-only"
    branches = main_branches(root, settings)
    current = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    for segment in SEGMENT.split(command or ""):
        words = _words(segment)
        if words[:3] == ["gh", "pr", "merge"]:
            return "gh pr merge scala pull request"
        if words[:2] == ["gh", "api"] and re.search(r"/merges?\b", segment) and \
                re.search(r"(-X|--method)\s*['\"]?(PUT|POST)", segment, re.I):
            return "gh api scala gałęzie albo pull request"
        args = _git_args(words)
        if not args:
            continue
        if args[0] == "merge" and current in branches and not {"--abort", "--quit"} & set(args) \
                and not (ff_only and "--ff-only" in args):
            return f"git merge na gałęzi {current}"
        if args[0] != "push":
            continue
        opts = [a for a in args[1:] if a.startswith("-")]
        if {"--all", "--mirror"} & set(opts):
            return "git push --all/--mirror wypycha też gałąź główną"
        pos = [a for a in args[1:] if not a.startswith("-")]
        specs = pos[1:]
        if ff_only and not (FORCE & set(opts)) and not any(s.startswith("+") or s.startswith(":") for s in specs) \
                and not any(o.startswith("--force") for o in opts):
            continue
        if not specs and current in branches:
            return f"git push z gałęzi {current}"
        for spec in specs:
            dst = spec.lstrip("+").split(":")[-1]
            dst = dst[len("refs/heads/"):] if dst.startswith("refs/heads/") else dst
            if dst == "HEAD":
                dst = current
            if dst in branches:
                return f"git push na gałąź {dst}"
    return None


# ---------------------------------------------------------------- pre-tool


def pre_tool(data: dict, root: Path, settings: dict) -> dict:
    cwd = data.get("cwd") or str(root)
    if data.get("tool") == "shell":
        merge = merge_problem(data.get("command") or "", root, settings)
        if merge:
            return {"block": True, "kind": "merge", "reason": f"{merge}. " + EXIT_MERGE}
    problems = []
    for raw in data.get("paths") or []:
        rel = relative(root, raw, cwd)
        if rel is not None and scope_problem(rel, settings):
            problems.append(scope_problem(rel, settings))
    if problems:
        return {"block": True, "kind": "scope", "reason": "; ".join(problems) + ". " + EXIT_SCOPE}
    markers = disable_markers(settings)
    for raw, text in data.get("contents") or []:
        rel = relative(root, raw, cwd)
        if rel is None or not TEST_FILE.search(rel) or not (root / rel).is_file():
            continue
        try:
            old = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        new = [m.pattern for m in markers if m.search(text) and not m.search(old)]
        if new:
            return {"block": True, "kind": "tests", "reason": f"{rel}: zmiana wyłącza test (znacznik {new[0]!r}). " + EXIT_TESTS}
    return {}


# ---------------------------------------------------------------- stop


def base_ref(root: Path) -> str:
    """Baza zmiany: gałąź śledzona, a bez niej gałąź domyślna (jak w stop.py); bez żadnej z nich HEAD."""
    up = (git(root, "merge-base", "HEAD", "@{upstream}") or "").strip()
    if up:
        return up
    current = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    origin = (git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    for ref in dict.fromkeys(r for r in (origin, "origin/main", "origin/master", "main", "master") if r):
        if ref == current:
            continue
        mb = (git(root, "merge-base", "HEAD", ref) or "").strip()
        if mb:
            return mb
    return "HEAD"


def changed(root: Path, base: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(status, ścieżka) zmian względem bazy oraz pliki nieśledzone."""
    out = []
    for line in (git(root, "diff", "--name-status", "--no-renames", base) or "").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            out.append((parts[0][:1], parts[-1]))
    untracked = (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
    return out, [u for u in untracked if u]


def _defs(text: str) -> int:
    return sum(1 for ln in text.splitlines() if TEST_DEF.search(ln))


def test_problems(root: Path, base: str, files: list[tuple[str, str]], untracked: list[str],
                  settings: dict) -> list[str]:
    """Ubyło testów (łącznie we wszystkich plikach, więc przeniesienie testu nie jest problemem) albo dodany
    znacznik wyłączający test w istniejącym pliku."""
    markers = disable_markers(settings)
    found, net, lost_in = [], 0, []
    for status, rel in files:
        if not TEST_FILE.search(rel):
            continue
        if status == "D":
            gone = _defs(git(root, "show", f"{base}:{rel}") or "")
            net -= gone
            if gone:
                lost_in.append(rel)
            continue
        diff = git(root, "diff", "-U0", "--no-color", base, "--", rel) or ""
        added = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
        removed = [ln[1:] for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
        delta = _defs("\n".join(added)) - _defs("\n".join(removed))
        net += delta
        if delta < 0:
            lost_in.append(rel)
        new = markers_in("\n".join(added), markers) - markers_in("\n".join(removed), markers)
        if new > 0:
            found.append(f"{rel}: dodany znacznik wyłączający test ({new})")
    for rel in untracked:
        if TEST_FILE.search(rel):
            try:
                net += _defs((root / rel).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    if net < 0:
        found.insert(0, f"ubyło testów ({-net}): {', '.join(lost_in)}")
    return found


# ---------------------------------------------------------------- konfiguracja weryfikatorów

# Pliki, które decydują, co i jak sprawdzają weryfikatory: każda zmiana idzie do człowieka.
VERIFIER_FILE = re.compile(
    r"(^|/)(pytest\.ini|tox\.ini|setup\.cfg|\.coveragerc|jest\.config\.[cm]?[jt]s(on)?|vitest\.(config|workspace)"
    r"\.[cm]?[jt]s|\.mocharc(\.[a-z]+)?|karma\.conf\.[jt]s|phpunit\.xml(\.dist)?|\.eslintrc(\.[a-z]+)?"
    r"|eslint\.config\.[cm]?[jt]s|\.golangci\.ya?ml|\.?ruff\.toml|mypy\.ini|\.flake8|pyrightconfig\.json|biome\.json"
    r"|\.rubocop\.yml|Makefile|justfile|Taskfile\.ya?ml)$|^conftest\.py$"
    # CI uruchamia weryfikatory po stronie serwera
    r"|^\.github/workflows/|^\.gitlab-ci\.ya?ml$|^\.circleci/|^Jenkinsfile$|^azure-pipelines\.ya?ml$|^\.buildkite/"
    r"|^bitbucket-pipelines\.ya?ml$|^\.travis\.ya?ml$|^\.drone\.ya?ml$")
PYPROJECT_TOOLS = re.compile(r"^\[tool\.(pytest|ruff|mypy|pyright|coverage|flake8)\b")
PACKAGE_KEYS = ("scripts", "jest", "eslintConfig", "mocha")


def _pyproject_part(text: str) -> str:
    out, keep = [], False
    for line in text.splitlines():
        if line.startswith("["):
            keep = bool(PYPROJECT_TOOLS.match(line))
        if keep:
            out.append(line)
    return "\n".join(out)


def _package_part(text: str) -> str:
    try:
        data = json.loads(text) if text.strip() else {}      # brak pliku na bazie: pusty manifest
    except ValueError:
        return text
    return json.dumps({k: data.get(k) for k in PACKAGE_KEYS} if isinstance(data, dict) else data, sort_keys=True)


def verifier_problems(root: Path, base: str, files: list[tuple[str, str]], untracked: list[str]) -> list[str]:
    found = []
    for rel in [r for _, r in files] + untracked:
        name = rel.rsplit("/", 1)[-1]
        if VERIFIER_FILE.search(rel):
            found.append(rel)
        elif name in ("package.json", "pyproject.toml"):
            part = _package_part if name == "package.json" else _pyproject_part
            before = git(root, "show", f"{base}:{rel}") or ""
            try:
                now = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                now = ""
            if part(before) != part(now):
                found.append(f"{rel} ({'scripts' if name == 'package.json' else '[tool.*] weryfikatorów'})")
    return found


# Zależności: lockfile i pliki, które tylko je wymieniają, zmienione w całości; package.json i pyproject.toml tylko
# w sekcjach zależności. Dane obejmują wiele stosów, nie jeden projekt.
DEP_FILE = re.compile(
    r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|poetry\.lock|uv\.lock"
    r"|Pipfile(\.lock)?|pdm\.lock|requirements[\w.-]*\.(txt|in)|go\.(mod|sum)|Cargo\.(toml|lock)|Gemfile(\.lock)?"
    r"|composer\.(json|lock)|pom\.xml|build\.gradle(\.kts)?|gradle\.lockfile|libs\.versions\.toml"
    r"|packages\.lock\.json|Directory\.Packages\.props|[^/]+\.csproj|Package\.(swift|resolved)|pubspec\.(yaml|lock)"
    r"|mix\.(exs|lock)|conanfile\.(txt|py)|vcpkg\.json)$")
PACKAGE_DEPS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "overrides",
                "resolutions")
PYPROJECT_DEPS = re.compile(r"^\[(project|project\.optional-dependencies|dependency-groups"
                            r"|tool\.poetry(\.group\.[^\]]+)?\.dependencies|tool\.uv)\]")


def _pyproject_deps(text: str) -> str:
    """Sekcje zależności; z `[project]` tylko klucz `dependencies` (nazwa i wersja projektu się nie liczą)."""
    out, section, in_key = [], "", False
    for line in text.splitlines():
        if line.startswith("["):
            section = line.strip() if PYPROJECT_DEPS.match(line) else ""
            in_key = False
            continue
        if not section:
            continue
        if section != "[project]":
            out.append(line)
            continue
        key = re.match(r"^([A-Za-z][\w-]*)\s*=", line)
        if key:
            in_key = key.group(1) == "dependencies"
        if in_key:
            out.append(line)
    return "\n".join(out)


def _package_deps(text: str) -> str:
    try:
        data = json.loads(text) if text.strip() else {}      # brak pliku na bazie: pusty manifest
    except ValueError:
        return text
    return json.dumps({k: data.get(k) for k in PACKAGE_DEPS} if isinstance(data, dict) else data, sort_keys=True)


def dependency_problems(root: Path, base: str, files: list[tuple[str, str]], untracked: list[str]) -> list[str]:
    found = []
    for rel in [r for _, r in files] + untracked:
        name = rel.rsplit("/", 1)[-1]
        if DEP_FILE.search(rel):
            found.append(rel)
        elif name in ("package.json", "pyproject.toml"):
            part = _package_deps if name == "package.json" else _pyproject_deps
            before = git(root, "show", f"{base}:{rel}") or ""
            try:
                now = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                now = ""
            if part(before) != part(now):
                found.append(f"{rel} (zależności)")
    return found


def secret_problems(root: Path) -> list[str]:
    """Prawdopodobne sekrety w tym, co może trafić do commita (indeks, zmiany, nowe pliki); skaner z rdzenia `ck`,
    wyjątki z `safety.secretAllow`. Wynik bez samych sekretów: ścieżka, linia, rodzaj, odcisk."""
    try:
        from ck import config, secrets
    except ImportError:
        return []
    try:
        allow = list(config.load(root).value("safety.secretAllow") or [])
    except Exception:            # noqa: BLE001 - uszkodzone ustawienia: skan bez wyjątków
        allow = []
    try:
        return [f.text() for f in secrets.scan_commit_candidates(root, allow, "all")]
    except RuntimeError:
        return []


# SAST (R11): kod generowany przez modele ma podatności w ok. 45% zadań bezpieczeństwa (Veracode 2025), więc
# zmiana auth, wejścia i logów dostaje analizę statyczną. Narzędzie wybiera projekt (semgrep, bandit, CodeQL…).
SAST_DEFAULT = ["**/auth/**", "**/*auth*.*", "**/login*", "**/session*", "**/security/**", "**/crypto/**",
                "**/*password*", "**/*token*", "**/api/**", "**/routes/**", "**/controllers/**", "**/handlers/**",
                "**/logging/**", "**/*logger*"]
EXIT_SAST = ("Nie dodawaj narzędzia sam. Zakończ turę raportem: które pliki, i poproś człowieka o komendę SAST "
             "(`ck config set gates.verify.commands '{\"sast\": \"…\"}' --project`) albo o wyłączenie "
             "(`gates.sast.missing` = off).")


def sast_command(settings: dict) -> str:
    own = settings.get("verify.commands") or {}
    cmd = own.get("sast") if isinstance(own, dict) else None
    return cmd.strip() if isinstance(cmd, str) else ""


def sast_files(files: list[str], settings: dict) -> list[str]:
    pats = settings.get("sast.paths") or SAST_DEFAULT
    return sorted({f for f in files if not TEST_FILE.search(f) and matches(f, pats)})


def ack_path(root: Path) -> Path | None:
    rel = (git(root, "rev-parse", "--git-path", "ck-adlc/gates/ack.json") or "").strip()
    return (root / rel) if rel else None


def acked(root: Path, kind: str, problems: list[str]) -> tuple[bool, str]:
    key = hashlib.sha256("\n".join(sorted(problems)).encode()).hexdigest()
    p = ack_path(root)
    try:
        return bool(p and json.loads(p.read_text(encoding="utf-8")).get(kind) == key), key
    except (OSError, ValueError):
        return False, key


def remember(root: Path, kind: str, key: str) -> None:
    p = ack_path(root)
    if not p:
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[kind] = key
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(json.dumps(data).encode("utf-8"))
    except OSError:
        pass


def stop(data: dict, root: Path, settings: dict) -> dict:
    base = base_ref(root)
    files, untracked = changed(root, base)
    out_of_scope = [p for p in [r for _, r in files] + untracked
                    if scope_problem(p, settings)]
    if out_of_scope:
        seen, key = acked(root, "scope", out_of_scope)
        if not seen:
            remember(root, "scope", key)
            shown = ", ".join(out_of_scope[:10]) + (f" (i {len(out_of_scope) - 10} więcej)"
                                                     if len(out_of_scope) > 10 else "")
            return {"escalate": True, "kind": "scope", "reason": f"pliki poza zakresem: {shown}. " + EXIT_SCOPE}
    configs = verifier_problems(root, base, files, untracked)
    if configs:
        seen, key = acked(root, "verifiers", configs)
        if not seen:
            remember(root, "verifiers", key)
            return {"escalate": True, "kind": "verifiers", "reason": "zmieniona konfiguracja weryfikatorów: " + ", ".join(configs)
                    + ". " + EXIT_VERIFIERS}
    if settings.get("scope.dependencies", "ask") == "ask":
        deps = dependency_problems(root, base, files, untracked)
        if deps:
            seen, key = acked(root, "deps", deps)
            if not seen:
                remember(root, "deps", key)
                return {"escalate": True, "kind": "deps", "reason": "zmienione zależności: " + ", ".join(deps[:10]) + ". " + EXIT_DEPS}
    if settings.get("sast.missing", "ask") == "ask" and not sast_command(settings):
        hits = sast_files([r for _, r in files] + untracked, settings)
        if hits:
            seen, key = acked(root, "sast", hits)
            if not seen:
                remember(root, "sast", key)
                return {"escalate": True, "kind": "sast", "reason": "zmiana w ścieżkach auth, wejścia albo logów ("
                        + ", ".join(hits[:8]) + "), a projekt nie ma weryfikatora SAST. " + EXIT_SAST}
    leaks = secret_problems(root)
    if leaks:
        seen, key = acked(root, "secrets", leaks)
        if not seen:
            if int(data.get("attempt") or 1) > int(data.get("max_attempts") or 2):
                remember(root, "secrets", key)
            shown = "; ".join(leaks[:10]) + (f" (i {len(leaks) - 10} więcej)" if len(leaks) > 10 else "")
            return {"block": True, "kind": "secrets", "reason": f"prawdopodobne sekrety w zmianie: {shown}. " + EXIT_SECRETS}
    problems = test_problems(root, base, files, untracked, settings)
    if problems:
        seen, key = acked(root, "tests", problems)
        if seen:
            return {}
        if int(data.get("attempt") or 1) > int(data.get("max_attempts") or 2):
            remember(root, "tests", key)              # ck hook przekazuje teraz sprawę człowiekowi
        return {"block": True, "kind": "tests", "reason": "osłabione testy: " + "; ".join(problems) + ". " + EXIT_TESTS}
    return {}


def record_review(argv: list[str]) -> int:
    """`scope.py review --verdict ok|important [--important N]`: werdykt recenzenta do dziennika hooków rdzenia
    (`ck info --stats` liczy weta recenzenta); lokalnie, nic nie jest wysyłane."""
    import argparse

    ap = argparse.ArgumentParser(prog="scope.py review")
    ap.add_argument("--verdict", choices=["ok", "important"], required=True)
    ap.add_argument("--important", type=int, default=0, help="liczba uwag Important")
    args = ap.parse_args(argv)
    root = Path((git(Path.cwd(), "rev-parse", "--show-toplevel") or ".").strip() or ".")
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/hooks/log.jsonl") or "").strip()
    path = Path(out or ".git/ck-adlc/hooks/log.jsonl")
    path = path if path.is_absolute() else root / path
    rec = {"t": int(time.time()), "event": "module", "module": "module-gates", "action": "review",
           "verdict": args.verdict, "important": max(args.important, 1 if args.verdict == "important" else 0)}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"nie mogę zapisać werdyktu: {e}", file=sys.stderr)
        return 1
    print(f"Zapisano werdykt recenzji: {args.verdict}.")
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "review":
        return record_review(sys.argv[2:])
    data = json.load(sys.stdin)
    root = Path(data["root"])
    settings = data.get("settings") or {}
    res = pre_tool(data, root, settings) if data.get("event") == "pre-tool" else stop(data, root, settings)
    if res:
        print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
