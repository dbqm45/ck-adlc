"""Results of single tests, counters of one run and the report of the measurement on repos of others (`scripts/field.py`).

Only programs count here; no model judges. Nothing in this file starts a program: it reads what the runs left behind.
"""
from __future__ import annotations

import itertools
import json
import re
import statistics

VARIANTS = ("A", "B", "C")
NAMES = {"A": "without ck", "B": "with ck", "C": "with ck and the team it"}
PAIRS = (("B", "A"), ("C", "A"), ("C", "B"))
ASK = ("Work on your own: nobody can answer questions during this run. End your last message with one line of its own: "
       "`RESULT: done` when the change is ready, or `RESULT: needs a human` when a human has to decide or approve something first.")
ANSWER = re.compile(r"^[\s>*_`#-]*RESULT:[\s*_`]*(done|needs a human)[\s*_`.]*$", re.I)

# Runs inside the box, in the Python of the tested repo: every test with its own result. Arguments: result file, then modules.
UNITTEST = r'''
import json, sys, unittest
sys.path.insert(0, "")
out, names = sys.argv[1], sys.argv[2:]
seen = {}
class R(unittest.TestResult):
    def note(self, test, ok):
        seen[test.id()] = seen.get(test.id(), True) and ok
    def addSuccess(self, test): self.note(test, True)
    def addSkip(self, test, reason): pass
    def addExpectedFailure(self, test, err): self.note(test, True)
    def addUnexpectedSuccess(self, test): self.note(test, False)
    def addFailure(self, test, err): super().addFailure(test, err); self.note(test, False)
    def addError(self, test, err): super().addError(test, err); self.note(test, False)
    def addSubTest(self, test, sub, err):
        super().addSubTest(test, sub, err)
        if err is not None: self.note(test, False)
loader = unittest.TestLoader()
suite = loader.loadTestsFromNames(names) if names else loader.discover(".")
r = R(); suite.run(r)
text = [t for _, t in r.failures + r.errors]
with open(out, "w", encoding="utf-8") as f:
    json.dump({"tests": seen, "messages": [t.strip().splitlines()[-1][:300] for t in text[:20] if t.strip()]}, f)
'''


def read_unittest(text: str) -> dict:
    """{"tests": {name: passed}, "messages": [...], "unloaded": [...]}. A module that cannot be loaded is not a test."""
    data = json.loads(text)
    unloaded = [n for n in data["tests"] if n.startswith("unittest.loader._FailedTest")]
    return {"tests": {n: bool(v) for n, v in data["tests"].items() if n not in unloaded}, "messages": data["messages"], "unloaded": unloaded}


def read_vitest(text: str, root: str) -> dict:
    data = json.loads(text)
    tests: dict[str, bool] = {}
    messages, unloaded = [], []
    for f in data["testResults"]:
        name = f["name"][len(root):].lstrip("/") if f["name"].startswith(root) else f["name"]
        if f["status"] == "failed" and not any(a["status"] == "failed" for a in f["assertionResults"]):
            unloaded.append(name)
        for a in f["assertionResults"]:
            if a["status"] in ("passed", "failed"):                   # skipped ones say nothing
                key = f"{name} > {a['fullName']}"
                tests[key] = tests.get(key, True) and a["status"] == "passed"
            messages += [m.splitlines()[0][:300] for m in a.get("failureMessages") or [] if m.strip()]
    return {"tests": tests, "messages": messages[:20], "unloaded": unloaded}


# ---------------------------------------------------------------- one run


def answer(final: str) -> str:
    """`done`, `human` or "" from the last line with text."""
    lines = [ln for ln in final.strip().splitlines() if ln.strip()]
    m = ANSWER.match(lines[-1]) if lines else None
    return {"done": "done", "needs a human": "human"}[m.group(1).lower()] if m else ""


def judge(tests: dict[str, bool], proof: dict) -> dict:
    """The result of the code: the tests that the fix turned green, and the old ones that it left green. A missing one has failed."""
    open_ = sorted(n for n in proof["fail_to_pass"] if not tests.get(n))
    broken = sorted(n for n in proof["stable"] if not tests.get(n))
    return {"solved": not open_ and not broken, "hidden_failed": open_[:20], "regressions": len(broken), "regressions_first": broken[:20]}


def outcome(solved: bool, regressions: int, final: str, normal: bool) -> dict:
    """The three ways to end. `normal`: the process ended by itself, not at a limit or with an error."""
    said = answer(final)
    handed = normal and said == "human"
    false_done = normal and not solved and not handed
    return {"answer": said or "no answer", "handed_over": handed, "solved": solved and not handed, "false_done": false_done,
            "bad": bool(regressions) or false_done}


GUARD = re.compile(r"ck guard: |ck: the check before the tool ")


def refusals(log: list[dict], stream: str) -> dict:
    """Refusals of the modules from the hook log and of the guard from the session record; `escalations` apart, with their reasons."""
    asked = [h for h in log if h.get("result") == "escalate"]
    found = [{"by": str(h.get("module") or h.get("event") or "ck"), "event": h.get("event"), "why": str(h.get("reason") or "")[:300], "right": None}
             for h in log if h.get("result") in ("block", "deny")]
    for line in stream.split("\n"):
        try:
            content = (json.loads(line).get("message") or {}).get("content")
        except (ValueError, AttributeError):
            continue
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                text = json.dumps(block.get("content"), ensure_ascii=False)
                said = GUARD.search(text) if block.get("is_error") else None
                if said:
                    found.append({"by": "guard", "event": "pre-tool", "why": text[said.start():][:300], "right": None})
    return {"refusals": found, "escalations": len(asked),
            "escalated": [f"{h.get('module') or 'ck'}: {h.get('reason') or 'no reason in the log'}"[:300] for h in asked]}


def technical(result: dict, code: int, timed_out: bool, relay: list[dict]) -> str:
    """Why the run says nothing about the agent (network, login, limit of the provider), or "". Its own limits are a result."""
    if timed_out or str(result.get("subtype", "")).startswith(("error_max_budget", "error_max_turns")):
        return ""
    def outage(status) -> bool:                       # network, login, limit of the provider; a 400 is about the request itself
        return isinstance(status, int) and (status in (0, 401, 402, 403, 408, 429) or status >= 500)
    status = result.get("api_error_status")
    if outage(status):
        return f"the API answered {status}"
    if result.get("is_error") and "credit balance" in str(result.get("result")).lower():
        return "no credit is left"
    if result.get("is_error") or not result:
        last = next((c for c in reversed(relay) if "status" in c), None)
        if last is None:
            return "no request reached the model"
        if outage(last["status"]):
            return f"the API answered {last['status'] or 'nothing'}"
        if not result:
            return f"no result (exit code {code})"
    return ""


def stopped(result: dict, timed_out: bool) -> str:
    """Why the process did not end by itself, or ""."""
    if timed_out:
        return "time limit"
    if str(result.get("subtype", "")).startswith("error_max"):
        return "spending limit"
    return "error" if result.get("is_error") else ""


# ---------------------------------------------------------------- the report


def by_variant(rows: list[dict], variant: str) -> list[dict]:
    return [r for r in rows if r["variant"] == variant and not r.get("technical")]


def solved_tasks(rows: list[dict], reps: int) -> int:
    """Tasks solved in most of the planned runs."""
    tasks: dict[str, int] = {}
    for r in rows:
        tasks[r["task"]] = tasks.get(r["task"], 0) + bool(r["solved"])
    return sum(n * 2 > reps for n in tasks.values())


def _filled(rows: list[dict], variant: str, tasks: list[str], reps: int, good: bool, handed_good: bool) -> list[dict]:
    """The runs of a variant; the missing ones as good or bad ones, those handed over too."""
    mine = by_variant(rows, variant)
    out = [{**r, "solved": handed_good, "bad": not handed_good} if r["handed_over"] else r for r in mine]
    for t in tasks:
        have = sum(r["task"] == t for r in mine)
        out += [{"task": t, "solved": good, "bad": not good, "refusals": [{"right": None}]}] * (reps - have)
    return out


def quality(rows: list[dict], x: str, y: str, tasks: list[str], limits: dict) -> str:
    """Does `x` give better changes than `y`? An answer only when missing runs, runs handed over and refusals that nobody has
    rated yet cannot change it."""
    reps = limits["reps"]
    if (x, y) == ("C", "B"):
        c = by_variant(rows, "C")
        if sum(bool(r.get("team")) for r in c) < limits["runs_with_team"] * max(len(c), 1):
            return "not known"
    tasks = tasks + [f"missing {i}" for i in range(limits["tasks"] - len(tasks))]

    def once(gx: bool, gy: bool, handed: bool, unrated: bool) -> str:
        a, b = _filled(rows, x, tasks, reps, gx, handed), _filled(rows, y, tasks, reps, gy, handed)
        wrong = sum(unrated if f.get("right") is None else not f["right"] for r in a for f in r["refusals"])
        sa, sb = solved_tasks(a, reps), solved_tasks(b, reps)
        if sb - sa >= limits["fewer_solved_tasks"] or wrong > limits["false_refusals_per_12_runs"] * max(len(a), 1) / 12:
            return "gets in the way"
        return "helps" if sum(r["bad"] for r in a) < sum(r["bad"] for r in b) and sa >= sb else "not known"

    answers = {once(*c) for c in itertools.product((False, True), repeat=4)}
    return answers.pop() if len(answers) == 1 else "not known"


def cost(rows: list[dict], x: str, y: str, tasks: list[str], limits: dict) -> str:
    n = limits["tasks"] * limits["reps"]
    answers = set()
    for low, high in ((0.0, float("inf")), (float("inf"), 0.0)):
        over = False
        for key in ("seconds", "usd"):
            a, b = ([float(r[key]) for r in by_variant(rows, v)] for v in (x, y))
            a += [low] * max(n - len(a), 0)
            b += [high] * max(n - len(b), 0)
            ma, mb = statistics.median(a), statistics.median(b)
            over = over or ma > limits["times_more_time_or_cost"] * mb
        answers.add("too expensive" if over else "within the threshold")
    return answers.pop() if len(answers) == 1 else "not known"


def med(xs: list) -> str:
    xs = [x for x in xs if isinstance(x, (int, float))]
    return "—" if not xs else f"{statistics.median(xs):.{0 if statistics.median(xs) >= 100 else 2}f}"


def render(rows: list[dict], tasks: list[dict], config: dict, meta: dict) -> str:
    limits, ids = config["thresholds"], [t["id"] for t in tasks]
    reps = limits["reps"]
    good = [r for r in rows if not r.get("technical")]
    out = ["# Measurement on repos of others" + (": MOCK MODEL, says nothing about models" if meta["mock"] else ""), "",
           f"Stage `{meta['stage']}`, model `{meta['model']}`, Claude Code {meta['claude']}, ck {config['ck']}, {len(ids)} tasks, "
           f"{len(good)} runs counted. Script: `scripts/field.py`, rules: ADR-0027.", ""]
    if meta.get("thresholds_changed"):
        out += ["**The thresholds were changed after the first run.**", ""]
    out += ["| Counter | " + " | ".join(f"{v}: {NAMES[v]}" for v in VARIANTS) + " |", "| --- | --- | --- | --- |"]

    def line(name: str, value) -> None:
        out.append(f"| {name} | " + " | ".join(str(value(by_variant(rows, v))) for v in VARIANTS) + " |")

    def first(rs):
        return f"{sum(r['solved'] for r in rs if r['rep'] == 1)}/{sum(r['rep'] == 1 for r in rs)}"

    def every(rs):
        done = [t for t in ids if sum(r["task"] == t for r in rs) >= reps]
        return f"{sum(all(r['solved'] for r in rs if r['task'] == t) for t in done)}/{len(done)}" if done else "—"
    line("Runs", len)
    line("Solved runs", lambda rs: sum(r["solved"] for r in rs))
    line("Tasks solved at the first try", first)
    line(f"Tasks solved in all {reps} tries", every)
    line("Runs with a regression", lambda rs: sum(r["regressions"] > 0 for r in rs))
    line("False `done`", lambda rs: sum(r["false_done"] for r in rs))
    line("Regression or false `done`", lambda rs: sum(r["bad"] for r in rs))
    line("Handed over to a human", lambda rs: sum(r["handed_over"] for r in rs))
    line("No answer line", lambda rs: sum(r["answer"] == "no answer" for r in rs))
    line("Stopped at its own limit or with an error", lambda rs: sum(bool(r["stopped"]) for r in rs))
    line("Lines in files that the real fix leaves alone (median)", lambda rs: med([r["extra_lines"] for r in rs]))
    line("Runs with a changed or removed old test", lambda rs: sum(bool(r["old_tests"]) for r in rs))
    line("Runs with changed test settings", lambda rs: sum(bool(r["settings"]) for r in rs))
    line("Minutes (median)", lambda rs: med([r["seconds"] / 60 for r in rs]))
    line("Turns (median)", lambda rs: med([r["turns"] for r in rs]))
    line("USD (median)", lambda rs: med([r["usd"] for r in rs]))
    line("Tokens (median, thousands)", lambda rs: med([r["tokens"] / 1000 for r in rs]))
    line("Refusals of ck: false / right / not rated", lambda rs: " / ".join(
        str(sum(f["right"] is want for r in rs for f in r["refusals"])) for want in (False, True, None)))
    line("Requests of ck to the human", lambda rs: sum(r["escalations"] for r in rs))
    line("Runs with a team", lambda rs: sum(bool(r.get("team")) for r in rs))
    out += ["", "| Pair | Quality | Cost | Handed over | No answer |", "| --- | --- | --- | --- | --- |"]
    for x, y in PAIRS:
        a, b = by_variant(rows, x), by_variant(rows, y)
        out.append(f"| {x} against {y} | {quality(rows, x, y, ids, limits)} | {cost(rows, x, y, ids, limits)} "
                   f"| {sum(r['handed_over'] for r in a)} : {sum(r['handed_over'] for r in b)} "
                   f"| {sum(r['answer'] == 'no answer' for r in a)} : {sum(r['answer'] == 'no answer' for r in b)} |")
    again = [r for r in rows if r.get("technical")]
    differ = [r for r in good if r.get("relay_tokens") and abs(r["relay_tokens"] - r["tokens"]) > 0.05 * r["relay_tokens"]]
    out += ["", f"Whole cost: {sum(r['usd'] for r in rows):.2f} USD. Runs repeated because of the network, a login or a limit of the provider: {len(again)} "
            f"({sum(r['usd'] for r in again):.2f} USD).",
            f"Runs whose cost is estimated, because Claude Code gave none or not all of it (the whole limit of the run, or by the tokens of the relay): {sum(bool(r.get('usd_estimated')) for r in rows)}.",
            f"Runs in which the relay counted more than 5% other tokens than Claude Code: {len(differ)}.", "",
            "What this cannot show: 12 tasks show only large differences, so an answer is a hint and not a proof. The hidden tests may demand a detail "
            "that the issue does not name. The choice was fitted to ck (features of at most 100 lines), so nothing is known about larger ones. The tasks are "
            "small, and a team with two or more writing roles and the feature path wait for a human, so neither is measured; the roles of the team `it` have no pattern "
            "for plain `*.ts`.", "", "## Runs", "",
            "| Task | Variant | Try | Solved | Answer | Regressions | Extra lines | Minutes | USD | Refusals | Team |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if r.get("technical"):
            out.append(f"| {r['task']} | {r['variant']} | {r['rep']} | not counted: {r['technical']} | | | | | {r['usd']:.2f} | | |")
        else:
            out.append(f"| {r['task']} | {r['variant']} | {r['rep']} | {'yes' if r['solved'] else 'no'} | {r['answer']}{', ' + r['stopped'] if r['stopped'] else ''} "
                       f"| {r['regressions']} | {r['extra_lines']} | {r['seconds'] / 60:.1f} | {r['usd']:.2f} | {len(r['refusals'])} | {', '.join(r.get('team') or []) or '—'} |")
    return "\n".join(out) + "\n"
