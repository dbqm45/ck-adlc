"""Metryki z lokalnego dziennika hooków (`ck info --stats`, Etap 5).

Źródła, oba lokalne (nic nie jest wysyłane):

- `.git/ck-adlc/hooks/log.jsonl` (i poprzedni `log.1.jsonl`): każde zakończenie tury z wynikiem, czasem i
  rodzajem blokady, blokady przed narzędziem, zdarzenia modułów (route, start, spec-review, approve, handoff,
  werdykt recenzji). Ścieżkę zadania podaje moduł w etykiecie `labels.path`; zdarzenie bez etykiety należy do
  ostatnio rozpoczętego zadania.
- historia git (para główna): czas od startu zadania do merge'a jego pliku zadania na gałąź główną oraz odsetek
  zmian, po których w ciągu `FIX_DAYS` dni przyszedł revert albo commit `fix` w tych samych plikach.

Rdzeń nie zna ścieżek: grupuje po etykietach, jakie dały moduły.
"""
from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path

from ck import repo

NONE = "(bez ścieżki)"
WEIGHT = {"quick": 0, "bug": 1, "feature": 2, "human": 3}
FIX_DAYS = 14
FIX_SUBJECT = re.compile(r"^(fix(\([^)]*\))?!?:|Revert \")")
GENERATED = re.compile(r"(^|/)docs/ck/|(^|/)__pycache__/|\.lock$|(^|/)(package-lock\.json|CHANGELOG\.md)$")


def read(root: Path, days: int | None = None) -> list[dict]:
    path = repo.git_path(root, "ck-adlc/hooks") / "log.jsonl"
    since = time.time() - days * 86400 if days else 0
    out: list[dict] = []
    for p in (path.with_name("log.1.jsonl"), path):
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict) and rec.get("t", 0) >= since:
                out.append(rec)
    out.sort(key=lambda r: r.get("t", 0))
    return out


def _median(xs: list) -> float | None:
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.median(xs), 1) if xs else None


def _bucket() -> dict:
    return {"turns": 0, "pass": 0, "block": 0, "escalate": 0, "errors": 0, "rounds": 0, "stop_ms": [],
            "blocks": {}, "escalations": {}, "pre_tool": {}, "routed": 0, "started": 0, "abandoned": 0, "deescalated": 0,
            "path_escalated": 0, "spec_conflicts": 0, "reviews": 0, "review_vetoes": 0, "handoffs": 0,
            "gate_wait_min": [], "tasks": []}


def summarize(records: list[dict]) -> dict:
    """Metryki per ścieżka z rekordów dziennika."""
    by: dict[str, dict] = {}
    current = NONE                                  # ścieżka ostatnio rozpoczętego zadania
    reviewed: dict[str, int] = {}                   # zadanie → czas pierwszej recenzji ok (feature) albo repro (bug)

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
            if isinstance(r.get("ms"), (int, float)):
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
            elif action == "abandon":
                x = b(path)
                x["abandoned"] += 1
                task = labels.get("task")
                x["tasks"] = [t for t in x["tasks"] if t["task"] != task]   # porzucone nie liczy się do pary
            elif action == "review":
                x = b(path)
                x["reviews"] += 1
                if r.get("verdict") == "important":
                    x["review_vetoes"] += 1
    return by


# ---------------------------------------------------------------- para główna z historii git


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
    """Commit gałęzi głównej (pierwszy rodzic), który wniósł plik zadania, i jego czas."""
    out = _git(root, "log", ref, "--first-parent", "--diff-filter=A", "--format=%H %ct", "--", task).split()
    return (out[-2], int(out[-1])) if len(out) >= 2 else None


def followups(root: Path, ref: str, commit: str, at: int) -> bool:
    """Czy w ciągu FIX_DAYS dni po merge'u przyszedł revert albo `fix` w plikach tej zmiany."""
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
    """Czas do merge'a (mediana, godziny) i odsetek revertów albo poprawek po merge'u dla zadań ścieżki."""
    ref = main_ref(root)
    hours, followed, done = [], 0, 0
    now = time.time()
    for t in {t["task"]: t for t in tasks}.values():      # zadanie liczy się raz (ostatni start)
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
    paths = {}
    for name, x in sorted(by.items(), key=lambda kv: (WEIGHT.get(kv[0], 9), kv[0])):
        ends = x["pass"] + x["escalate"]
        paths[name] = {
            "turns": x["turns"], "pass": x["pass"], "block": x["block"], "escalate": x["escalate"],
            "errors": x["errors"], "verifierRounds": x["rounds"],
            "roundsPerTurnEnd": round(x["block"] / ends, 2) if ends else None,
            "stopMsMedian": _median(x["stop_ms"]), "blocks": x["blocks"], "escalations": x["escalations"],
            "preTool": x["pre_tool"], "routed": x["routed"], "started": x["started"], "abandoned": x["abandoned"],
            "deescalated": x["deescalated"], "pathEscalated": x["path_escalated"],
            "specConflicts": x["spec_conflicts"], "reviews": x["reviews"], "reviewVetoes": x["review_vetoes"],
            "handoffs": x["handoffs"], "gateWaitMinMedian": _median(x["gate_wait_min"]),
            "pair": pair(root, x["tasks"]) if x["tasks"] else None,
        }
    return {"records": len(records), "days": days, "paths": paths}


def _kinds(d: dict) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(d.items(), key=lambda kv: -kv[1])) or "—"


def render(data: dict) -> list[str]:
    span = f"z ostatnich {data['days']} dni" if data.get("days") else "z całego dziennika"
    if not data["records"]:
        return [f"Telemetria ({span}): dziennik hooków jest pusty. Metryki pojawią się po pierwszych turach "
                "z modułami, które mają hooki (np. module-gates, module-paths)."]
    out = [f"Telemetria ({span}, {data['records']} wpisów; lokalnie, nic nie jest wysyłane):"]
    for name, x in data["paths"].items():
        out.append("")
        out.append(f"{name}:")
        out.append(f"  tury: {x['turns']} (przeszły {x['pass']}, blokady {x['block']}, eskalacje {x['escalate']}"
                   + (f", błędy hooków {x['errors']}" if x["errors"] else "") + ")"
                   + (f"; czas hooków przy końcu tury: mediana {x['stopMsMedian']:.0f} ms"
                      if x["stopMsMedian"] is not None else ""))
        if x["turns"]:
            out.append(f"  rundy weryfikatorów: {x['verifierRounds']}"
                       + (f"; blokad na zakończoną turę: {x['roundsPerTurnEnd']}"
                          if x["roundsPerTurnEnd"] is not None else ""))
            out.append(f"  blokady: {_kinds(x['blocks'])}")
            out.append(f"  eskalacje: {_kinds(x['escalations'])}")
        if x["preTool"]:
            out.append(f"  odmowy przed narzędziem: {_kinds(x['preTool'])}")
        if x["started"] or x["routed"]:
            out.append(f"  zadania: rozpoczęte {x['started']}, porzucone {x['abandoned']}, przydziały routera {x['routed']}, deeskalacje "
                       f"{x['deescalated']}, eskalacje ścieżki {x['pathEscalated']}, przekazania {x['handoffs']}")
        if x["specConflicts"] or x["gateWaitMinMedian"] is not None:
            out.append(f"  bramka: konflikty specyfikacji {x['specConflicts']}"
                       + (f"; czekanie na bramce: mediana {x['gateWaitMinMedian']:.0f} min"
                          if x["gateWaitMinMedian"] is not None else ""))
        if x["reviews"]:
            out.append(f"  recenzje: {x['reviews']}, z uwagami Important {x['reviewVetoes']}")
        p = x.get("pair")
        if p:
            if not p["ref"]:
                out.append("  para główna: brak gałęzi głównej (origin/HEAD, main, master)")
            else:
                out.append(f"  para główna ({p['ref']}): scalone {p['merged']} z {p['tasks']}"
                           + (f"; czas do merge'a: mediana {p['merge_h']:.1f} h" if p["merge_h"] is not None else "")
                           + (f"; revert albo fix w {FIX_DAYS} dni: {p['followup']} z {p['merged']}"
                              if p["merged"] else "")
                           + (f" ({p['window_open']} w oknie)" if p["window_open"] else ""))
    return out
