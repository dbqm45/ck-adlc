"""module-paths: ścieżki zadań szybka zmiana, bug i feature oraz reguły routera (ADR-0010, ADR-0012, ADR-0015).

Jeden skrypt w dwóch rolach:

- **hook** (`ck hook stop|pre-tool` woła go bez argumentów, JSON na stdin): pilnuje ścieżki aktywnego zadania;
- **polecenie dla agenta** (`python .ck-adlc/modules/module-paths/hooks/paths.py <polecenie>`): `route`, `start`,
  `repro`, `verify`, `spec-check`, `spec-review`, `approve` (tylko człowiek), `finish`, `handoff`, `status`, `clear`.

Stan aktywnego zadania leży w `.git/ck-adlc/paths/task.json` (poza drzewem gita), a plik zadania z dowodem
w `paths.dir` (domyślnie `docs/ck/zadania/`, trafia do commita).

Szybka zmiana: DoD w jednym zdaniu, bez planu. Zmiana ponad `paths.quick.limits` (linie, pliki), w ścieżkach
ryzyka (`paths.riskPaths`, `gates.scope.protectedPaths`) albo w zależnościach idzie raz do człowieka: zadanie
wymaga planu.

Bug: Current / Expected / Unchanged, potem test repro, który pada z podanego powodu, zanim zmieni się kod
(`repro` odmawia, gdy kod już zmieniono; hook `pre-tool` odrzuca zapis kodu przed repro), poprawka i `verify`
(ten sam test przechodzi). Para uruchomień trafia do pliku zadania. Tylko status `verified` kończy ścieżkę.

Feature: intent, specyfikacja, recenzja, zatwierdzenie przez człowieka, przekazanie, implementacja (`feature.py`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

DEFAULTS = {
    "dir": "docs/ck/zadania",
    "quick.limits": {"lines": 100, "files": 5},
    "quick.ignore": [],
    "riskPaths": ["**/auth/**", "**/security/**", "**/migrations/**", "**/*.sql", "infra/**", "terraform/**",
                  "deploy/**", "k8s/**", "helm/**", ".github/**", "**/.env*", "**/secrets/**"],
    "domainDocs": [],                       # pusta lista: wzorce domyślne z feature.DOMAIN_DEFAULT
    "effort": {},                           # puste: feature.EFFORT_DEFAULT
    "phase.warn": {"tokens": 80000},
}
PATHS = ("quick", "bug", "feature")
DONE = ("verified", "escalated", "done")
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|specs|testing)/|(^|/)(test_[^/]*|[^/]*_test\.[^/]+|"
                       r"[^/]*\.(test|spec)\.[^/]+|[^/]*Tests?\.[^/]+|conftest\.py)$")
DEP_FILE = re.compile(
    r"(^|/)(package(-lock)?\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|poetry\.lock|uv\.lock"
    r"|pyproject\.toml|Pipfile(\.lock)?|pdm\.lock|requirements[\w.-]*\.(txt|in)|go\.(mod|sum)|Cargo\.(toml|lock)"
    r"|Gemfile(\.lock)?|composer\.(json|lock)|pom\.xml|build\.gradle(\.kts)?|gradle\.lockfile|libs\.versions\.toml"
    r"|packages\.lock\.json|Directory\.Packages\.props|[^/]+\.csproj|Package\.(swift|resolved)|pubspec\.(yaml|lock)"
    r"|mix\.(exs|lock)|conanfile\.(txt|py)|vcpkg\.json)$")
ENV_PROBLEM = re.compile(r"command not found|is not recognized as an internal or external command|"
                         r"No module named (pytest|unittest)\b|ModuleNotFoundError: No module named '(pytest|jest)'|"
                         r"Cannot find module|ENOENT|not found: ", re.I)
# Artefakty budowania i uruchamiania (repo bez .gitignore): nie są zmianą kodu ani rozmiarem zmiany
GENERATED = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules|\.venv|venv|"
                       r"\.tox|\.gradle|\.next|\.nuxt|coverage|htmlcov)/|\.(pyc|pyo|class|o|obj)$")
RUN_TIMEOUT = 300
EXCERPT_LINES = 30
SELF = ".ck-adlc/modules/module-paths/hooks/paths.py"


# ---------------------------------------------------------------- wspólne


def git(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else None


def repo_root(cwd: Path) -> Path | None:
    out = git(cwd, "rev-parse", "--show-toplevel")
    return Path(out.strip()) if out else None


def event(root: Path, action: str, **fields) -> None:
    """Zdarzenie modułu w dzienniku hooków rdzenia (`ck info --stats`); lokalnie, błąd zapisu niczego nie zmienia."""
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/hooks/log.jsonl") or "").strip()
    p = Path(out or ".git/ck-adlc/hooks/log.jsonl")
    p = p if p.is_absolute() else root / p
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(dt.datetime.now().timestamp()), "event": "module", "module": "module-paths",
                                "action": action, **fields}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def state_file(root: Path) -> Path:
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/paths/task.json") or "").strip()
    p = Path(out or ".git/ck-adlc/paths/task.json")
    return p if p.is_absolute() else root / p


def load_state(root: Path) -> dict:
    try:
        data = json.loads(state_file(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("path") in PATHS else {}
    except (OSError, ValueError):
        return {}


def save_state(root: Path, data: dict) -> None:
    p = state_file(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def settings_from_ck(root: Path) -> dict:
    """Ustawienia modułu po scaleniu warstw (`ck config paths --json`); bez `ck` wartości domyślne."""
    out = dict(DEFAULTS)
    ck = shutil.which("ck")
    if not ck:
        return out
    try:
        r = subprocess.run([ck, "config", "paths", "--json"], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
        keys = json.loads(r.stdout).get("keys", {})
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return out
    for k, v in keys.items():
        if k.startswith("paths.") and isinstance(v, dict) and "value" in v:
            out[k[len("paths."):]] = v["value"]
    return out


def protected_paths(root: Path) -> list[str]:
    """`gates.scope.protectedPaths` z module-gates (ścieżki chronione też wymagają planu)."""
    try:
        from ck import config
        value = config.load(root).value("gates.scope.protectedPaths")
        return [p for p in value or [] if isinstance(p, str)]
    except Exception:          # noqa: BLE001 - bez rdzenia albo bez module-gates: brak ścieżek chronionych
        return []


def glob_match(rel: str, patterns: list[str]) -> bool:
    for p in patterns:
        if not isinstance(p, str) or not p.strip():
            continue
        if fnmatch.fnmatchcase(rel, p) or (p.startswith("**/") and fnmatch.fnmatchcase(rel, p[3:])):
            return True
    return False


def limits(settings: dict) -> tuple[int, int]:
    raw = settings.get("quick.limits") or {}
    def num(key: str) -> int:
        try:
            return max(1, int(raw.get(key, DEFAULTS["quick.limits"][key])))
        except (TypeError, ValueError, AttributeError):
            return DEFAULTS["quick.limits"][key]
    return num("lines"), num("files")


def task_dir(settings: dict) -> str:
    d = str(settings.get("dir") or DEFAULTS["dir"]).strip().strip("/")
    return d or DEFAULTS["dir"]


def is_task_file(rel: str, settings: dict) -> bool:
    return rel == task_dir(settings) or rel.startswith(task_dir(settings) + "/")


def changes(root: Path, base: str) -> tuple[dict[str, int], list[str]]:
    """{plik: zmienione linie} względem bazy (commity, indeks, drzewo, nowe pliki) i lista nowych plików."""
    counts: dict[str, int] = {}
    for line in (git(root, "diff", "--numstat", "--no-renames", base) or "").splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            added, removed, name = parts
            counts[name] = (int(added) if added.isdigit() else 1) + (int(removed) if removed.isdigit() else 0)
    new = [p for p in (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
           if p and not GENERATED.search(p)]
    for name in new:
        try:
            counts[name] = len((root / name).read_text(encoding="utf-8", errors="replace").splitlines()) or 1
        except OSError:
            counts[name] = 1
    return counts, new


def code_files(counts: dict[str, int], settings: dict) -> list[str]:
    """Zmienione pliki poza testami i plikami zadań."""
    return sorted(f for f in counts if not TEST_FILE.search(f) and not is_task_file(f, settings))


def relative(root: Path, raw: str, cwd: str) -> str | None:
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = Path(cwd) / p
    for norm in (os.path.normpath, os.path.realpath):
        a, b = os.path.normcase(norm(str(p))), os.path.normcase(norm(str(root)))
        try:
            rel = os.path.relpath(a, b)
        except ValueError:
            continue
        if rel != os.pardir and not rel.startswith(os.pardir + os.sep) and not os.path.isabs(rel):
            orig = norm(str(p))
            return Path(orig[len(orig) - len(rel):] if rel != "." else ".").as_posix()
    return None


def excerpt(text: str) -> str:
    lines = [ln.rstrip() for ln in text.strip().splitlines()]
    try:
        from ck import secrets
        return secrets.mask("\n".join(lines[-EXCERPT_LINES:]))[-3000:]
    except Exception:          # noqa: BLE001 - bez rdzenia: bez maskowania
        return "\n".join(lines[-EXCERPT_LINES:])[-3000:]


def run_cmd(cmd: str, root: Path) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        return -1, f"przekroczony czas {RUN_TIMEOUT} s"
    return r.returncode, (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace")


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def slug(text: str) -> str:
    s = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48] or "zadanie"


# ---------------------------------------------------------------- router


def route(kind: str, unclear: bool, oracle: bool, paths: list[str], lines: int, settings: dict,
          protected: list[str]) -> dict:
    """Reguły routera (R4): typ zgłoszenia to tylko wartość startowa. Zasięg sprawdza się deterministycznie
    (ścieżki ryzyka, chronione, zależności), niejasność i wyrocznię ocenia agent."""
    max_lines, max_files = limits(settings)
    risky = [p for p in paths if glob_match(p, list(settings.get("riskPaths") or []) + protected)]
    deps = [p for p in paths if DEP_FILE.search(p)]
    if kind == "epic":
        return {"path": "human", "reason": "epik nie jest wykonywany w całości: rozbij go z człowiekiem na "
                                           "niezależne, testowalne i odwracalne zadania"}
    if kind == "spike":
        return {"path": "human", "reason": "spike (wynikiem jest dokument decyzji) nie ma jeszcze ścieżki: "
                                           "uzgodnij z człowiekiem pytanie i limit czasu"}
    if risky or deps:
        what = ", ".join((risky + deps)[:5])
        return {"path": "feature", "reason": f"zasięg wymaga specyfikacji i planu zatwierdzonych przez człowieka ({what})"}
    if unclear:
        return {"path": "ask", "reason": "nie da się napisać DoD bez pytań: zadaj jedno pytanie z rekomendacją"}
    if kind == "bug" and paths and all(TEST_FILE.search(p) for p in paths) \
            and len(paths) <= max_files and lines <= max_lines:
        return {"path": "quick", "reason": "błąd w samym teście: ścieżka bug wymaga poprawki kodu, więc szybka "
                                           "zmiana z DoD „test przechodzi i nadal sprawdza to samo”"}
    if kind == "bug":
        if oracle:
            return {"path": "bug", "reason": "błąd z wyrocznią: test repro, poprawka, ten sam test zielony"}
        return {"path": "feature", "reason": "błąd bez wyroczni (brak testów albo nie da się go odtworzyć testem): "
                                             "specyfikacja i plan do zatwierdzenia"}
    if len(paths) <= max_files and lines <= max_lines:
        return {"path": "quick", "reason": f"jasne i małe (do {max_lines} linii i {max_files} plików)"}
    return {"path": "feature", "reason": f"większe niż szybka zmiana ({lines} linii, {len(paths)} plików): "
                                         "specyfikacja i plan do zatwierdzenia"}


# ---------------------------------------------------------------- polecenia agenta


def last_route(root: Path) -> str:
    """Ścieżka z ostatniego `route` w ciągu godziny (do liczenia deeskalacji: start łagodniejszy niż route)."""
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/hooks/log.jsonl") or "").strip()
    p = Path(out or ".git/ck-adlc/hooks/log.jsonl")
    p = p if p.is_absolute() else root / p
    try:
        lines = p.read_text(encoding="utf-8").splitlines()[-200:]
    except OSError:
        return ""
    limit = dt.datetime.now().timestamp() - 3600
    for line in reversed(lines):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("event") == "module" and rec.get("action") == "route" and rec.get("t", 0) >= limit:
            return str((rec.get("labels") or {}).get("path", ""))
    return ""


def cmd_route(args, root: Path) -> int:
    settings = settings_from_ck(root)
    res = route(args.kind, args.unclear == "yes", args.oracle == "yes",
                [p.strip().strip("/") for p in (args.paths or "").split(",") if p.strip()], args.lines,
                settings, protected_paths(root))
    level = (settings.get("effort") or {}).get("feature.spec" if res["path"] == "feature" else res["path"]) \
        if isinstance(settings.get("effort"), dict) else None
    defaults = {"quick": "low", "bug": "medium", "feature": "high"}
    if res["path"] in defaults:
        res["effort"] = level if level in ("low", "medium", "high", "max") else defaults[res["path"]]
    event(root, "route", labels={"path": res["path"]}, kind=args.kind)
    print(json.dumps(res, ensure_ascii=False))
    return 0


def section(title: str, body: str) -> str:
    return f"## {title}\n\n{body.strip() or '(uzupełnij)'}\n"


def cmd_start(args, root: Path) -> int:
    settings = settings_from_ck(root)
    old = load_state(root)
    if old and old.get("status") not in DONE and not args.replace:
        print(f"Aktywne zadanie: {old['file']} ({old['path']}, status {old.get('status')}). Dokończ je "
              f"(`finish`) albo podaj --replace.", file=sys.stderr)
        return 1
    if old and old.get("status") not in DONE:
        abandon(root, old, "replace")
    title = " ".join(args.title.split())
    if not title:
        print("podaj --title", file=sys.stderr)
        return 2
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    if not head:
        print("repo bez commitów: zacommituj stan wyjściowy", file=sys.stderr)
        return 1
    if args.path == "quick":
        dod = " ".join((args.dod or "").split())
        if not dod or len(dod) > 300:
            print("szybka zmiana wymaga DoD w jednym zdaniu (--dod, do 300 znaków)", file=sys.stderr)
            return 2
        body = f"# Szybka zmiana: {title}\n\nŚcieżka: quick\nStatus: open\nStart: {now()}\n\n" + section("DoD", dod)
        status = "open"
    elif args.path == "feature":
        import feature
        got = feature.cmd_start(args, root, settings, head)
        if isinstance(got, int):
            return got
        status, body = got
    else:
        missing = [n for n in ("current", "expected", "unchanged") if not (getattr(args, n) or "").strip()]
        if missing:
            print("bug wymaga --current, --expected i --unchanged (brak: " + ", ".join(missing) + ")",
                  file=sys.stderr)
            return 2
        body = (f"# Bug: {title}\n\nŚcieżka: bug\nStatus: open\nStart: {now()}\n\n"
                + section("Current", args.current) + "\n" + section("Expected", args.expected) + "\n"
                + section("Unchanged", args.unchanged) + "\n" + section("Repro", "(test repro: `paths.py repro`)")
                + "\n" + section("Przed poprawką", "(wpisuje `paths.py repro`)") + "\n"
                + section("Po poprawce", "(wpisuje `paths.py verify`)"))
        status = "open"
    rel = f"{task_dir(settings)}/{dt.date.today().isoformat()}-{slug(title)}.md"
    target = root / rel
    n = 2
    while target.exists():
        rel = f"{task_dir(settings)}/{dt.date.today().isoformat()}-{slug(title)}-{n}.md"
        target, n = root / rel, n + 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    save_state(root, {"path": args.path, "file": rel, "title": title, "base": head, "status": status,
                      "started": now(), "acked": []})
    event(root, "start", labels={"path": args.path, "task": rel}, routed=last_route(root))
    print(json.dumps({"path": args.path, "file": rel, "base": head[:12]}, ensure_ascii=False))
    if args.path == "bug":
        print("Następny krok: test repro, który pada z podanego powodu, i "
              f"`python {SELF} repro --cmd '<komenda testu>' --expect '<fragment komunikatu błędu>'`. "
              "Kodu nie zmieniaj przed repro.")
    if args.path == "feature":
        print(f"Następny krok: uzupełnij specyfikację {rel} (Wymagania, Unchanged z odwołaniami, Plan), potem "
              f"`python {SELF} spec-check`. Poza plikiem specyfikacji nic nie zmieniaj przed zatwierdzeniem.")
    return 0


def replace_section(text: str, title: str, body: str) -> str:
    pat = re.compile(rf"(^## {re.escape(title)}\n\n)(.*?)(?=^## |\Z)", re.S | re.M)
    if pat.search(text):
        return pat.sub(lambda m: m.group(1) + body.strip() + "\n\n", text, count=1)
    return text.rstrip() + "\n\n" + section(title, body)


def set_status(text: str, status: str) -> str:
    return re.sub(r"^Status: .*$", f"Status: {status}", text, count=1, flags=re.M)


def run_record(cmd: str, code: int, out: str) -> str:
    return f"{now()}, kod wyjścia {code}\n\n```\n$ {cmd}\n{excerpt(out)}\n```"


def cmd_repro(args, root: Path) -> int:
    state = load_state(root)
    if state.get("path") != "bug":
        print("brak aktywnego zadania bug (najpierw `start bug`)", file=sys.stderr)
        return 1
    settings = settings_from_ck(root)
    counts, _ = changes(root, state["base"])
    code_changed = code_files(counts, settings)
    if code_changed:
        print("Kod zmieniono przed testem repro: " + ", ".join(code_changed[:8]) + ". Cofnij zmiany kodu "
              "(zostaw test), uruchom repro na niezmienionym kodzie, potem popraw.", file=sys.stderr)
        return 1
    if not args.expect.strip():
        print("podaj --expect: fragment komunikatu, po którym widać, że test pada z właściwego powodu",
              file=sys.stderr)
        return 2
    code, out = run_cmd(args.cmd, root)
    if code == 0:
        print("Test repro przechodzi na niezmienionym kodzie: nie odtwarza błędu. Popraw test.\n" + excerpt(out),
              file=sys.stderr)
        return 1
    if code in (126, 127) or (ENV_PROBLEM.search(out) and args.expect not in out):
        print("Test się nie uruchomił (środowisko, nie błąd): " + excerpt(out), file=sys.stderr)
        return 1
    if args.expect not in out:
        print(f"Test pada, ale nie z podanego powodu (brak {args.expect!r} w wyniku). Popraw test albo --expect.\n"
              + excerpt(out), file=sys.stderr)
        return 1
    state.update({"status": "reproduced", "repro": {"cmd": args.cmd, "expect": args.expect, "code": code,
                                                     "at": now()}})
    save_state(root, state)
    p = root / state["file"]
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    text = replace_section(text, "Repro", f"`{args.cmd}`; oczekiwany powód: `{args.expect}`")
    text = replace_section(text, "Przed poprawką", run_record(args.cmd, code, out))
    p.write_text(set_status(text, "reproduced"), encoding="utf-8")
    event(root, "repro", labels={"path": "bug", "task": state["file"]})
    print(f"Repro zapisane w {state['file']}: test pada z podanego powodu. Teraz popraw kod i uruchom "
          f"`python {SELF} verify`.")
    return 0


def cmd_verify(args, root: Path) -> int:
    state = load_state(root)
    if state.get("path") != "bug" or not state.get("repro"):
        print("brak zapisanego testu repro (najpierw `repro`)", file=sys.stderr)
        return 1
    cmd = state["repro"]["cmd"]
    code, out = run_cmd(cmd, root)
    if code != 0:
        print(f"Test repro nadal nie przechodzi (kod {code}).\n" + excerpt(out), file=sys.stderr)
        return 1
    settings = settings_from_ck(root)
    counts, _ = changes(root, state["base"])
    if not code_files(counts, settings):
        print("Test przechodzi, ale kod się nie zmienił: test repro mógł zostać zmieniony zamiast poprawki. "
              "Jeśli błąd jest w samym teście, to nie jest ścieżka bug: `clear`, potem `start quick` z DoD "
              "„test przechodzi i nadal sprawdza to samo”.",
              file=sys.stderr)
        return 1
    state.update({"status": "verified", "verified": now()})
    save_state(root, state)
    p = root / state["file"]
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    text = replace_section(text, "Po poprawce", run_record(cmd, code, out))
    p.write_text(set_status(text, "verified"), encoding="utf-8")
    event(root, "verify", labels={"path": "bug", "task": state["file"]})
    print(f"Zweryfikowane: ten sam test przechodzi. Dołącz {state['file']} i test do commita.")
    return 0


def cmd_feature(args, root: Path) -> int:
    import feature
    return {"spec-check": feature.cmd_check, "spec-review": feature.cmd_review, "approve": feature.cmd_approve,
            "finish": feature.cmd_finish}[args.command](args, root)


def cmd_handoff(args, root: Path) -> int:
    """Zamknięcie fazy: plik przekazania obok pliku zadania; następna faza zaczyna się w nowej sesji."""
    import feature
    state = load_state(root)
    if not state:
        print("brak aktywnego zadania", file=sys.stderr)
        return 1
    rel, text = feature.handoff_text(root, state, settings_from_ck(root), args.note or "")
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    state.setdefault("handoffs", []).append({"file": rel, "status": state.get("status"), "at": now()})
    save_state(root, state)
    event(root, "handoff", labels={"path": state["path"], "task": state["file"]}, status=state.get("status"))
    print(f"Plik przekazania: {rel}. Zakończ turę; następną fazę zacznij w nowej sesji od tego pliku.")
    return 0


def cmd_status(args, root: Path) -> int:
    print(json.dumps(load_state(root) or {"path": None}, ensure_ascii=False, indent=2))
    return 0


def abandon(root: Path, state: dict, how: str) -> None:
    """Zadanie porzucone przed końcem: zdarzenie dla telemetrii (nie liczy się do pary głównej)."""
    event(root, "abandon", labels={"path": state.get("path", ""), "task": state.get("file", "")}, how=how,
          status=str(state.get("status", "")))


def cmd_finish(args, root: Path) -> int:
    """finish: feature po implementacji (feature.py); quick po zmianie i weryfikatorach."""
    state = load_state(root)
    if state.get("path") != "quick":
        return cmd_feature(args, root)
    settings = settings_from_ck(root)
    counts, _ = changes(root, state["base"])
    if not [f for f in counts if not is_task_file(f, settings)]:
        print("brak zmian względem bazy zadania (poza plikiem zadania)", file=sys.stderr)
        return 1
    state.update({"status": "done", "done": now()})
    save_state(root, state)
    path = root / state["file"]
    try:
        path.write_text(set_status(path.read_text(encoding="utf-8"), "done"), encoding="utf-8")
    except OSError:
        pass
    event(root, "finish", labels={"path": "quick", "task": state["file"]})
    print(f"Szybka zmiana zakończona. Dołącz {state['file']} do commita.")
    return 0


def cmd_clear(args, root: Path) -> int:
    old = load_state(root)
    if old and old.get("status") not in DONE:
        abandon(root, old, "clear")
    try:
        state_file(root).unlink()
    except OSError:
        pass
    print("aktywne zadanie wyczyszczone (plik zadania zostaje)")
    return 0


# ---------------------------------------------------------------- hooki


EXIT_QUICK = ("Nie rozwijaj zmiany dalej. Zakończ turę raportem dla człowieka: co zrobiłeś i dlaczego zadanie "
              "wymaga planu (ścieżka feature). Plan i zgoda należą do człowieka.")
EXIT_REPRO = (f"Ścieżka bug: najpierw test repro na niezmienionym kodzie (`python {SELF} repro --cmd '…' "
              "--expect '…'`), dopiero potem poprawka.")


def acked(root: Path, state: dict, key: str) -> bool:
    if key in state.get("acked", []):
        return True
    state.setdefault("acked", []).append(key)
    save_state(root, state)
    return False


def hook_pre(data: dict, root: Path, state: dict, settings: dict) -> dict:
    if state.get("path") == "feature":
        import feature
        return feature.hook_pre(data, root, state, settings)
    if state.get("path") != "bug" or state.get("repro"):
        return {}
    cwd = data.get("cwd") or str(root)
    bad = []
    for raw in data.get("paths") or []:
        rel = relative(root, raw, cwd)
        if rel is None or rel.startswith(".git/") or TEST_FILE.search(rel) or is_task_file(rel, settings):
            continue
        bad.append(rel)
    if bad:
        return {"block": True, "kind": "bug-order", "reason": f"zmiana kodu ({', '.join(bad[:5])}) przed testem repro. " + EXIT_REPRO}
    return {}


def hook_stop(data: dict, root: Path, state: dict, settings: dict) -> dict:
    base = state.get("base") or ""
    if not base or git(root, "cat-file", "-e", f"{base}^{{commit}}") is None:
        return {}                    # baza zniknęła (np. przepisana historia): bez sprawdzeń ścieżki
    counts, _ = changes(root, base)
    if state["path"] == "feature":
        import feature
        return feature.hook_stop(data, root, state, settings, counts) or context_warning(data, root, state, settings)
    if state["path"] == "quick":
        if state.get("status") == "escalated":
            return {}
        max_lines, max_files = limits(settings)
        ignore = list(settings.get("quick.ignore") or [])
        counted = {f: n for f, n in counts.items() if not is_task_file(f, settings) and not glob_match(f, ignore)}
        lines, files = sum(counted.values()), len(counted)
        risky = sorted(f for f in counted if glob_match(f, list(settings.get("riskPaths") or [])
                                                        + protected_paths(root)))
        deps = sorted(f for f in counted if DEP_FILE.search(f))
        why = []
        if lines > max_lines:
            why.append(f"{lines} zmienionych linii (limit {max_lines})")
        if files > max_files:
            why.append(f"{files} plików (limit {max_files})")
        if risky:
            why.append("ścieżki wymagające planu: " + ", ".join(risky[:5]))
        if deps:
            why.append("zależności: " + ", ".join(deps[:5]))
        if why and not acked(root, state, "quick:" + "|".join(why)):
            state["status"] = "escalated"
            save_state(root, state)
            return {"escalate": True, "kind": "quick-limit", "reason": "zmiana przekroczyła szybką ścieżkę: " + "; ".join(why) + ". "
                    + EXIT_QUICK}
        return {}
    # bug
    code = code_files(counts, settings)
    if not state.get("repro"):
        if code:
            return {"block": True, "kind": "bug-order", "reason": f"zmiana kodu ({', '.join(code[:5])}) bez testu repro. Cofnij ją, "
                    "zapisz repro, potem popraw. " + EXIT_REPRO}
        return {}                    # sama analiza albo pytanie do człowieka
    if state.get("status") != "verified":
        if code:
            return {"block": True, "kind": "bug-verify", "reason": f"poprawka bez weryfikacji: uruchom `python {SELF} verify` (ten sam "
                    "test repro musi przejść). Tylko status verified kończy ścieżkę bug."}
        return {}
    committed = [f for f in (git(root, "diff", "--name-only", f"{base}..HEAD") or "").splitlines() if f]
    if committed and code_files({f: 1 for f in committed}, settings):
        missing = []
        if state["file"] not in committed:
            missing.append(f"plik zadania {state['file']}")
        if not any(TEST_FILE.search(f) for f in committed):
            missing.append("test repro")
        if missing:
            return {"block": True, "kind": "bug-artifacts", "reason": "commit z poprawką nie zawiera: " + ", ".join(missing)
                    + ". Dołącz je do commita (artefakty zostają w repo jako dowód)."}
    return context_warning(data, root, state, settings)


def context_warning(data: dict, root: Path, state: dict, settings: dict) -> dict:
    """Ok. 60–100 tys. tokenów kontekstu to sygnał zamknięcia fazy (R8): raz na zadanie i próg."""
    import feature
    if state.get("status") in DONE:
        return {}
    try:
        limit = int((settings.get("phase.warn") or {}).get("tokens", 80000))
    except (TypeError, ValueError, AttributeError):
        limit = 80000
    tokens = feature.context_tokens(data.get("transcript") or "")
    if not tokens or limit <= 0 or tokens < limit or acked(root, state, f"context:{limit}"):
        return {}
    return {"escalate": True, "kind": "context", "reason": f"kontekst sesji ma ok. {tokens // 1000} tys. tokenów (próg {limit // 1000} "
            f"tys.): jakość spada z długością kontekstu. Zamknij fazę: `python {SELF} handoff --note '…'`, potem "
            "nowa sesja od pliku przekazania."}


def hook(raw: str) -> int:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return 0
    root = Path(data.get("root") or data.get("cwd") or ".")
    if data.get("event") != "stop":
        import feature
        res = feature.approve_blocked(data)
        if res:
            print(json.dumps(res, ensure_ascii=False))
            return 0
    state = load_state(root)
    if not state:
        print("{}")
        return 0
    settings = {**DEFAULTS, **(data.get("settings") or {})}
    res = hook_stop(data, root, state, settings) if data.get("event") == "stop" else \
        hook_pre(data, root, state, settings)
    # etykiety do telemetrii rdzenia (ck info --stats liczy metryki per ścieżka)
    res = {**res, "labels": {"path": state.get("path", ""), "status": str(state.get("status", "")),
                             "task": state.get("file", "")}}
    print(json.dumps(res, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- wejście


def main(argv: list[str]) -> int:
    if not argv:
        return hook(sys.stdin.read())
    ap = argparse.ArgumentParser(prog="paths.py", description="ścieżki zadań ck-adlc (module-paths)")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("route", help="reguły routera: którą ścieżką iść")
    r.add_argument("--kind", choices=["bug", "task", "story", "feature", "epic", "spike"], default="task")
    r.add_argument("--unclear", choices=["yes", "no"], required=True, help="czy DoD wymaga pytań")
    r.add_argument("--oracle", choices=["yes", "no"], required=True, help="czy jest test albo CI, które to sprawdzi")
    r.add_argument("--paths", default="", help="pliki, których zmiana dotyczy (po przecinku)")
    r.add_argument("--lines", type=int, default=0, help="szacunek zmienionych linii")
    s = sub.add_parser("start", help="zacznij zadanie: plik zadania i stan")
    s.add_argument("path", choices=PATHS)
    s.add_argument("--title", required=True)
    s.add_argument("--dod", help="quick: DoD w jednym zdaniu")
    s.add_argument("--current", help="bug: co się dzieje")
    s.add_argument("--expected", help="bug: co powinno się dziać")
    s.add_argument("--unchanged", help="bug: co ma zostać bez zmian")
    s.add_argument("--problem", help="feature: problem (intent)")
    s.add_argument("--outcome", help="feature: oczekiwany wynik (intent)")
    s.add_argument("--affected", help="feature: kogo i co dotyczy")
    s.add_argument("--constraints", help="feature: ograniczenia")
    s.add_argument("--questions", help="feature: otwarte pytania, po średniku")
    s.add_argument("--replace", action="store_true", help="zastąp aktywne, niedokończone zadanie")
    p = sub.add_parser("repro", help="bug: zapisz test repro, który pada z podanego powodu")
    p.add_argument("--cmd", required=True, help="komenda uruchamiająca test repro")
    p.add_argument("--expect", required=True, help="fragment komunikatu błędu")
    sub.add_parser("verify", help="bug: ten sam test repro przechodzi po poprawce")
    sub.add_parser("spec-check", help="feature: kompletność specyfikacji, odwołania Unchanged, dokumenty domeny")
    v = sub.add_parser("spec-review", help="feature: zapisz wynik recenzji specyfikacji")
    v.add_argument("--verdict", choices=["ok", "conflict"], required=True)
    v.add_argument("--notes", default="")
    a = sub.add_parser("approve", help="feature: zatwierdzenie specyfikacji i planu (tylko człowiek)")
    a.add_argument("--despite-conflict", action="store_true", help="zatwierdź mimo konfliktu z domeną")
    sub.add_parser("finish", help="quick albo feature: zadanie zakończone")
    h = sub.add_parser("handoff", help="zamknij fazę: plik przekazania dla nowej sesji")
    h.add_argument("--note", default="", help="co ustalono i co zostało")
    sub.add_parser("status", help="aktywne zadanie")
    sub.add_parser("clear", help="wyczyść aktywne zadanie")
    args = ap.parse_args(argv)
    root = repo_root(Path.cwd())
    if root is None:
        print("poza repo gita", file=sys.stderr)
        return 1
    return {"route": cmd_route, "start": cmd_start, "repro": cmd_repro, "verify": cmd_verify,
            "spec-check": cmd_feature, "spec-review": cmd_feature, "approve": cmd_feature, "finish": cmd_finish,
            "handoff": cmd_handoff, "status": cmd_status, "clear": cmd_clear}[args.command](args, root)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
