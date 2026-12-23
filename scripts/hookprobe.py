"""Probe of the end-of-turn hooks: does the tool really force another turn when a hook refuses.

The real CLIs (Claude Code, Codex, Gemini), a mock model (`mockmodel.py`), zero paid requests.
A hook on the end event (Claude and Codex `Stop`, Gemini `AfterAgent`) refuses in different ways:

- `exit2`: exit code 2 and the reason on stderr;
- `json-block` / `json-deny`: JSON `{"decision": ..., "reason": ...}` and code 0;
- `exit1`: exit code 1 (hook error; expected: does not block);
- `always`: refuses on every call (up to `CAP` times), to check the built-in loop limit.

Result: whether the reason reached the model (a second turn), how many times the hook was called and which fields
it got.
Copilot CLI does not work with the mock; its behavior is described in the documentation (docs/adapters.md).

    python3 scripts/hookprobe.py                       # all tools and modes
    python3 scripts/hookprobe.py --only codex --modes exit2,always
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REASON = "CK-STOP-REASON: verifiers red"
CAP = 12
MODES = ["exit2", "json-block", "json-deny", "exit1", "always"]
EVENT = {"claude": (".claude/settings.local.json", "Stop", 10),
         "codex": (".codex/hooks.json", "Stop", 10),
         "gemini": (".gemini/settings.json", "AfterAgent", 10000)}   # Gemini: time limit in milliseconds


def hook(mode: str, log: Path) -> int:
    """Hook mode: records the input and refuses according to the mode."""
    data = sys.stdin.read()
    n = len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"n": n, "stdin": data}) + "\n")
    if n == 0 or (mode == "always" and n < CAP):
        if mode in ("exit2", "exit1"):
            print(REASON, file=sys.stderr)
            return 2 if mode == "exit2" else 1
        decision = "block" if mode == "always" else mode.removeprefix("json-")
        print(json.dumps({"decision": decision, "reason": REASON}))
    return 0


def probe(tool: str, mode: str, base: Path) -> dict:
    sys.path[:0] = [str(HERE), str(HERE.parent / "src")]
    import behavior
    from mockmodel import MockModel, Step

    repo, env = behavior.prepare(base, gates=False)
    log = base / "hook.log"
    rel, event, timeout = EVENT[tool]
    p = repo / rel
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    d.setdefault("hooks", {})[event] = [{"hooks": [{"type": "command", "name": "ck-probe", "timeout": timeout,
                                                     "command": f'"{sys.executable}" "{Path(__file__).resolve()}" '
                                                                f'--hook {mode} "{log}"'}]}]
    p.write_text(json.dumps(d, indent=2), encoding="utf-8")

    def script(req):
        return Step("text", "KONIEC-2" if "CK-STOP-REASON" in req.conversation else "KONIEC-1")

    mock = MockModel(script)
    try:
        r = behavior.RUNNERS[tool](repo, env, mock, "do the task ck-scenario:stop")
    finally:
        mock.close()
    calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    inputs = []
    for c in calls:
        try:
            inputs.append(json.loads(c["stdin"]))
        except ValueError:
            inputs.append({})
    turns = [q for q in mock.requests if q.protocol == behavior.PROTOCOL[tool] and "ck-scenario:stop" in q.conversation]
    return {"tool": tool, "mode": mode, "rc": r.returncode, "hook_calls": len(calls),
            "blocked": any("CK-STOP-REASON" in q.conversation for q in turns),
            "turns": len(turns),
            "fields": sorted(inputs[0]) if inputs else [],
            "stop_hook_active": [i.get("stop_hook_active") for i in inputs[:3]]}


def render(rows: list[dict]) -> str:
    out = ["| tool | mode | blocks | hook calls | model turns | `stop_hook_active` (1st, 2nd, 3rd) |",
           "| --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        out.append(f"| {r['tool']} | {r['mode']} | {'yes' if r['blocked'] else 'no'} | {r['hook_calls']} | "
                   f"{r['turns']} | {r['stop_hook_active']} |")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--hook"]:
        return hook(argv[1], Path(argv[2]))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="claude,codex,gemini")
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = []
    for tool in a.only.split(","):
        if not shutil.which(tool):
            print(f"skipping {tool}: no CLI", file=sys.stderr)
            continue
        for mode in a.modes.split(","):
            with tempfile.TemporaryDirectory(prefix=f"ck-hookprobe-{tool}-") as tmp:
                rows.append(probe(tool, mode, Path(tmp)))
    print(json.dumps(rows, ensure_ascii=False, indent=2) if a.json else render(rows))
    if rows:
        fields = {r["tool"]: r["fields"] for r in rows if r["mode"] == "exit2"}
        print("\nInput fields (mode exit2):", file=sys.stderr)
        for t, f in fields.items():
            print(f"- {t}: {', '.join(f)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
