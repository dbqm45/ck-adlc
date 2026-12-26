"""module-paths: the report of a finished task and the time of the harness on it (ADR-0024).

`finish` and `verify` save in the state what they ran and found (`save`). `text_of` makes the report from this alone, not from the
task file, so nobody can leave out what was not proven. The same text without the time is the section `## Report` of the
task file.

Every command of `paths.py` on a task adds one line to `times.jsonl` next to the hook log. `paths.py` runs as `__main__`
and the other files import a second copy of it, so the clock of the running command is here.

This file is a library of `paths.py` and `feature.py`; it has no entry point of its own.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P  # noqa: E402
import proof as R  # noqa: E402
import feature as F  # noqa: E402

TITLE = "Report"                          # section of the task file
FIXED = {"feature": "Approval", "bug": "After the fix", "quick": "DoD"}      # the last section of a new task file
RECORDS = ("Tests", "Proof")              # sections written by a proof after it; the report is always after them
LAST = "Not in this report: the verifiers and hooks at the end of the turn, and the review."
WAITS = "waits for the human"
TIMES = "times.jsonl"
TIMES_MAX = 5 * 1024 * 1024               # as the hook log: then it moves to `times.1.jsonl`
TITLE_CHARS = 120


# ---------------------------------------------------------------- what the proof saves


def flat(text) -> str:
    """Text of the agent or of a program as a part of one line: line ends and control characters are visible."""
    return "".join(c if unicodedata.category(c)[0] != "C" and c not in "\u2028\u2029"
                   else c.encode("unicode_escape").decode() for c in str(text))


def fails(code: int, expect: str | None) -> str:
    if code == 0:
        return "passes"
    return f"fails with the expected message `{flat(expect)}` ({R.ended(code)})" if expect else R.ended(code)


def requirement(r: dict, form: str, rec: dict) -> dict:
    """What the report says about one requirement of a feature."""
    n, first = r["n"], re.sub(r"^\d+[.)]\s+", "", r["body"].split("\n")[0])
    name = f"requirement {n}: {flat(first if len(first) <= TITLE_CHARS else first[:TITLE_CHARS] + '…')}"
    if form == "manual":
        return {"checked": [name, "  no command: it is checked by hand"], "open": [],
                "hand": [f"requirement {n} is checked by hand ({flat(rec['manual'])})"]}
    res, brk = rec["result"], rec["break"]
    found = {"passes": "its test passes before the change, so only the break shows that it checks something",
             "inside": "its tests are inside the code, so they did not run on the old version"}
    notes = [found.get(form), only_own(res), rec.get("note") and flat(rec["note"]),
             rec.get("with") and f"added to the old version with `--with`: {flat(', '.join(map(str, rec['with'])))}",
             brk.get("load") and "`--load`: with the break the code may fail to load, so its test may not have run"]
    return {"checked": [name, f"  command: {flat(rec['cmd'])}",
                        "  on the old version: " + ("not run" if form == "inside" else fails(res["old"], rec["expect"])),
                        f"  on the final version: {fails(res['final'], None)}",
                        f"  with the break: {fails(res['break'], brk['expect'])}"],
            "open": [f"requirement {n}: {note}" for note in notes if note], "hand": []}


def bug(rec: dict, res: dict) -> dict:
    notes = [only_own(res), rec.get("load") and f"`--load`: {P.LOAD_NOTE}"]
    return {"checked": ["the bug", f"  command: {flat(rec['cmd'])}", f"  on the old version: {fails(res['old'], rec['expect'])}",
                        f"  on the final version: {fails(res['final'], None)}"],
            "open": [f"the bug: {note}" for note in notes if note], "hand": []}


def quick(rec: dict, res: dict, unproven: str | None, limits: list[str]) -> dict:
    """`limits`: what is over the limits of a quick change."""
    out = ["the quick change"] + ([
        f"  command: {flat(rec['cmd'])}", f"  on the old version: {fails(res['old'], None if unproven else rec['expect'])}",
        f"  on the final version: {fails(res['final'], None)}"] if rec.get("cmd") else ["  no command was run"])
    return {"checked": out, "open": not_proven(unproven) + (
        [f"the change is over the limits of a quick change and needs a plan: {flat('; '.join(limits))}"] if limits else []), "hand": []}


def not_proven(why: str | None) -> list[str]:
    return [f"the task is not proven, because {flat(why)}"] if why else []


def only_own(res: dict) -> str:
    return "on the old version the test ran with only its own test files, because with all of them the run ended in another way" \
        if res.get("files") == "only its own" else ""


def save(state: dict, text: str | None, parts: list[dict], old: dict, more: list[str], answers=()) -> None:
    """The saved proof of the report, in the state; `more`: other open points, `answers`: the answers of other modules."""
    out = {k: [x for part in parts for x in part[k]] for k in ("checked", "open", "hand")}
    out["open"] += more
    approved = state.get("approved") or {}
    if approved.get("despite_conflict"):
        out["open"].append("the spec was approved despite a conflict with the domain ("
                           f"{who(approved)}): {flat((state.get('review') or {}).get('notes') or F.NO_COMMENTS)}")
    if text is None:
        out["open"].append("there was no readable task file at the proof, so its text was not compared and has no records")
    said = f"old tests on the new code: {old['result']}, because {flat(old['reason'])}"
    out["old"] = [said] + ([f"  command: {flat(old['command'])}"] if old.get("command") else [])
    if F.in_doubt(old):
        out["hand"].append(said)
    for title, files in F.judged(old):
        out["open"] += [f"for the review: {title}:", *(f"  - {flat(f)}" for f in files)]
    others = [f"{a['module']}: {flat(x)}" for a in answers for x in a["lines"]]
    out["open"] += [f"{a['module']}: {flat(x)}" for a in answers for x in a["open"]]
    state["report"] = {**out, **({"others": others} if others else {}), "text": own_text(state, text) if text is not None else None, "proof": dict(state["proof"])}


def saved(state: dict) -> dict | None:
    """The saved report of this very proof. An older module makes a proof and leaves the report of the one before it."""
    found = state.get("report")
    return found if isinstance(found, dict) and state.get("proof") and found.get("proof") == state["proof"] else None


def own_text(state: dict, text: str) -> list[str]:
    """What the task says, with its title, which the hash of a feature spec does not cover."""
    return [F.header(text).get("title", ""), F.task_text(state["path"], text)]


def who(entry: dict) -> str:
    by = flat(entry.get("by") or "the human")
    return f"{by if by.startswith('by ') else 'by ' + by}, {flat(entry.get('at'))}"


# ---------------------------------------------------------------- the report


def text_of(state: dict, spent: list[str], stale: str = "") -> str:
    """The report; `spent`: the lines about the time, `stale`: why the proof does not hold any more."""
    kept, status = state["report"], f"`{state['status']}`"
    check = state.get("check") or {}
    answer = WAITS if state["status"] == P.TO_CHECK else f"confirmed {who(check)}"
    points = kept["open"] + [f"{x}: {answer}" for x in kept["hand"]]
    return "\n".join([
        *([f"THIS REPORT DOES NOT HOLD ANY MORE: {flat(stale)}. Make the proof again: {again(state)}."] if stale else []),
        f"Report of the harness: {flat(state.get('title', ''))}",
        f"Path: {state['path']}. Status: {f'not proven now, before the change it was {status}' if stale else status}. "
        f"Proof from {state['proof']['at']}.",
        "", "What was checked:", *map(item, kept["checked"]), *map(item, kept["old"]),
        *(["", "From other modules (said by them, not proven by the harness):", *map(item, kept["others"])] if kept.get("others") else []),
        *(["", *spent] if spent else []),
        "", "Open points:", *map(item, points or ["none"]), "", LAST])


def item(line: str) -> str:
    return line if line.startswith("  ") else f"- {line}"


def again(state: dict) -> str:
    return f"`python {P.SELF} {'verify' if state['path'] == 'bug' else 'finish'}`"


def printed(root: Path, state: dict) -> str:
    """The report inside the command that made the proof or the confirmation."""
    return text_of(state, spent(root, state, running=True)) + "\n"


def outdated(root: Path, state: dict) -> str:
    """Why the saved proof does not cover the task as it is now, or an empty text."""
    before, text = state["report"]["text"], F.read_spec(root / state["file"])      # `before` None: there was no file at the proof
    if text is None and before is not None:
        return f"the task file {state['file']} is missing or cannot be read, so its text cannot be compared"
    if before is not None and own_text(state, text) != before:
        return "the text of the task changed after the proof"
    try:
        same = R.final_tree(root, state["base"], P.settings_from_ck(root)) == state["proof"]["tree"]
    except (R.ProofError, OSError) as e:
        return f"the files cannot be compared with the proof ({e})"
    return "" if same else "the code or a test changed after the proof"


def cmd_report(args, root: Path) -> int:
    state = P.load_state(root)
    if not state:
        return F.refuse("no report: there is no active task here")
    if state.get("status") == "escalated":
        return F.refuse(f"no report: the change {state['file']} went to the human, because it is over the limits of a quick change and "
                        f"needs a plan: {flat(state.get('limits') or 'see the message at the end of the turn')}")
    if state.get("status") not in P.FINISHED or not state.get("proof"):
        return F.refuse(f"no report: the task {state['file']} has no proof (status `{state.get('status')}`). Make it: {again(state)}")
    if not saved(state):
        return F.refuse("no report: the proof was made by an older version of module-paths, which did not save what the report "
                        f"needs. Make it again: {again(state)}")
    stale = outdated(root, state)
    print(text_of(state, spent(root, state), stale))
    return 1 if stale else 0


# ---------------------------------------------------------------- the section in the task file


def records_at(text: str, two: list) -> int | None:
    """Which of these `##` headings is the first one with records of a proof; None without any after the text of the task. The
    human may add any heading after the records, so only the first fixed section of the path of the task counts."""
    known = FIXED.get(F.header(text).get("Path", ""))
    titles = (known,) if known else tuple(FIXED.values())
    fixed = next((i for i, h in enumerate(two) if h[1] in titles), len(two))
    return next((i for i, h in enumerate(two) if h[1] in RECORDS and i > fixed), None)


def has_records(text: str) -> bool:
    return records_at(text, [h for h in F.headings(text) if h[0] == 2]) is not None


def records_hash(text: str) -> str:
    """The hash of the records that the last proof wrote, with its tree and time, to recognize a file of another proof. The
    same for the text before it is written and after it is read."""
    text = re.sub("\r\n?", "\n", text)
    two = [h for h in F.headings(text) if h[0] == 2]
    at = records_at(text, two)
    records = "" if at is None else text[two[at][3]:two[at + 1][2] if at + 1 < len(two) else len(text)].strip()
    return hashlib.sha256(records.encode("utf-8", "replace")).hexdigest()


def without_section(text: str) -> str:
    """The task file without the report of the harness: a section with this name before the records is a part of the task."""
    two = [h for h in F.headings(text) if h[0] == 2]
    after = records_at(text, two)
    for i in reversed(range(len(two) if after is None else after + 1, len(two))):
        if two[i][1] == TITLE:
            rest = text[two[i + 1][2]:] if i + 1 < len(two) else ""
            text = text[:two[i][2]].rstrip("\n") + "\n" + ("\n" + rest if rest else "")
    return text


def with_section(text: str, state: dict) -> str:
    """The task file with the report as its last section. In a code block nothing of it is markup."""
    return without_section(text).rstrip("\n") + "\n\n" + P.section(TITLE, f"```text\n{text_of(state, [])}\n```")


# ---------------------------------------------------------------- time


class Clock:
    began = 0.0                           # of the running command
    runs = 0.0                            # seconds of the commands of the project in it
    more: dict = {}                       # other fields of its record


def begin(at: float) -> None:
    Clock.began, Clock.runs, Clock.more = at, 0.0, {}


def so_far() -> tuple[int, int]:
    """Milliseconds of the running command: all, and its runs."""
    return round((time.monotonic() - Clock.began) * 1000), round(Clock.runs * 1000)


def note(root: Path, task: str, command: str, code: int) -> None:
    """One record of a command; an error changes nothing."""
    ms, runs = so_far()
    path = P.log_file(root).with_name(TIMES)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > TIMES_MAX:
            os.replace(path, path.with_name("times.1.jsonl"))
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "task": task, "command": command, "exit": code, "ms": ms, "runs": runs, **Clock.more}) + "\n")
    except OSError:
        pass


# The next functions are the same in `src/ck/stats.py`, because a module does not import the core (a test compares them)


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


def span(ms: float) -> str:
    seconds = ms / 1000
    return f"{seconds:.1f} s" if seconds < 60 else f"{int(seconds // 60)} min {int(seconds % 60)} s"


def spent(root: Path, state: dict, running: bool = False) -> list[str]:
    """The lines about the time. `running`: inside the command that finishes the task, up to now."""
    log, task = P.log_file(root), state["file"]
    commands = command_time(records_of(log.with_name(TIMES)), task, not running)
    turns = turn_time(records_of(log), task, not running)

    def part(kind: str) -> str:
        return " (counted from `resume`: work in another checkout is not in it)" if kind == "resume" else ""

    out = ["Time of the harness on this task:"]
    if commands:
        runs, own, kind = commands
        if running:
            all_ms, runs_ms = so_far()
            runs, own = runs + runs_ms, own + all_ms - runs_ms
        asked = any(isinstance(h, dict) and h.get("event") == "task" for h in P.installed(root).get("hooks") or [])
        others = " with the answers of other modules" if asked else ""
        out += [f"- runs of the project's commands (tests, builds, `prepare`): {span(runs)}{part(kind)}",
                f"- own work of `paths.py`{others}: {span(own)}{part(kind)}"]
    else:
        out.append(f"- runs and own work: not known, because `{TIMES}` does not have the beginning of this task or its proof")
    if turns:
        ms, n, kind = turns
        out.append(f"- ends of a turn with their verifiers: {span(ms)}, {n} time{'' if n == 1 else 's'}"
                   + ("; the end of this turn is not in it" if running else "") + part(kind))
    else:
        out.append("- ends of a turn: not known, because the hook log does not have the beginning of this task or its proof")
    return out
