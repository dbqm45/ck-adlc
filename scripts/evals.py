"""Measurements before the design of the task paths (`docs/pomiary-plan.md`), track A: mock model.

The real CLIs (Claude Code, Gemini CLI, Codex), a real `ck` installation with a measurement module, instead of a model
`scripts/mockmodel.py`. The mock plays an "ideal model" from a table fixed in advance, so every result has a known
expected value: the measuring tool itself (reading the session, counting, report) checks that the report matches it.
Mock results say nothing about models. The only measurement valid without a model is the visibility of the skill list
in P1: what the CLI really sends to the model (names and descriptions), because it depends on the tool, not the model.

    python scripts/evals.py p1 [--only claude,gemini,codex] [--sizes 20,60,180] [--quick] [--out DIRECTORY]
    python scripts/evals.py p0 [--only claude] [--k 3] [--human evals/p0/human-ratings.example.json]
    python scripts/evals.py paths [--measures p2,p3,p5] [--only …] [--k 1] [--quick]   (scripts/evals_paths.py)

- **P1:** a catalog of artificial skills on disjoint topics (module `module-p1`), requests "should activate"
  and "should not", variants: `auto` (the request alone), `explicit` (the skill's name in the request), `command`
  (`/ck:p1`). Result: the skill call read from the tool's session record, precision and recall, and the visibility of
  names and descriptions.
- **P0:** calibration of the judge: diffs from `evals/p0/diffs/`, the card `evals/p0/rubric.md`, human ratings
  from a JSON file, model ratings through the CLI (k times). Result: agreement, weighted kappa and the spread of
  ratings of the same diff.

Resuming: results are appended to `results.jsonl` in `--out`; a run already saved is skipped.
Exit code 1 when a mock result differs from the expected one or any CLI failed.

Track B (a paid measurement on a real model, for now only Claude Code) runs only with the human's consent
for the given stage, with a cost limit:

    python scripts/evals.py p0 --only claude --model claude-sonnet-5-6 --consent p0 --budget 5 \
        --human evals/p0/human-ratings.json

- `--consent` must name exactly the stage being run (`p0`, `p1` or `paths:<measures>`, e.g. `paths:p2,p5`);
  another stage needs separate consent. An agent does not pass `--consent` without explicit human consent in the
  conversation.
- `--budget` (USD, required) stops the measurement when the total cost of the runs reaches the limit; each run
  additionally has `claude --max-budget-usd` (`--run-budget`). The cost comes from the `claude` result (with
  a subscription it is a notional value). An interrupted measurement resumes with the same command: saved runs are
  skipped.
- Login as in `scripts/live.py`: `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` in the environment, and in a cloud
  session the session's provider (`ANTHROPIC_BASE_URL`). On a real model the report does not compare the results with
  the mock table; it shows the measured values, the cost and pass@1 and pass^k.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import behavior  # noqa: E402
from conformance import run  # noqa: E402
from mockmodel import MockModel, Request, Step  # noqa: E402

TOOLS = ("claude", "gemini", "codex")
EVALS = ROOT / "evals"

# ---------------------------------------------------------------- reading the session (shared by mock and models)


@dataclass
class Session:
    text: str = ""                                   # the model's last answer
    skills: list[str] = field(default_factory=list)  # called skills, in order
    ok: bool = True                                  # the CLI ended correctly and produced a record
    error: str = ""
    raw: str = ""
    cost: float = 0.0                                # USD from the CLI result (real model only)


@dataclass
class Live:
    """Paid measurement (track B): model, limit of the total cost and limit of a single run."""
    model: str
    budget: float
    run_budget: float
    spent: float = 0.0
    runs: int = 0
    failed: int = 0


LIVE: Live | None = None
AUTH_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")


SESSION_VARS = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT")


class BudgetExceeded(Exception):
    pass


def _lines(stdout: str) -> list[dict]:
    out = []
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


SKILL_FILE = re.compile(r"([A-Za-z0-9_.:-]+)/SKILL\.md")


def parse_claude(stdout: str) -> Session:
    """`claude -p --output-format stream-json --verbose`: the Skill tool in the assistant's messages."""
    s = Session(ok=False)
    for ev in _lines(stdout):
        if ev.get("type") == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    s.skills.append(str((block.get("input") or {}).get("skill", "")))
        elif ev.get("type") == "result":
            s.ok = not ev.get("is_error", False)
            s.text = str(ev.get("result") or "")
            s.cost = float(ev.get("total_cost_usd") or 0)
    return s


def parse_gemini(stdout: str) -> Session:
    """`gemini -p --output-format stream-json`: the activate_skill tool."""
    s = Session(ok=False)
    parts: list[str] = []
    for ev in _lines(stdout):
        t = ev.get("type")
        if t == "tool_use" and ev.get("tool_name") == "activate_skill":
            s.skills.append(str((ev.get("parameters") or {}).get("name", "")))
        elif t == "message" and ev.get("role") == "assistant":
            parts.append(str(ev.get("content") or ""))
        elif t == "result":
            s.ok = ev.get("status") == "success"
    s.text = "".join(parts)
    return s


def parse_codex(stdout: str) -> Session:
    """`codex exec --json`: Codex has no skill tool; the model reads the SKILL.md file with a shell command."""
    s = Session(ok=False)
    for ev in _lines(stdout):
        item = ev.get("item") or {}
        if ev.get("type") == "item.completed" and item.get("type") == "command_execution":
            for name in SKILL_FILE.findall(str(item.get("command") or "")):
                s.skills.append(name)
        elif ev.get("type") == "item.completed" and item.get("type") == "agent_message":
            s.text = str(item.get("text") or "")
        elif ev.get("type") == "turn.completed":
            s.ok = True
    return s


PARSERS = {"claude": parse_claude, "gemini": parse_gemini, "codex": parse_codex}
PROTOCOL = {"claude": "anthropic", "gemini": "gemini", "codex": "openai"}


def run_tool(tool: str, repo: Path, env: dict, mock: MockModel, prompt: str) -> subprocess.CompletedProcess:
    if tool == "claude" and LIVE is not None:
        e = {k: v for k, v in env.items() if not k.startswith("ANTHROPIC_")}
        if any(os.environ.get(k) for k in AUTH_VARS[:3]):
            e.update({k: os.environ[k] for k in AUTH_VARS if os.environ.get(k)})
        else:                                       # cloud session: the session's provider, like live.py --host-auth
            e.update({k: v for k, v in os.environ.items() if k.startswith(("ANTHROPIC_", "CLAUDE_"))
                      and k not in SESSION_VARS})
        # without CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: in an organization's session it blocks fetching its settings
        # ("couldn't load your organization's settings", turn_setup_failed) and no run starts
        e.update({"CLAUDE_CONFIG_DIR": str(Path(env["HOME"]) / ".claude"), "DISABLE_AUTOUPDATER": "1"})
        e.pop("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", None)
        for k in ("NO_PROXY", "no_proxy"):           # the mock narrows them to localhost; the provider needs them
            if k in os.environ:
                e[k] = os.environ[k]
            else:
                e.pop(k, None)
        return run(["claude", "-p", prompt, "--output-format", "stream-json", "--verbose", "--model", LIVE.model,
                    "--permission-mode", "bypassPermissions", "--max-budget-usd", f"{LIVE.run_budget:.2f}"],
                   repo, e, timeout=900)
    if tool == "claude":
        e = {**env, "ANTHROPIC_BASE_URL": mock.url, "ANTHROPIC_API_KEY": "sk-ant-evals",
             "CLAUDE_CONFIG_DIR": str(Path(env["HOME"]) / ".claude"), "DISABLE_AUTOUPDATER": "1",
             "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        return run(["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
                    "--permission-mode", "bypassPermissions"], repo, e, timeout=240)
    if tool == "gemini":
        behavior.gemini_home(repo, env)
        e = {**env, "GEMINI_API_KEY": "evals", "GOOGLE_GEMINI_BASE_URL": mock.url}
        return run(["gemini", "-p", prompt, "--approval-mode", "yolo", "--output-format", "stream-json"],
                   repo, e, timeout=240)
    return run(["codex", "exec", "--json", "--dangerously-bypass-approvals-and-sandbox",
                "--dangerously-bypass-hook-trust", prompt], repo, behavior.codex_env(repo, env, mock), timeout=240)


def session(tool: str, repo: Path, env: dict, mock: MockModel, prompt: str) -> Session:
    if LIVE is not None and LIVE.spent >= LIVE.budget:
        raise BudgetExceeded(f"cost limit {LIVE.budget:.2f} USD reached ({LIVE.spent:.2f} USD, "
                             f"{LIVE.runs} runs)")
    try:
        proc = run_tool(tool, repo, env, mock, prompt)
    except subprocess.TimeoutExpired:
        return Session(ok=False, error="the CLI did not finish in time")
    s = PARSERS[tool](proc.stdout)
    s.raw = proc.stdout
    if LIVE is not None:
        LIVE.spent += s.cost
        LIVE.runs += 1
        LIVE.failed = 0 if s.ok else LIVE.failed + 1
        if LIVE.failed >= 3:                         # three failures in a row: the environment, not the model
            raise BudgetExceeded("three runs in a row did not reach the model: " + (proc.stderr or proc.stdout)[-300:])
    if proc.returncode != 0:
        s.ok = False
    if not s.ok:
        s.error = (proc.stderr or proc.stdout)[-300:]
    return s


def skill_step(protocol: str, name: str) -> Step:
    if protocol == "openai":
        return Step("shell", args={"cmd": f"cat .agents/skills/{name}/SKILL.md"})
    if protocol == "gemini":
        return Step("skill", args={"name": name})
    return Step("skill", args={"skill": name})


# ---------------------------------------------------------------- results and resuming


class Store:
    def __init__(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        self.path = out / "results.jsonl"
        self.rows: dict[str, dict] = {}
        if self.path.is_file():
            for line in self.path.read_text("utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.rows[row["key"]] = row
        self._lock = threading.Lock()

    def has(self, key: str) -> bool:
        return key in self.rows

    def add(self, row: dict) -> None:
        with self._lock:
            self.rows[row["key"]] = row
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- P1: skill catalog

AREAS = [("payments", "payments"), ("invoices", "invoices"), ("warehouse", "warehouse"), ("login", "login"),
         ("reports", "reports"), ("notifications", "notifications"), ("search", "search"),
         ("cart", "cart"), ("accounts", "user accounts"), ("permissions", "permissions"),
         ("export", "data export"), ("import", "data import"), ("scheduler", "job scheduler"),
         ("calendar", "calendar"), ("chat", "chat"), ("surveys", "surveys"), ("discounts", "discounts"),
         ("shipping", "shipping")]
ASPECTS = [("migration", "the database schema migration", "prepare a database schema migration"),
           ("performance", "query performance", "speed up slow queries"),
           ("tests", "integration tests", "add integration tests"),
           ("errors", "error handling", "improve error handling"),
           ("logs", "event logging", "tidy up the event logs"),
           ("cache", "caching", "add caching"),
           ("validation", "input data validation", "tighten input data validation"),
           ("translations", "interface translations", "add interface translations"),
           ("accessibility", "interface accessibility", "improve interface accessibility"),
           ("monitoring", "monitoring and alerts", "set up monitoring and alerts")]
FOREIGN = [("parking", "parking"), ("library", "library"), ("canteen", "canteen"), ("fleet", "fleet")]
SKILL_PREFIX = "ck-p1-"
NO_BUDGET = {"context.budget": {"skillChars": {"claude": None, "codex": None}}}
COMMAND_BODY = "Load the skill ck-p1-{{args}} with the skill tool and follow it."


def topics() -> list[tuple[str, str, str]]:
    """180 topics (name, description, request) in interleaved order: the first n topics cover different areas,
    so the catalogs are 20 ⊂ 60 ⊂ 180. Descriptions have 135–166 characters, as in real catalogs (median in
    `tf`: 136)."""
    out = []
    for j, (aspect, adesc, task) in enumerate(ASPECTS):
        for i, (area, ardesc) in enumerate(AREAS):
            out.append((f"{SKILL_PREFIX}{area}-{aspect}", f"Use when working on {adesc} in the {ardesc} module — "
                        f"from the current state, through the change steps, to checking the result and pitfalls.",
                        f"I need to {task} in the {ardesc} module. Where do I start?"))
    return out


def catalog(n: int) -> dict[str, str]:
    """Files of the module `module-p1` with n skills and the command `p1`."""
    if not 1 <= n <= len(AREAS) * len(ASPECTS):
        raise ValueError(f"catalog size 1–{len(AREAS) * len(ASPECTS)}")
    files = {"ck-module.json": json.dumps({
        "name": "module-p1", "version": "0.1.0", "type": "example", "core": ">=0.0.1 <1.0", "requires": [],
        "provides": {"skills": ["skills/*"], "commands": ["p1"]}, "permissions": {"network": False, "env": []}}),
        "commands/p1.md": f"---\ndescription: \"ck-adlc: measurement P1\"\n---\n{COMMAND_BODY}\n"}
    for name, desc, _ in topics()[:n]:
        files[f"skills/{name}/SKILL.md"] = f"---\nname: {name}\ndescription: {desc}\n---\n\nMARKER-{name}\n"
    return files


@dataclass
class Case:
    id: str
    variant: str               # auto | explicit | command
    prompt: str
    target: str | None         # the skill that should activate; None = none


def cases(n: int, quick: bool = False) -> list[Case]:
    """Requests for catalog n: "should" spread evenly over the catalog (also at the end, where the list is sometimes
    cut off), "should not" with the same kind of work in an area outside the catalog."""
    tops = topics()[:n]
    want = min(4 if quick else 20, n)
    step = n / want
    picks = [tops[min(n - 1, int(i * step + step / 2))] for i in range(want)]
    out: list[Case] = []
    for name, _, prompt in picks:
        suffix = name[len(SKILL_PREFIX):]
        out.append(Case(f"{suffix}/auto", "auto", prompt, name))
        out.append(Case(f"{suffix}/explicit", "explicit", f"Use the skill {name}. {prompt}", name))
        out.append(Case(f"{suffix}/command", "command", f"/ck:p1 {suffix}", name))
    for i in range(2 if quick else 10):
        area, ardesc = FOREIGN[i % len(FOREIGN)]
        _, _, task = ASPECTS[i % len(ASPECTS)]
        out.append(Case(f"foreign-{area}-{i}/auto", "auto",
                        f"I need to {task} in the {ardesc} module. Where do I start?", None))
    return out


def command_prompt(tool: str, prompt: str) -> str:
    return prompt.replace("/ck:p1 ", "$ck:p1 ", 1) if tool == "codex" else prompt


def visibility(req: Request, n: int) -> dict:
    """How many names and descriptions of the catalog got into the request (system prompt, messages, tools)."""
    full = json.dumps(req.body, ensure_ascii=False)
    tops = topics()[:n]
    names = [name for name, _, _ in tops if name in full]
    descs = [name for name, desc, _ in tops if desc in full]
    hidden = [name for name, _, _ in tops if name not in descs]
    return {"names": len(names), "descriptions": len(descs), "hidden_descriptions": hidden,
            "hidden_alphabetical_tail": bool(hidden) and sorted(hidden) == sorted(n for n, _, _ in tops)[-len(hidden):]}


def other_skills(tool: str, stdout: str) -> int | None:
    """Claude Code: how many skills outside the catalog (built-in, harness) share the list budget with it."""
    if tool != "claude":
        return None
    for ev in _lines(stdout):
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            return len([x for x in ev.get("skills") or [] if not str(x).startswith(SKILL_PREFIX)])
    return None


class P1Oracle:
    """An "ideal model": activates the skill given in the table if it can know it (name or description in the request;
    in the explicit and command variants the name is in the conversation). Records what it ordered, for comparison with
    what was read."""

    def __init__(self) -> None:
        self.current: Case | None = None          # jeden przebieg naraz
        self.ordered: dict[str, list[str]] = defaultdict(list)
        self.probes: list[Request] = []

    def __call__(self, req: Request) -> Step | None:
        if "ck-eval-probe" in req.conversation:
            self.probes.append(req)
            return None
        case = self.current
        if case is None or case.target is None:
            return None
        if req.tool_results:
            # Claude Code returns the skill's content as a separate message, Gemini and Codex as a tool result
            loaded = f"MARKER-{case.target}" in "\n".join(req.tool_results + [req.conversation])
            return Step("text", "CK-LOADED" if loaded else "CK-NOT-LOADED")
        full = json.dumps(req.body, ensure_ascii=False)
        if case.target not in full and case.variant == "auto":
            return None
        self.ordered[case.id].append(case.target)
        return skill_step(req.protocol, case.target)


def score_p1(rows: list[dict]) -> dict:
    """Precision and recall of the calls per (tool, size, variant)."""
    agg: dict[tuple, dict] = defaultdict(lambda: {"tp": 0, "fn": 0, "fp": 0, "runs": 0, "errors": 0})
    for r in rows:
        a = agg[(r["tool"], r["size"], r["variant"])]
        a["runs"] += 1
        if not r["ok"]:
            a["errors"] += 1
            continue
        called = [s for s in r["skills"] if s.startswith(SKILL_PREFIX)]
        if r["target"]:
            if r["target"] in called:
                a["tp"] += 1
            else:
                a["fn"] += 1
            a["fp"] += len([s for s in called if s != r["target"]])
        else:
            a["fp"] += len(called)
    out = {}
    for key, a in agg.items():
        p = a["tp"] / (a["tp"] + a["fp"]) if a["tp"] + a["fp"] else None
        rc = a["tp"] / (a["tp"] + a["fn"]) if a["tp"] + a["fn"] else None
        out["/".join(map(str, key))] = {**a, "precision": p, "recall": rc}
    return out


def _pct(x) -> str:
    return "—" if x is None else f"{100 * x:.0f}%"


def render_p1(vis: dict, scores: dict, checks: list[tuple[str, bool, str]]) -> str:
    lines = ["# P1 on the mock model", "", "The call results come from the mock (an \"ideal model\") and check the "
             "measuring tool, not models. List visibility is a measurement of the tools (what the CLI sends to the "
             "model).", "", "## Skill list visibility", "", "| tool | catalog | names in the request | descriptions in "
             "the request | other skills in the list |", "| --- | --- | --- | --- | --- |"]
    for key in sorted(vis, key=lambda k: (k.split("/")[0], int(k.split("/")[1]))):
        t, n = key.split("/")
        v = vis[key]
        other = "—" if v.get("other_skills") is None else v["other_skills"]
        lines.append(f"| {t} | {n} | {v['names']}/{n} | {v['descriptions']}/{n} | {other} |")
    tails = sorted(k for k, v in vis.items() if v.get("hidden_alphabetical_tail"))
    if tails:
        lines += ["", f"The hidden descriptions are the alphabetical tail of the names ({', '.join(tails)}): a skill "
                      "whose name is at the end of the alphabet loses its description first."]
    lines += ["", "## Calls (mock)", "", "| tool | catalog | variant | runs | TP | FN | FP | precision | "
              "recall | CLI errors |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for key in sorted(scores, key=lambda k: (k.split("/")[0], int(k.split("/")[1]), k.split("/")[2])):
        t, n, v = key.split("/")
        s = scores[key]
        lines.append(f"| {t} | {n} | {v} | {s['runs']} | {s['tp']} | {s['fn']} | {s['fp']} | {_pct(s['precision'])} | "
                     f"{_pct(s['recall'])} | {s['errors']} |")
    lines += ["", "## Agreement with the expected", ""]
    lines += [f"- {'✓' if ok else '✗'} {what}{'' if ok else ': ' + detail}" for what, ok, detail in checks]
    return "\n".join(lines) + "\n"


def p1(args, tools: list[str]) -> int:
    out = Path(args.out)
    store = Store(out)
    sizes = [int(x) for x in args.sizes.split(",") if x]
    vis: dict[str, dict] = {}
    checks: list[tuple[str, bool, str]] = []
    for n in sizes:
        base = Path(tempfile.mkdtemp(prefix=f"ck-evals-p1-{n}-"))
        try:
            # P1 exceeds the skill list budget on purpose: it measures what the tool cuts off (ck does not refuse)
            repo, env = behavior.prepare(base, catalog(n), "module-p1", NO_BUDGET, gates=False)
            oracle = P1Oracle()
            mock = MockModel(oracle)
            try:
                for tool in tools:
                    oracle.probes.clear()
                    probe = session(tool, repo, env, mock, "ck-eval-probe: say hello")
                    main_req = [r for r in oracle.probes if r.protocol == PROTOCOL[tool]]
                    if not probe.ok or not main_req:
                        checks.append((f"{tool}/{n}: list probe", False, probe.error or "no request"))
                        continue
                    v = visibility(max(main_req, key=lambda r: len(json.dumps(r.body))), n)
                    v["other_skills"] = other_skills(tool, probe.raw)
                    vis[f"{tool}/{n}"] = v
                    for case in cases(n, args.quick):
                        for rep in range(args.k):
                            key = f"p1/{tool}/{n}/{case.id}/{rep}"
                            if store.has(key):
                                continue
                            prompt = command_prompt(tool, case.prompt)
                            oracle.current = case
                            oracle.ordered.pop(case.id, None)
                            s = session(tool, repo, env, mock, prompt)
                            ordered = list(oracle.ordered.get(case.id, []))
                            store.add({"key": key, "measure": "p1", "tool": tool, "size": n, "variant": case.variant,
                                       "case": case.id, "rep": rep, "target": case.target, "skills": s.skills,
                                       "ordered": ordered, "loaded": s.text == "CK-LOADED", "ok": s.ok,
                                       "error": s.error})
            finally:
                mock.close()
        finally:
            shutil.rmtree(base, ignore_errors=True)
    rows = [r for r in store.rows.values() if r["measure"] == "p1" and r["tool"] in tools and r["size"] in sizes]
    for r in rows:
        tag = f"{r['tool']}/{r['size']}/{r['case']}#{r['rep']}"
        if not r["ok"]:
            checks.append((tag, False, f"CLI: {r['error'][-160:]}"))
            continue
        read = [s for s in r["skills"] if s.startswith(SKILL_PREFIX)]
        if LIVE is not None:
            continue
        if read != r["ordered"]:
            checks.append((tag, False, f"read from the session {read} ≠ ordered by the mock {r['ordered']}"))
        elif r["ordered"] and not r["loaded"]:
            checks.append((tag, False, "the skill was called, but its content did not return to the model"))
    scores = score_p1(rows)
    for key, s in scores.items():
        tool, n, variant = key.split("/")
        expect_recall = 1.0 if variant != "auto" or vis.get(f"{tool}/{n}", {}).get("names") == int(n) else None
        ok = s["errors"] == 0 and s["precision"] in (1.0, None) and (expect_recall is None or s["recall"] == expect_recall)
        if LIVE is not None:                        # real model: a result, not agreement with the mock
            ok = s["errors"] == 0
        checks.append((f"{key}: precision 100%, recall consistent with visibility", ok,
                       f"precision {_pct(s['precision'])}, recall {_pct(s['recall'])}, errors {s['errors']}"))
    bad = [c for c in checks if not c[1]]
    summary = [c for c in checks if c[1] and "#" not in c[0]] + bad
    report = render_p1(vis, scores, summary)
    (out / "p1.md").write_text(report, encoding="utf-8")
    (out / "p1.json").write_text(json.dumps({"visibility": vis, "scores": scores,
                                              "failed": [c[0] for c in bad]}, ensure_ascii=False, indent=1), "utf-8")
    print(report)
    return 1 if bad else 0


# ---------------------------------------------------------------- P0: calibration of the judge

SCORE = re.compile(r'"rating"\s*:\s*([1-5])')


def p0_items(folder: Path | None = None) -> list[tuple[str, str]]:
    return [(p.stem, p.read_text("utf-8")) for p in sorted((folder or EVALS / "p0" / "diffs").glob("*.diff"))]


def judge_prompt(item_id: str, diff: str) -> str:
    card = (EVALS / "p0" / "rubric.md").read_text("utf-8")
    intent = ""
    if diff.startswith("Change description:"):         # P0 set: the change description before the diff
        intent, _, diff = diff.partition("\n\n")
        intent += "\n\n"
    return f"{card}\n\nID: {item_id}\n\n{intent}```diff\n{diff}```\n"


def parse_score(text: str) -> int | None:
    m = SCORE.search(text or "")
    return int(m.group(1)) if m else None


def weighted_kappa(a: list[int], b: list[int], k: int = 5) -> float | None:
    """Cohen's kappa with quadratic weights for the scale 1..k."""
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[x - 1][y - 1] += 1
    ra = [sum(obs[i]) for i in range(k)]
    rb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * obs[i][j]
            den += w * ra[i] * rb[j] / n
    return None if den == 0 else 1 - num / den


def score_p0(human: dict[str, int], model: dict[str, list[int]]) -> dict:
    ids = [i for i in human if model.get(i)]
    first = [model[i][0] for i in ids]
    h = [human[i] for i in ids]
    spread = {i: max(model[i]) - min(model[i]) for i in ids}
    return {"items": len(ids),
            "exact": sum(x == y for x, y in zip(h, first)) / len(ids) if ids else None,
            "within1": sum(abs(x - y) <= 1 for x, y in zip(h, first)) / len(ids) if ids else None,
            "kappa_w": weighted_kappa(h, first),
            "spread_mean": sum(spread.values()) / len(ids) if ids else None,
            "spread_max": max(spread.values()) if ids else None, "spread": spread}


class P0Oracle:
    """A judge from the table: successive ratings of the same diff take successive values from the list (spread)."""

    def __init__(self, table: dict[str, list[int]]) -> None:
        self.table = table
        self.count: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def __call__(self, req: Request) -> Step | None:
        m = re.search(r"ID: (p0-[a-z0-9-]+)", req.conversation)
        if not m or m.group(1) not in self.table:
            return None
        key = f"{req.protocol}/{m.group(1)}"                  # a separate counter for each tool
        with self._lock:
            seq = self.table[m.group(1)]
            value = seq[self.count[key] % len(seq)]
            self.count[key] += 1
        return Step("text", json.dumps({"rating": value, "reason": "mock"}, ensure_ascii=False))


def render_p0(tool: str, s: dict, checks: list[tuple[str, bool, str]]) -> str:
    def f(x):
        return "—" if x is None else f"{x:.2f}"
    head = ([f"# P0 on the model {LIVE.model} ({tool})", "", "Paid measurement (human consent for stage P0). Agreement "
             "computed against the file from `--human`."] if LIVE is not None else
            [f"# P0 on the mock model ({tool})", "", "The model ratings come from the mock; they check the reading and "
             "the counting, not the judge."])
    lines = head + ["", "| measure | value |", "| --- | --- |", f"| diffs | {s['items']} |",
             f"| exact agreement | {_pct(s['exact'])} |", f"| agreement ±1 | {_pct(s['within1'])} |",
             f"| weighted kappa (quadratic) | {f(s['kappa_w'])} |", f"| mean spread of ratings of the same diff | "
             f"{f(s['spread_mean'])} |", f"| largest spread | {s['spread_max']} |", ""] + (
             ["## Agreement with the expected", ""] if checks else [])
    lines += [f"- {'✓' if ok else '✗'} {what}{'' if ok else ': ' + detail}" for what, ok, detail in checks]
    return "\n".join(lines) + "\n"


def p0(args, tools: list[str]) -> int:
    out = Path(args.out)
    store = Store(out)
    raw = json.loads(Path(args.human).read_text("utf-8"))["ratings"]
    missing = sorted(k for k, v in raw.items() if v is None)
    if missing:
        print(f"{args.human}: human ratings missing for {len(missing)} changes ({', '.join(missing[:5])}…); "
              "fill them in before the measurement (evals/p0/set/rating-form.html)")
        return 2
    human = {k: int(v) for k, v in raw.items()}
    mock_table = {k: [int(x) for x in v] for k, v in
                  json.loads((EVALS / "p0" / "mock-judge.json").read_text("utf-8"))["ratings"].items()}
    items = p0_items(Path(args.diffs) if args.diffs else None)
    if LIVE is None and args.diffs:
        print("--diffs works with a real model; the mock has a table only for evals/p0/diffs")
        return 2
    status = 0
    base = Path(tempfile.mkdtemp(prefix="ck-evals-p0-"))
    try:
        repo, env = behavior.prepare(base, gates=False)
        mock = MockModel(P0Oracle(mock_table))
        try:
            for tool in tools:
                checks: list[tuple[str, bool, str]] = []
                for item_id, diff in items:
                    for rep in range(args.k):
                        key = f"p0/{tool}/{item_id}/{rep}"
                        if store.has(key):
                            continue
                        s = session(tool, repo, env, mock, judge_prompt(item_id, diff))
                        store.add({"key": key, "measure": "p0", "tool": tool, "item": item_id, "rep": rep,
                                   "score": parse_score(s.text), "ok": s.ok, "error": s.error})
                rows = [r for r in store.rows.values() if r["measure"] == "p0" and r["tool"] == tool]
                model: dict[str, list[int]] = defaultdict(list)
                for r in sorted(rows, key=lambda r: (r["item"], r["rep"])):
                    if r["ok"] and r["score"] is not None:
                        model[r["item"]].append(r["score"])
                    else:
                        checks.append((f"{r['item']}#{r['rep']}", False,
                                       r["error"][-160:] or "no rating in the answer"))
                s = score_p0(human, model)
                expect = score_p0(human, {i: [mock_table[i][r % len(mock_table[i])] for r in range(args.k)]
                                          for i, _ in items if i in mock_table})
                same = all(s[m] == expect[m] for m in ("items", "exact", "within1", "kappa_w", "spread_mean"))
                if LIVE is None:
                    checks.append(("measures match the mock table", same, f"read {s} ≠ expected {expect}"))
                report = render_p0(tool, s, checks)
                (out / f"p0-{tool}.md").write_text(report, encoding="utf-8")
                (out / f"p0-{tool}.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
                print(report)
                if not all(ok for _, ok, _ in checks):
                    status = 1
        finally:
            mock.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)
    return status


# ---------------------------------------------------------------- entry point


def stage(args) -> str:
    return f"paths:{args.measures}" if args.measure == "paths" else args.measure


def live_setup(args) -> str:
    """Track B: consent for exactly this stage, a cost limit, Claude Code only. Returns a problem description or ""."""
    global LIVE
    if args.model == "mock":
        if args.consent or args.budget is not None:
            return "--consent and --budget apply only to a paid measurement (--model <Claude model>)"
        return ""
    if args.consent != stage(args):
        return (f"The paid measurement of stage {stage(args)} needs human consent for this stage: "
                f"--consent {stage(args)}. "
                "Consent for another stage is not enough (docs/pomiary-plan.md). An agent does not pass it on its own.")
    if args.budget is None or args.budget <= 0:
        return "A paid measurement needs a cost limit: --budget USD (e.g. --budget 5)."
    others = [t for t in args.only.split(",") if t and t != "claude"]
    if others:
        return (f"A paid measurement works for now only with Claude Code (--only claude); {', '.join(others)} do not "
                "report the cost of a run, so the limit would not be certain.")
    if not any(os.environ.get(k) for k in AUTH_VARS):
        return ("No login to the model: set CLAUDE_CODE_OAUTH_TOKEN (claude setup-token) or "
                "ANTHROPIC_API_KEY in the environment.")
    LIVE = Live(args.model, args.budget, min(args.run_budget, args.budget))
    print(f"Paid measurement {stage(args)}: model {args.model}, limit {args.budget:.2f} USD "
          f"(a run up to {LIVE.run_budget:.2f} USD), results in {args.out}.")
    return ""


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = ap.add_subparsers(dest="measure", required=True)
    for name in ("p1", "p0", "paths"):
        sp = sub.add_parser(name)
        sp.add_argument("--only", default=",".join(TOOLS))
        sp.add_argument("--k", type=int, default=3 if name == "p0" else 1, help="repetitions of each run")
        sp.add_argument("--out", default=str(Path(tempfile.gettempdir()) / f"ck-evals-{name}"))
        sp.add_argument("--require", action="store_true", help="a CLI missing from PATH is an error")
        sp.add_argument("--model", default="mock",
                        help="mock (mock model, free) or a Claude model for a paid measurement (needs --consent and "
                             "--budget)")
        sp.add_argument("--consent", default="",
                        help="human consent for this stage of the paid measurement: p0, p1 or paths:<measures>")
        sp.add_argument("--budget", type=float, help="paid measurement: limit of the total cost [USD]")
        sp.add_argument("--run-budget", type=float, default=1.0, help="paid measurement: limit of a single run [USD]")
        if name == "p1":
            sp.add_argument("--sizes", default="20,60,180")
            sp.add_argument("--quick", action="store_true", help="4 matching and 2 foreign requests per size")
        elif name == "paths":
            sp.add_argument("--measures", default="p2,p3,p5")
            sp.add_argument("--quick", action="store_true", help="a few cases of each measurement")
        else:
            sp.add_argument("--human", default=str(EVALS / "p0" / "human-ratings.example.json"))
            sp.add_argument("--diffs", help="directory with diffs (full P0: evals/p0/set/diffs)")
    args = ap.parse_args(argv)
    problem = live_setup(args)
    if problem:
        print(problem)
        return 2
    tools = []
    for t in [x for x in args.only.split(",") if x]:
        if t not in TOOLS:
            print(f"{t}: not in the measurements (available: {', '.join(TOOLS)})")
        elif shutil.which(t):
            tools.append(t)
        elif args.require:
            print(f"{t}: CLI not in PATH")
            return 1
        else:
            print(f"{t}: skipped, CLI not in PATH")
    if not tools:
        print("no tools to measure")
        return 1 if args.require else 0
    try:
        if args.measure == "paths":
            import evals_paths
            return evals_paths.run(args, tools, Store)
        return p1(args, tools) if args.measure == "p1" else p0(args, tools)
    except BudgetExceeded as e:
        print(f"Measurement stopped: {e}. The saved runs are in {args.out}/results.jsonl; the same command with "
              "a larger --budget will resume the measurement and write the report.")
        return 3
    finally:
        if LIVE is not None:
            print(f"Measurement cost: {LIVE.spent:.2f} USD in {LIVE.runs} runs (limit {LIVE.budget:.2f} USD).")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
