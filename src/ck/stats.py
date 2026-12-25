"""Metrics from the local hook log (`ck info --stats`, Stage 5).

Sources, both local (nothing is sent):

- `.git/ck-adlc/hooks/log.jsonl` (and the previous `log.1.jsonl`): every end of turn with its result, time and
    kind of block, blocks before a tool, module events (route, start, spec-review, approve, handoff,
    review verdict). The module gives the task path in the `labels.path` label; an event without a label belongs to
    the most recently started task.
- git history (main pair): time from the task start to the merge of its task file into the main branch, and the share
    of changes followed within `FIX_DAYS` days by a revert or a `fix` commit in the same files.

- `.git/ck-adlc/hooks/times.jsonl` (and `times.1.jsonl`): the time of every command of module-paths on a task (ADR-0024).

The core does not know the paths: it groups by the labels the modules gave.

`repeats` finds repeated mistakes for the lesson loop (ADR-0017): the same module, kind and subject in at least two tasks.
Which records count is decided by the module, which gives a record `subjects`; the core knows no kinds. `reviews` counts what
the log says about the rules of merged lessons, so that a human can keep or remove them (ADR-0025).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
import time
from pathlib import Path

from ck import migrations, modhooks, repo

NONE = "(no path)"
WEIGHT = {"quick": 0, "bug": 1, "feature": 2, "human": 3}
FIX_DAYS = 14
FIX_SUBJECT = re.compile(r"^(fix(\([^)]*\))?!?:|Revert \")")
GENERATED = re.compile(r"(^|/)docs/ck/|(^|/)__pycache__/|\.lock$|(^|/)(package-lock\.json|CHANGELOG\.md)$")


def read(root: Path, days: int | None = None, name: str = "log", by_time: bool = True) -> list[dict]:
    """The records of a log, sorted by their time or in the order in which they were written."""
    out = records_of(repo.git_path(root, "ck-adlc/hooks") / f"{name}.jsonl", time.time() - days * 86400 if days else 0)
    if by_time:
        out.sort(key=lambda r: r.get("t", 0))
    return out


def _median(xs: list) -> float | None:
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.median(xs), 1) if xs else None


def _bucket() -> dict:
    return {"turns": 0, "pass": 0, "block": 0, "escalate": 0, "errors": 0, "rounds": 0, "stop_ms": [],
            "blocks": {}, "escalations": {}, "pre_tool": {}, "routed": 0, "started": 0, "abandoned": 0, "deescalated": 0,
            "path_escalated": 0, "spec_conflicts": 0, "reviews": 0, "review_vetoes": 0, "handoffs": 0,
            "gate_wait_min": [], "tasks": [], "ends": {}}


def summarize(records: list[dict]) -> dict:
    """Metrics per path from the log records."""
    by: dict[str, dict] = {}
    current = NONE                                  # path of the most recently started task
    reviewed: dict[str, int] = {}                   # task → time of the first ok review (feature) or repro (bug)

    def b(path: str) -> dict:
        return by.setdefault(path or NONE, _bucket())

    for r in records:
        labels = r.get("labels") if isinstance(r.get("labels"), dict) else {}
        path = labels.get("path") or current
        ev = r.get("event")
        if ev == "stop":
            x = b(path)
            x["turns"] += 1
            res = r.get("result")
            if is_time(r.get("ms")):
                x["stop_ms"].append(r["ms"])
            kind = r.get("kind") or (r.get("module") or "?")
            if res == "pass":
                x["pass"] += 1
            elif res == "block":
                x["block"] += 1
                x["blocks"][kind] = x["blocks"].get(kind, 0) + 1
                if kind == "verify":
                    x["rounds"] += 1
            elif res == "escalate":
                x["escalate"] += 1
                x["escalations"][kind] = x["escalations"].get(kind, 0) + 1
                if kind == "quick-limit":
                    x["path_escalated"] += 1
            elif res == "error-pass":
                x["errors"] += 1
        elif ev == "pre-tool":
            x = b(path)
            kind = r.get("kind") or (r.get("module") or "?")
            x["pre_tool"][kind] = x["pre_tool"].get(kind, 0) + 1
        elif ev == "module":
            action = r.get("action")
            if action == "route":
                b(path)["routed"] += 1
            elif action == "start":
                current = path
                x = b(path)
                x["started"] += 1
                task = labels.get("task")
                if task:
                    x["tasks"].append({"task": task, "t": r.get("t", 0)})
                routed = r.get("routed") or ""
                if routed in WEIGHT and path in WEIGHT and WEIGHT[path] < WEIGHT[routed]:
                    x["deescalated"] += 1
            elif action == "spec-review":
                if r.get("verdict") == "conflict":
                    b(path)["spec_conflicts"] += 1
                elif labels.get("task"):
                    reviewed.setdefault(labels["task"], r.get("t", 0))
            elif action == "repro" and labels.get("task"):
                reviewed.setdefault(labels["task"], r.get("t", 0))
            elif action in ("approve", "verify") and labels.get("task") in reviewed:
                b(path)["gate_wait_min"].append((r.get("t", 0) - reviewed.pop(labels["task"])) / 60)
            elif action == "handoff":
                b(path)["handoffs"] += 1
            if action in ("finish", "verify", "checked", "reopen"):
                # how the task ended last: True means finished with a proof, False without one, None not finished
                status = r.get("status") or ("" if action == "reopen" else "done")
                b(path)["ends"][labels.get("task")] = {"done": True, "done, not proven": False}.get(status)
            if action == "abandon":
                x = b(path)
                x["abandoned"] += 1
                task = labels.get("task")
                x["tasks"] = [t for t in x["tasks"] if t["task"] != task]   # abandoned does not count towards the pair
            elif action == "review":
                x = b(path)
                x["reviews"] += 1
                if r.get("verdict") == "important":
                    x["review_vetoes"] += 1
    return by


# ---------------------------------------------------------------- time of the harness on a task (ADR-0024)
# The next functions are the same in `hooks/report.py` of module-paths, which does not import the core (a test compares them)


def is_time(value) -> bool:
    """A number that a record can have; not NaN, and not one that is too large to count with."""
    return type(value) in (int, float) and 0 <= value < 1e12


def records_of(path: Path, since: float = 0) -> list[dict]:
    """The records of a log and of the one before it, in the order in which they were written, without damaged ones."""
    out = []
    for p in (path.with_name(f"{path.stem}.1.jsonl"), path):
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                rec = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if isinstance(rec, dict) and is_time(rec.get("t", 0)) and rec.get("t", 0) >= since:
                out.append(rec)
    return out


def bounds(marks: list, closed: bool) -> tuple[int, int, str] | None:
    """(first, last, name of the first) of the records of a task: from its last `start`, else its first `resume`, to its last
    proof or, when not `closed`, to the end. `marks`: the names of the records, None for one that does not count here."""
    starts = [i for i, m in enumerate(marks) if m == "start"]
    first = starts[-1] if starts else next((i for i, m in enumerate(marks) if m == "resume"), None)
    if first is None:
        return None
    ends = [i for i, m in enumerate(marks) if m in ("finish", "verify", "checked") and i > first]
    if closed and not ends:
        return None
    return first, ends[-1] if closed else len(marks) - 1, marks[first]


def command_time(records: list, task: str, closed: bool = True) -> tuple[float, float, str] | None:
    """Milliseconds of (the runs, the own work) of the commands on a task, and with what the count begins."""
    mine = [r for r in records if r.get("task") == task and is_time(r.get("ms")) and is_time(r.get("runs"))]
    found = bounds([r.get("command") if r.get("exit") == 0 and r.get("restored") is not False else None for r in mine], closed)
    if not found:
        return None
    part = mine[found[0]:found[1] + 1]
    runs = sum(min(r["runs"], r["ms"]) for r in part)
    return runs, sum(r["ms"] for r in part) - runs, found[2]


def turn_time(records: list, task: str, closed: bool = True) -> tuple[float, int, str] | None:
    """(milliseconds, number) of the ends of a turn of a task in the hook log, and with what the count begins. An end without a
    task belongs to the task last started or resumed. After the last proof the first one that is not blocked is the last."""
    mine, current = [], None
    for r in records:
        labels = r.get("labels") if isinstance(r.get("labels"), dict) else {}
        about, action = labels.get("task"), r.get("action")
        if r.get("event") == "module" and action in ("start", "resume", "finish", "verify", "checked"):
            current = about if action in ("start", "resume") else current
            if about == task:
                mine.append((action, None, ""))
        elif r.get("event") == "stop" and (about or current) == task and is_time(r.get("ms")):
            mine.append((None, r["ms"], r.get("result")))
    found = bounds([m[0] for m in mine], closed)
    if not found:
        return None
    first, last, kind = found
    while closed and last + 1 < len(mine):
        last += 1
        if mine[last][1] is not None and mine[last][2] != "block":
            break
    times = [ms for _, ms, _ in mine[first:last + 1] if ms is not None]
    return sum(times), len(times), kind


def harness_times(records: list[dict], log: list[dict], tasks: list[str]) -> dict:
    """The medians per finished task, only of tasks whose start is in the records. Without records of commands (an older
    module) there are none."""
    commands = [x for x in (command_time(records, t) for t in tasks) if x and x[2] == "start"]
    turns = [x for x in (turn_time(log, t) for t in tasks) if x and x[2] == "start"] if records else []
    return {"runsMsMedian": _median([x[0] for x in commands]), "ownMsMedian": _median([x[1] for x in commands]),
            "turnEndsMsMedian": _median([x[0] for x in turns])}


# ---------------------------------------------------------------- main pair from git history


def _git(root: Path, *args: str) -> str:
    r = repo._git(root, *args)
    return r.stdout if r is not None and r.returncode == 0 else ""


def main_ref(root: Path) -> str:
    origin = _git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD").strip()
    for ref in (origin, "origin/main", "origin/master", "main", "master"):
        if ref and _git(root, "rev-parse", "--verify", "--quiet", ref).strip():
            return ref
    return ""


def merged(root: Path, ref: str, task: str) -> tuple[str, int] | None:
    """The main branch commit (first parent) that brought in the task file, and its time."""
    out = _git(root, "log", ref, "--first-parent", "--diff-filter=A", "--format=%H %ct", "--", task).split()
    return (out[-2], int(out[-1])) if len(out) >= 2 else None


def followups(root: Path, ref: str, commit: str, at: int) -> bool:
    """Whether a revert or a `fix` in the files of this change came within FIX_DAYS days after the merge."""
    parent = _git(root, "rev-parse", "--verify", "--quiet", f"{commit}^1").strip()
    files = _git(root, "diff", "--name-only", parent, commit).splitlines() if parent else \
        _git(root, "show", "--name-only", "--format=", commit).splitlines()
    files = [f for f in files if f and not GENERATED.search(f)]
    if not files:
        return False
    log = _git(root, "log", "--first-parent", f"{commit}..{ref}", "--format=%H%x00%ct%x00%s", "--", *files)
    for line in log.splitlines():
        sha, ct, subject = (line.split("\0", 2) + ["", ""])[:3]
        if sha != commit and ct.isdigit() and int(ct) <= at + FIX_DAYS * 86400 and FIX_SUBJECT.search(subject):
            return True
    return False


def pair(root: Path, tasks: list[dict]) -> dict:
    """Time to merge (median, hours) and the share of reverts or fixes after the merge for the path's tasks."""
    ref = main_ref(root)
    hours, followed, done = [], 0, 0
    now = time.time()
    for t in {t["task"]: t for t in tasks}.values():      # a task counts once (last start)
        m = merged(root, ref, t["task"]) if ref else None
        if m is None:
            continue
        done += 1
        if m[1] >= t["t"]:
            hours.append((m[1] - t["t"]) / 3600)
        if followups(root, ref, *m):
            followed += 1
    return {"ref": ref, "tasks": len({t["task"] for t in tasks}), "merged": done,
            "merge_h": _median(hours), "followup": followed,
            "followup_rate": round(followed / done, 2) if done else None,
            "window_open": sum(1 for t in tasks if now - t["t"] < FIX_DAYS * 86400)}


def collect(root: Path, days: int | None = None) -> dict:
    records = read(root, days)
    by = summarize(records)
    times, log = read(root, days, "times", by_time=False), read(root, days, by_time=False)
    paths = {}
    for name, x in sorted(by.items(), key=lambda kv: (WEIGHT.get(kv[0], 9), kv[0])):
        ends = x["pass"] + x["escalate"]
        proven = list(x["ends"].values())
        paths[name] = {
            "turns": x["turns"], "pass": x["pass"], "block": x["block"], "escalate": x["escalate"],
            "errors": x["errors"], "verifierRounds": x["rounds"],
            "roundsPerTurnEnd": round(x["block"] / ends, 2) if ends else None,
            "stopMsMedian": _median(x["stop_ms"]), "blocks": x["blocks"], "escalations": x["escalations"],
            "preTool": x["pre_tool"], "routed": x["routed"], "started": x["started"], "abandoned": x["abandoned"],
            "finished": len([p for p in proven if p is not None]), "notProven": proven.count(False),
            "deescalated": x["deescalated"], "pathEscalated": x["path_escalated"],
            "specConflicts": x["spec_conflicts"], "reviews": x["reviews"], "reviewVetoes": x["review_vetoes"],
            "handoffs": x["handoffs"], "gateWaitMinMedian": _median(x["gate_wait_min"]),
            "pair": pair(root, x["tasks"]) if x["tasks"] else None,
            **harness_times(times, log, [t for t, proven in x["ends"].items() if t and proven is not None]),
        }
    return {"records": len(records), "days": days, "paths": paths}


# ---------------------------------------------------------------- repeated mistakes (lesson loop, ADR-0017)

LESSONS = "docs/ck/lessons"                         # lesson files, written by the module
DECISIONS = "ck-adlc/lessons.json"                  # decisions of this checkout, in the git directory
LESSON_KEY = re.compile(r"[\w.-]+:[\w.-]+:[\w./-]+")
LESSON_FIELD = re.compile(r"- (Key|Kind|Status|Count|First|Last|Date|What|Change|Reason|Sent|Source|Rule|Review): (.*)")
LESSON_DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00")
DAY = re.compile(r"\d{4}-\d\d-\d\d")
# When a harness lesson was sent to ck-adlc, the version of its module then, and where to (ADR-0019).
SENT = re.compile(rf"({LESSON_DATE.pattern}), (\d{{1,5}}\.\d{{1,5}}\.\d{{1,5}}), "
                  r"(https://[A-Za-z0-9][A-Za-z0-9.-]*(?::\d+)?/[\w./~#%+-]{1,300}|by hand)", re.A)
RULE_CHARS = 200                                    # a rule is one line of AGENTS.md
REVIEW_TASKS = 20                                   # after so many tasks a rule waits for a review (ADR-0025)


def _day(t: float) -> str:
    # not fromtimestamp: on Windows it fails after the year 3000
    return (dt.datetime(1970, 1, 1) + dt.timedelta(seconds=t)).date().isoformat()


def _mistakes(records: list[dict]) -> tuple[dict[str, dict], dict[tuple, float]]:
    """({key: {module, kind, subject, source, hits: [(time, task, module version)]}}, {task: its first record}). The task
    of a record is the last one started before it (`finish` does not close it, `abandon` does); without a task the session
    counts, without a session the day."""
    found: dict[str, dict] = {}
    born: dict[tuple, float] = {}
    task = None
    for r in records:
        t = r.get("t", 0)
        if not 0 <= t < 1e11:                       # also NaN
            continue
        labels = r.get("labels") if isinstance(r.get("labels"), dict) else {}
        action = r.get("action") if r.get("event") == "module" else None
        if action == "start":
            task = str(labels.get("task") or t)
            born.setdefault(("task", task), t)
        elif action == "abandon" and (not labels.get("task") or labels["task"] == task):
            task = None
        session = r.get("session")
        unit = ("task", task) if task else ("session", str(session)) if session else ("day", _day(t))
        born.setdefault(unit, t)
        if r.get("result") not in ("block", "escalate") and action != "review-comment":
            continue
        subjects = r.get("subjects") if isinstance(r.get("subjects"), list) else []
        module, kind = (modhooks.clean_subject(r.get(k)).replace("/", "_") or "_" for k in ("module", "kind"))
        for subject in filter(None, map(modhooks.clean_subject, subjects)):
            m = found.setdefault(f"{module}:{kind}:{subject}", {
                "module": module, "kind": kind, "subject": subject,
                "source": "review" if action == "review-comment" else "gate", "hits": []})
            m["hits"].append((t, unit, r.get("version")))
    return found, born


def parse_sent(value) -> dict | None:
    """The `Sent` field of a lesson as {date, version, to}, or None."""
    m = SENT.fullmatch(value) if isinstance(value, str) else None
    return {"date": m.group(1), "version": m.group(2), "to": m.group(3)} if m else None


def newer_version(version, than: str) -> bool:
    """Whether a log record was made with a newer module version; a record without a readable version was not."""
    m = re.match(r"\d{1,5}(\.\d{1,5}){2}(?!\d)", version, re.A) if isinstance(version, str) else None
    return bool(m) and migrations.vtuple(m.group(0)) > migrations.vtuple(than)


def check_lesson(data) -> dict | None:
    """A lesson with every field it needs, or None."""
    if not isinstance(data, dict):
        return None
    d = {k: v for k, v in data.items() if v not in (None, "", [])}
    text = all(isinstance(d.get(k, ""), str) for k in ("key", "kind", "status", "first", "last", "date", "what",
                                                       "change", "reason"))
    if not text or not LESSON_KEY.fullmatch(d.get("key", "")) or not LESSON_DATE.fullmatch(d.get("date", "")) \
            or not DAY.fullmatch(d.get("first", "")) or not DAY.fullmatch(d.get("last", "")):
        return None
    if d.get("status") not in ("proposed", "rejected") or not str(d.get("count", "")).isdecimal():
        return None
    if d["status"] == "proposed" and (d.get("kind") not in ("project", "harness") or not d.get("what")
                                      or not d.get("change")):
        return None
    if "sent" in d and parse_sent(d["sent"]) is None:
        return None
    if d.get("source", "gate") not in ("gate", "review-comment") or d.get("review", "kept") not in ("kept", "removed"):
        return None
    rule = d.get("rule", "-")
    if not isinstance(rule, str) or len(rule) > RULE_CHARS or rule.splitlines() != [rule.strip()]:
        return None
    history = d.get("history", [])
    if not isinstance(history, list) or not all(isinstance(h, str) for h in history):
        return None
    return {**d, "count": int(d["count"]), "history": history}


def parse_lesson(text: str) -> dict | None:
    """A lesson file: `- Field: value` lines and the list under `## History`; None when it is damaged."""
    head, _, history = text.replace("\r\n", "\n").partition("\n## History\n")
    data: dict = {"history": [ln[2:] for ln in history.split("\n") if ln.startswith("- ")]}
    for line in head.split("\n"):
        m = LESSON_FIELD.fullmatch(line)
        if m:
            if m.group(1).lower() in data:
                return None                         # e.g. an unresolved merge conflict
            data[m.group(1).lower()] = m.group(2).strip()
    data["key"] = data.get("key", "").strip("`")
    return check_lesson(data)


def _main_lessons(root: Path, ref: str) -> dict[str, str]:
    """{path: content} of the lesson files on the main branch, in one git process."""
    out: dict[str, list[str]] = {}
    for line in _git(root, "grep", "-a", "-z", "--no-color", "--no-line-number", "--no-column", "--full-name", "-e", "",
                     ref, "--", LESSONS).split("\n") if ref else []:
        name, sep, text = line.partition("\0")
        if sep:
            out.setdefault(name[len(ref) + 1:], []).append(text)
    return {p: "\n".join(lines) for p, lines in out.items()
            if p.endswith(".md") and p.rsplit("/", 1)[0] == LESSONS}


def lesson_versions(root: Path) -> dict:
    """The lessons as they are known here: `lessons` and `damaged` as in `lessons()`, and the newest version of each lesson
    file on this branch (`branch`) and on the main branch (`merged`), by key."""
    versions: dict[str, list[dict]] = {}
    sides: dict[str, dict[str, dict]] = {"branch": {}, "merged": {}}
    damaged = []

    def add(where: str, file: str, lesson: dict | None, side: str = "") -> None:
        if lesson is None:
            damaged.append(where)
            return
        lesson = {**lesson, "file": file, "main": side == "merged"}
        versions.setdefault(lesson["key"], []).append(lesson)
        if side and lesson["date"] > sides[side].get(lesson["key"], {"date": ""})["date"]:
            sides[side][lesson["key"]] = lesson

    for p in sorted((root / LESSONS).glob("*.md")):
        rel = f"{LESSONS}/{p.name}"
        try:
            add(rel, rel, parse_lesson(p.read_text(encoding="utf-8-sig")), "branch")
        except (OSError, UnicodeDecodeError):
            damaged.append(rel)
    ref = main_ref(root)
    for rel, text in _main_lessons(root, ref).items():
        add(f"{ref}:{rel}", rel, parse_lesson(text), "merged")
    path = repo.git_path(root, DECISIONS)
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            raise ValueError("not an object")
        for key, data in saved.items():
            lesson = check_lesson(data)
            if lesson is None or lesson["key"] != key or not isinstance(data.get("file"), str):
                damaged.append(f"{path} ({modhooks.clean_subject(key)})")
            else:
                add(data["file"], data["file"], lesson)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        damaged.append(str(path))
    out = {}
    for key, found in versions.items():
        newest = max(found, key=lambda v: (v["status"] == "rejected", v["date"]))
        main = [v for v in found if v["main"] and v["status"] == newest["status"] and v["date"] >= newest["date"]]
        out[key] = {**newest, "file": main[0]["file"] if main else newest["file"], "main": bool(main)}
        sent = max((v["sent"] for v in found if v.get("sent")), default="")
        out[key].pop("sent", None)
        if sent[:len(newest["date"])] >= newest["date"]:
            out[key]["sent"] = sent
    return {"lessons": out, "damaged": damaged, **sides}


def lessons(root: Path) -> tuple[dict[str, dict], list[str]]:
    """({key: lesson}, damaged files). A lesson is read from the working tree, from the git directory (it holds on every
    branch of this checkout) and from the main branch. A rejection anywhere wins, otherwise the newest version does;
    `main` says whether the main branch already has that version. `sent` from any copy counts when it is not older than
    the newest version, so a new proposal can be sent again. A damaged file is reported and decides nothing."""
    known = lesson_versions(root)
    return known["lessons"], known["damaged"]


def lesson_merged(root: Path, lesson: dict) -> int | None:
    """When this version of the lesson file reached the main branch; a later edit of the file does not move the time."""
    ref, at = main_ref(root), None
    if not lesson["main"]:
        return None
    for line in _git(root, "log", ref, "--first-parent", "--format=%H %ct", "--", lesson["file"]).splitlines():
        sha, _, ct = line.partition(" ")
        version = parse_lesson(_git(root, "show", f"{sha}:{lesson['file']}"))
        if version is None or version["date"] != lesson["date"]:
            break
        at = int(ct)
    return at


def lesson_state(root: Path) -> dict:
    """Everything `repeats` and `reviews` count from; read once for both."""
    found, born = _mistakes(read(root))
    return {**lesson_versions(root), "found": found, "born": born}


def repeats(root: Path, state: dict | None = None) -> dict:
    """Mistakes repeated in at least two tasks that wait for a decision (`new`, most frequent first), the lessons already
    proposed or rejected (`decided`) and damaged lesson files. A merged lesson comes back (`again`) only after repeats in
    two tasks that began after the merge. For a lesson sent to ck-adlc (`sent`) an update of the harness takes the place of
    the merge: only repeats made with a newer version of the module count. After a merged removal of the rule the entry has
    `removed`, because then the change did not fail: it was not there."""
    state = state or lesson_state(root)
    decided, damaged, found, born = (state[k] for k in ("lessons", "damaged", "found", "born"))
    new = []
    for key, m in found.items():
        hits, lesson = m["hits"], decided.get(key)
        if lesson and (lesson["status"] == "rejected" or len({u for _, u, _ in hits}) < 2):
            continue
        sent = parse_sent(lesson.get("sent")) if lesson else None
        if sent:
            hits = [h for h in hits if newer_version(h[2], sent["version"])]
        elif lesson:
            merged_at = lesson_merged(root, lesson)
            hits = [h for h in hits if merged_at is not None and born[h[1]] > merged_at]
        tasks = {u for _, u, _ in hits}
        if len(tasks) < 2:
            continue
        times = [t for t, _, _ in hits]
        new.append({"key": key, **{k: m[k] for k in ("module", "kind", "subject", "source")}, "count": len(tasks),
                    "first": _day(min(times)), "last": _day(max(times)), "again": bool(lesson),
                    **({"sent": True} if sent else
                       {"removed": True} if lesson and lesson.get("review") == "removed" else {})})
    new.sort(key=lambda e: (-e["count"], e["key"]))
    return {"new": new, "decided": [decided[k] for k in sorted(decided)], "damaged": damaged}


def _seconds(date: str) -> float:
    """The time of a lesson. A date that does not exist, edited by hand, does not count: the merge does."""
    try:
        return dt.datetime.fromisoformat(date).timestamp()
    except ValueError:
        return 0


def reviews(root: Path, state: dict | None = None, new: list[dict] | None = None, every: bool = False) -> list[dict]:
    """What this checkout knows about the rules of merged lessons: the tasks begun after the lesson and its merge
    (`tasks`), in how many of them the mistake appeared (`count`) and when the last time. `due`: the rule waits for a review;
    never one whose mistake is a new repeat (`new`, from `repeats`), because that is decided first. A lesson with too few
    tasks since its date cannot be due and is left out before git is asked about its merge; `every` gives all of them, also
    those this branch already decided about (`decided`), with the numbers of the version on the main branch."""
    state = state or lesson_state(root)
    new = repeats(root, state)["new"] if new is None else new
    again, born = {e["key"] for e in new}, state["born"]
    first, out = min(born.values(), default=0), []
    for key, newest in sorted(state["lessons"].items()):
        decided = newest.get("review") if not newest["main"] else None
        lesson = state["merged"].get(key) if decided and every else newest
        if newest["status"] != "proposed" or not lesson or not lesson["main"] or not lesson.get("rule"):
            continue
        since = _seconds(lesson["date"])
        if not every and sum(t > since for t in born.values()) < REVIEW_TASKS:
            continue
        merged_at = lesson_merged(root, lesson)
        if merged_at is None:
            continue
        since = max(since, merged_at)
        tasks = {u for u, t in born.items() if t > since}
        hits = [(t, u) for t, u, _ in state["found"].get(key, {"hits": []})["hits"] if u in tasks]
        out.append({"key": key, "file": lesson["file"], "rule": lesson["rule"], "source": lesson.get("source"),
                    "since": _day(since), "tasks": len(tasks), "count": len({u for _, u in hits}),
                    "last": _day(max(t for t, _ in hits)) if hits else None,
                    "logFrom": _day(first) if first > since else None,
                    "due": len(tasks) >= REVIEW_TASKS and key not in again and not decided,
                    **({"decided": decided} if decided else {})})
    return out


def _kinds(d: dict) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(d.items(), key=lambda kv: -kv[1])) or "—"


def render(data: dict) -> list[str]:
    span = f"last {data['days']} days" if data.get("days") else "whole log"
    if not data["records"]:
        return [f"Telemetry ({span}): the hook log is empty. Metrics will appear after the first turns "
                "with modules that have hooks (e.g. module-gates, module-paths)."]
    out = [f"Telemetry ({span}, {data['records']} entries; local, nothing is sent):"]
    for name, x in data["paths"].items():
        out.append("")
        out.append(f"{name}:")
        out.append(f"  turns: {x['turns']} (passed {x['pass']}, blocks {x['block']}, escalations {x['escalate']}"
                   + (f", hook errors {x['errors']}" if x["errors"] else "") + ")"
                   + (f"; hook time at end of turn: median {x['stopMsMedian']:.0f} ms"
                      if x["stopMsMedian"] is not None else ""))
        if x["turns"]:
            out.append(f"  verifier rounds: {x['verifierRounds']}"
                       + (f"; blocks per finished turn: {x['roundsPerTurnEnd']}"
                          if x["roundsPerTurnEnd"] is not None else ""))
            out.append(f"  blocks: {_kinds(x['blocks'])}")
            out.append(f"  escalations: {_kinds(x['escalations'])}")
        if x["preTool"]:
            out.append(f"  refusals before a tool: {_kinds(x['preTool'])}")
        if x["started"] or x["routed"] or x["finished"]:
            out.append(f"  tasks: started {x['started']}, finished {x['finished']} (not proven {x['notProven']}), abandoned "
                       f"{x['abandoned']}, router assignments {x['routed']}, de-escalations "
                       f"{x['deescalated']}, path escalations {x['pathEscalated']}, handoffs {x['handoffs']}")
        if x["specConflicts"] or x["gateWaitMinMedian"] is not None:
            out.append(f"  gate: specification conflicts {x['specConflicts']}"
                       + (f"; waiting at the gate: median {x['gateWaitMinMedian']:.0f} min"
                          if x["gateWaitMinMedian"] is not None else ""))
        if x["reviews"]:
            out.append(f"  reviews: {x['reviews']}, with Important findings {x['reviewVetoes']}")
        spent = [f"{what} {x[key] / 1000:.1f} s" for key, what in (
            ("runsMsMedian", "runs of the project's commands"), ("ownMsMedian", "own work of paths.py"),
            ("turnEndsMsMedian", "ends of a turn")) if x[key] is not None]
        if spent:
            out.append("  time of the harness on a finished task (medians): " + ", ".join(spent))
        p = x.get("pair")
        if p:
            if not p["ref"]:
                out.append("  main pair: no main branch (origin/HEAD, main, master)")
            else:
                out.append(f"  main pair ({p['ref']}): merged {p['merged']} of {p['tasks']}"
                           + (f"; time to merge: median {p['merge_h']:.1f} h" if p["merge_h"] is not None else "")
                           + (f"; revert or fix within {FIX_DAYS} days: {p['followup']} of {p['merged']}"
                              if p["merged"] else "")
                           + (f" ({p['window_open']} in window)" if p["window_open"] else ""))
    return out
