"""`ck init`: fakty o repo dla `/ck:init` i sekcja projektu w `AGENTS.md`.

Fakty są deterministyczne: tylko pliki i `git log`, bez sieci, bez modelu, niczego nie uruchamiają.
Agent w `/ck:init` czyta je (`ck init --facts --json`), dokłada to, co widzi w kodzie, i proponuje sekcję
projektu; po zgodzie człowieka zapisuje ją `ck init --section PLIK`. Sekcja leży między własnymi znacznikami,
więc ponowne `/ck:init` pokazuje różnice, a `ck uninstall` jej nie rusza (to wiedza zespołu, nie harness).

Wykrywanie komend przeniesione z `tf` (`core/factory/knowledge/project.py`, rejestr transferu).
"""

from __future__ import annotations

import difflib
import json
import re
import subprocess
from pathlib import Path

from ck import blocks, secrets
from ck.fsutil import read_text

PROJECT_BEGIN, PROJECT_END = "<!-- ck-project:begin -->", "<!-- ck-project:end -->"
SECTION_FILE = "AGENTS.md"
SECTION_MAX_LINES = 80

KINDS = ("test", "lint", "typecheck", "build")
NO_TEST = re.compile(r"no test specified|^\s*exit 1\s*$", re.I)
LOCKFILES = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb", "uv.lock", "poetry.lock",
             "Pipfile.lock", "go.sum", "Cargo.lock", "composer.lock", "Gemfile.lock", "gradle.lockfile",
             "packages.lock.json")
CI_FILES = (".gitlab-ci.yml", "Jenkinsfile", "azure-pipelines.yml", "bitbucket-pipelines.yml", ".circleci/config.yml",
            ".travis.yml")
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "GEMINI.md", ".github/copilot-instructions.md",
                ".cursorrules", ".windsurfrules")
WORKSPACES = (("pnpm-workspace.yaml", "pnpm workspaces"), ("nx.json", "Nx"), ("turbo.json", "Turborepo"),
              ("lerna.json", "Lerna"), ("go.work", "Go workspace"), ("rush.json", "Rush"))
STYLE_FILES = (".editorconfig", ".prettierrc", ".prettierrc.json", "prettier.config.js", "eslint.config.js",
               "eslint.config.mjs", ".eslintrc.json", ".eslintrc.js", "ruff.toml", ".flake8", "mypy.ini",
               "pyrightconfig.json", "tsconfig.json", "biome.json", ".golangci.yml", "rustfmt.toml", ".rubocop.yml",
               ".pre-commit-config.yaml", "commitlint.config.js", ".commitlintrc.json")
DOCS = ("README.md", "CONTRIBUTING.md", "ARCHITECTURE.md", "docs", "docs/adr", "doc/adr", "adr")
SKIP_DIRS = {"node_modules", "dist", "build", "out", "target", "vendor", "coverage", "__pycache__", "venv"}
CONVENTIONAL = re.compile(r"^(feat|fix|docs|style|refactor|perf|test|tests|build|ci|chore|revert)(\([^)]*\))?!?: \S")


# ---------------------------------------------------------------- komendy (z tf)

def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")      # -sig: package.json z BOM (Windows)
    except OSError:
        return ""


def _json(path: Path) -> dict:
    try:
        data = json.loads(_read(path))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _node(root: Path) -> dict:
    if not (root / "package.json").is_file():
        return {}
    pkg = _json(root / "package.json")
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    declared = str(pkg.get("packageManager") or "").split("@")[0]
    pm = declared if declared in ("npm", "pnpm", "yarn", "bun") else \
        next((name for lock, name in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lock", "bun"),
                                      ("bun.lockb", "bun")) if (root / lock).is_file()), "npm")
    out = {"_source": "package.json"}
    run = {"npm": "npx", "pnpm": "pnpm exec", "yarn": "yarn", "bun": "bunx"}[pm]
    for f, tool in (("nx.json", "nx run-many -t {}"), ("turbo.json", "turbo run {}")):
        if (root / f).is_file():
            # monorepo: zadania przez narzędzie monorepo, gdy package.json w korzeniu ich nie ma
            for kind in ("test", "lint", "build"):
                if not isinstance(scripts.get(kind), str):
                    out[kind] = f"{run} {tool.format(kind)}"
            out["_source"] = f
            break
    if isinstance(scripts.get("test"), str) and not NO_TEST.search(scripts["test"]):
        out["test"] = f"{pm} test"
    for kind, names in (("lint", ("lint",)), ("typecheck", ("typecheck", "type-check", "types", "tsc")),
                        ("build", ("build",))):
        name = next((n for n in names if isinstance(scripts.get(n), str)), None)
        if name:
            out[kind] = f"{pm} run {name}"
    return out


def _python(root: Path) -> dict:
    pyproject = _read(root / "pyproject.toml")
    reqs = "".join(_read(p) for p in sorted(root.glob("requirements*.txt")))
    test_dir = next((d for d in ("tests", "test") if (root / d).is_dir() and any((root / d).glob("test*.py"))), None)
    if not pyproject and not reqs and not (root / "setup.py").is_file() and not (root / "pytest.ini").is_file() \
            and test_dir is None:
        return {}
    known = pyproject + reqs
    def has(name: str) -> bool:
        # cała nazwa pakietu (mypy-boto3-s3 to nie mypy); pytest-cov i inne wtyczki oznaczają pytest
        tail = r"(?![\w])" if name == "pytest" else r"(?![\w-])"
        return re.search(rf"(?<![\w.-]){name}{tail}", known, re.I) is not None
    req = sorted(root.glob("requirements*.txt"))
    out: dict = {"_source": "pyproject.toml" if pyproject else req[0].name if req else
                 next((f for f in ("setup.py", "pytest.ini") if (root / f).is_file()), f"{test_dir}/test*.py")}
    run = "uv run " if (root / "uv.lock").is_file() else \
        ("poetry run " if (root / "poetry.lock").is_file() or "[tool.poetry]" in pyproject else "")
    if has("pytest") or (root / "pytest.ini").is_file():
        out["test"] = f"{run}pytest" if run else "python -m pytest"
    elif test_dir:
        # samo `-m unittest` znajduje tylko pakiety: tests/ bez __init__.py nie uruchomi niczego
        cmd = "python -m unittest" if (root / test_dir / "__init__.py").is_file() \
            else f"python -m unittest discover -s {test_dir}"
        out["test"] = f"{run}{cmd}"
    if has("ruff") or (root / "ruff.toml").is_file():
        out["lint"] = f"{run}ruff check ."
    elif has("flake8") or (root / ".flake8").is_file():
        out["lint"] = f"{run}flake8"
    if has("mypy") or (root / "mypy.ini").is_file():
        out["typecheck"] = f"{run}mypy ."
    elif has("pyright") or (root / "pyrightconfig.json").is_file():
        out["typecheck"] = f"{run}pyright"
    return out


def _go(root: Path) -> dict:
    src = next((f for f in ("go.mod", "go.work") if (root / f).is_file()), None)
    if not src:
        return {}
    return {"_source": src, "test": "go test ./...", "lint": "go vet ./...", "build": "go build ./..."}


def _rust(root: Path) -> dict:
    if not (root / "Cargo.toml").is_file():
        return {}
    return {"_source": "Cargo.toml", "test": "cargo test", "lint": "cargo clippy", "build": "cargo build"}


def _java(root: Path) -> dict:
    if (root / "pom.xml").is_file():
        mvn = "./mvnw" if (root / "mvnw").is_file() else "mvn"
        return {"_source": "pom.xml", "test": f"{mvn} -q test", "build": f"{mvn} -q -DskipTests package"}
    gradle_file = next((f for f in ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")
                        if (root / f).is_file()), None)
    if gradle_file:
        gradle = "./gradlew" if (root / "gradlew").is_file() else "gradle"
        return {"_source": gradle_file, "test": f"{gradle} test", "build": f"{gradle} build -x test"}
    return {}


def _dotnet(root: Path) -> dict:
    found = next((p for pattern in ("*.sln", "*.slnx", "src/*.sln", "src/*.slnx", "*.csproj", "*/*.csproj")
                  for p in sorted(root.glob(pattern))), None)
    if not found:
        return {}
    return {"_source": found.relative_to(root).as_posix(), "test": "dotnet test", "build": "dotnet build"}


def _make(root: Path) -> dict:
    targets = set(re.findall(r"^([A-Za-z][\w-]*)\s*:(?!=)", _read(root / "Makefile"), re.M))
    out = {k: f"make {k}" for k in KINDS if k in targets}
    return {"_source": "Makefile", **out} if out else {}


FAMILIES = (("Node", _node), ("Python", _python), ("Go", _go), ("Rust", _rust), ("Java", _java),
            (".NET", _dotnet), ("Makefile", _make))


# ---------------------------------------------------------------- fakty

def _git(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def commit_style(root: Path, limit: int = 100) -> dict:
    subjects = [s for s in _git(root, "log", f"-n{limit}", "--no-merges", "--format=%s").splitlines() if s.strip()]
    conventional = sum(1 for s in subjects if CONVENTIONAL.match(s))
    return {"sampled": len(subjects), "conventional": conventional,
            "style": "brak commitów" if not subjects else
            "Conventional Commits" if conventional >= 0.8 * len(subjects) else
            "częściowo Conventional Commits" if conventional >= 0.3 * len(subjects) else "dowolny",
            "examples": subjects[:5]}


def structure(root: Path) -> dict:
    tracked = _git(root, "-c", "core.quotePath=false", "ls-files").splitlines()
    top: dict[str, int] = {}
    for rel in tracked:
        head = rel.split("/", 1)[0] if "/" in rel else None
        if head and not head.startswith(".") and head not in SKIP_DIRS:
            top[head] = top.get(head, 0) + 1
    pkg = _json(root / "package.json")
    workspaces = [name for f, name in WORKSPACES if (root / f).is_file()]
    if pkg.get("workspaces"):
        workspaces.insert(0, "npm/yarn workspaces")
    if "[workspace]" in _read(root / "Cargo.toml"):
        workspaces.append("Cargo workspace")
    return {"trackedFiles": len(tracked), "topDirs": dict(sorted(top.items(), key=lambda kv: -kv[1])[:15]),
            "workspaces": workspaces}


# Dokumenty domeny (R11): reguły biznesu, słownik, kontekst ograniczony. Specyfikacja zmiany odwołuje się do nich.
DOMAIN_GLOBS = ("DOMAIN.md", "DOMENA.md", "CONTEXT.md", "GLOSSARY.md", "docs/domena*.md", "docs/domain*.md",
                "docs/domena/**/*.md", "docs/domain/**/*.md", "docs/glossary*.md", "docs/slownik*.md",
                "docs/słownik*.md", "docs/business-rules*.md", "docs/reguly*.md", "docs/reguły*.md")


def domain_docs(root: Path, patterns: tuple[str, ...] | list[str] = DOMAIN_GLOBS) -> list[str]:
    found: set[str] = set()
    for pat in patterns:
        try:
            for p in root.glob(pat):
                if p.is_file():
                    found.add(p.relative_to(root).as_posix())
        except (OSError, ValueError):
            continue
    return sorted(found)[:50]


def detect(root: Path) -> tuple[list[str], dict]:
    """Stos i komendy projektu (test, lint, typecheck, build) z plików, bez gita i bez uruchamiania."""
    commands, families = {}, []
    for name, fn in FAMILIES:
        found = fn(root)
        if found:
            families.append(name)
        for kind in KINDS:
            if kind in found and kind not in commands:
                commands[kind] = {"command": found[kind], "source": found["_source"]}
    return families, commands


def collect(root: Path) -> dict:
    """Wszystko, co `ck init --facts` mówi o repo. Tylko odczyt."""
    families, commands = detect(root)
    workflows = root / ".github" / "workflows"
    ci = sorted(p.relative_to(root).as_posix() for p in workflows.glob("*.y*ml")) if workflows.is_dir() else []
    ci += [f for f in CI_FILES if (root / f).is_file()]
    text = _read(root / SECTION_FILE)
    try:
        section = blocks.body(text, PROJECT_BEGIN, PROJECT_END)
    except blocks.BlockError:
        section = None
    return {
        "stack": families,
        "commands": commands,
        "missingCommands": [k for k in KINDS if k not in commands],
        "lockfiles": [f for f in LOCKFILES if (root / f).is_file()],
        "ci": ci,
        "styleConfigs": [f for f in STYLE_FILES if (root / f).is_file()],
        "docs": [f for f in DOCS if (root / f).exists()],
        "domain": domain_docs(root),
        "instructions": [f for f in INSTRUCTIONS if (root / f).is_file()],
        "commits": commit_style(root),
        "structure": structure(root),
        "projectSection": section.strip("\n") if section is not None else None,
    }


def render(f: dict) -> list[str]:
    lines = ["Fakty o repo (ck init --facts; tylko pliki i git log, nic nie uruchomiono):",
             f"  stos:        {', '.join(f['stack']) or 'nie rozpoznany'}"]
    for kind in KINDS:
        c = f["commands"].get(kind)
        lines.append(f"  {kind + ':':<12} {c['command'] + '  (' + c['source'] + ')' if c else '—'}")
    s, c = f["structure"], f["commits"]
    lines += [f"  lockfile:    {', '.join(f['lockfiles']) or '—'}",
              f"  CI:          {', '.join(f['ci']) or '—'}",
              f"  styl kodu:   {', '.join(f['styleConfigs']) or '—'}",
              f"  dokumenty:   {', '.join(f['docs']) or '—'}",
              f"  domena:      {', '.join(f.get('domain') or []) or '—'}",
              f"  instrukcje:  {', '.join(f['instructions']) or '—'}",
              f"  commity:     {c['style']} ({c['conventional']}/{c['sampled']})",
              f"  struktura:   {s['trackedFiles']} plików; " + (", ".join(s["topDirs"]) or "—")
              + (f"; monorepo: {', '.join(s['workspaces'])}" if s["workspaces"] else ""),
              "  sekcja projektu w AGENTS.md: " + ("jest" if f["projectSection"] is not None else "brak")]
    return lines


# ---------------------------------------------------------------- sekcja projektu

class SectionError(ValueError):
    pass


def check_section(body: str) -> str:
    """Treść sekcji gotowa do zapisu; błąd, gdy jest za długa, zawiera znaczniki albo sekret."""
    body = body.replace("\r\n", "\n").strip("\n")
    if not body.strip():
        raise SectionError("pusta sekcja")
    if any(m in body for m in (PROJECT_BEGIN, PROJECT_END, blocks.MD_BEGIN, blocks.MD_END)):
        raise SectionError("sekcja nie może zawierać znaczników ck")
    n = body.count("\n") + 1
    if n > SECTION_MAX_LINES:
        raise SectionError(f"sekcja ma {n} linii, limit to {SECTION_MAX_LINES}: zostaw to, czego agent nie "
                           "wyczyta z kodu, README ani konfiguracji")
    found = secrets.scan_text(SECTION_FILE, body)
    if found:
        raise SectionError("sekcja zawiera prawdopodobny sekret: " + "; ".join(x.text() for x in found[:3]))
    return body


def section_change(root: Path, body: str) -> tuple[str, str, str]:
    """(stara treść pliku, nowa treść, diff sekcji) dla zapisu `body` w AGENTS.md."""
    path = root / SECTION_FILE
    t = read_text(path)                  # nie UTF-8: błąd z wyjaśnieniem, żeby nie zepsuć treści człowieka
    bom = "\ufeff" if t.bom else ""
    old = t.text
    eol = "\r\n" if "\r\n" in old else "\n"
    new, _ = blocks.put(old, PROJECT_BEGIN, PROJECT_END, check_section(body.lstrip("\ufeff")), eol)
    prev = blocks.body(old, PROJECT_BEGIN, PROJECT_END) or ""
    diff = "".join(difflib.unified_diff([ln + "\n" for ln in prev.strip("\r\n").splitlines()],
                                        [ln + "\n" for ln in check_section(body).splitlines()],
                                        "sekcja projektu (było)", "sekcja projektu (będzie)"))
    return bom + old, bom + new, diff
