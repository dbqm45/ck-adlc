"""Telemetria: `ck info --stats` z dziennika hooków i historii git (Etap 5)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from ck import stats

ROOT = Path(__file__).resolve().parents[1]


def git(root: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True,
                          env=env).stdout


class StatsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        (self.root / "app.py").write_text("x = 1\n")
        self.commit("init", at=1_000_000)
        self.log = self.root / ".git/ck-adlc/hooks/log.jsonl"
        self.log.parent.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, msg: str, at: int) -> None:
        env = {**os.environ, "GIT_AUTHOR_DATE": f"@{at} +0000", "GIT_COMMITTER_DATE": f"@{at} +0000"}
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", msg, env=env)

    def write(self, *records: dict) -> None:
        with self.log.open("a", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")

    def test_metrics_per_path(self):
        t = 1_000_100
        self.write(
            {"t": t, "event": "module", "action": "route", "labels": {"path": "feature"}},
            {"t": t + 1, "event": "module", "action": "start", "labels": {"path": "bug", "task": "docs/ck/zadania/a.md"},
             "routed": "feature"},
            {"t": t + 2, "event": "module", "action": "repro", "labels": {"path": "bug", "task": "docs/ck/zadania/a.md"}},
            {"t": t + 3, "event": "stop", "result": "block", "kind": "verify", "ms": 400, "labels": {"path": "bug"}},
            {"t": t + 4, "event": "stop", "result": "block", "kind": "verify", "ms": 600, "labels": {"path": "bug"}},
            {"t": t + 5, "event": "pre-tool", "result": "block", "kind": "scope", "labels": {"path": "bug"}},
            {"t": t + 122, "event": "module", "action": "verify", "labels": {"path": "bug", "task": "docs/ck/zadania/a.md"}},
            {"t": t + 130, "event": "stop", "result": "pass", "ms": 500, "labels": {"path": "bug"}},
            {"t": t + 140, "event": "module", "module": "module-gates", "action": "review", "verdict": "important"},
            {"t": t + 200, "event": "module", "action": "start", "labels": {"path": "quick", "task": "docs/ck/zadania/b.md"}},
            {"t": t + 201, "event": "stop", "result": "escalate", "kind": "quick-limit", "ms": 50,
             "labels": {"path": "quick"}},
            {"t": t + 300, "event": "stop", "result": "pass", "ms": 10},
            {"t": t + 400, "event": "module", "action": "start", "labels": {"path": "quick", "task": "docs/ck/zadania/c.md"}},
            {"t": t + 401, "event": "module", "action": "abandon", "how": "clear",
             "labels": {"path": "quick", "task": "docs/ck/zadania/c.md"}},
        )
        data = stats.collect(self.root)
        bug, quick = data["paths"]["bug"], data["paths"]["quick"]
        self.assertEqual((bug["turns"], bug["pass"], bug["block"], bug["verifierRounds"]), (3, 1, 2, 2))
        self.assertEqual(bug["roundsPerTurnEnd"], 2.0)
        self.assertEqual(bug["stopMsMedian"], 500)
        self.assertEqual(bug["preTool"], {"scope": 1})
        self.assertEqual(bug["deescalated"], 1)
        self.assertEqual(bug["gateWaitMinMedian"], 2.0)
        self.assertEqual((bug["reviews"], bug["reviewVetoes"]), (1, 1))   # bez etykiety: ostatnie zadanie
        self.assertEqual(data["paths"]["feature"]["routed"], 1)
        self.assertEqual((quick["escalate"], quick["pathEscalated"]), (1, 1))
        self.assertEqual(quick["turns"], 2)                              # tura bez etykiety: bieżące zadanie
        text = "\n".join(stats.render(data))
        self.assertIn("rundy weryfikatorów: 2", text)
        self.assertIn("deeskalacje 1", text)
        self.assertIn("z uwagami Important 1", text)
        self.assertEqual((quick["started"], quick["abandoned"]), (2, 1))
        self.assertEqual(quick["pair"]["tasks"], 1)                      # porzucone c.md poza parą główną
        self.assertIn("porzucone 1", text)

    def test_time_to_merge_and_followups(self):
        day = 86400
        start = 2_000_000
        self.write({"t": start, "event": "module", "action": "start",
                    "labels": {"path": "bug", "task": "docs/ck/zadania/a.md"}},
                   {"t": start + 10, "event": "module", "action": "start",
                    "labels": {"path": "bug", "task": "docs/ck/zadania/b.md"}})
        # zadanie a: gałąź, merge po 3 h, potem fix w tym samym pliku po 2 dniach
        git(self.root, "checkout", "-qb", "fa")
        (self.root / "docs/ck/zadania").mkdir(parents=True)
        (self.root / "docs/ck/zadania/a.md").write_text("a\n")
        (self.root / "app.py").write_text("x = 2\n")
        self.commit("fix: a", at=start + 3600)
        git(self.root, "checkout", "-q", "main")
        env = {**os.environ, "GIT_AUTHOR_DATE": f"@{start + 3 * 3600} +0000",
               "GIT_COMMITTER_DATE": f"@{start + 3 * 3600} +0000"}
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge a", "fa", env=env)
        (self.root / "app.py").write_text("x = 3\n")
        self.commit("fix(app): popraw a", at=start + 2 * day)
        # zadanie b: merge po 1 h, później tylko feat w innym pliku
        (self.root / "docs/ck/zadania/b.md").write_text("b\n")
        (self.root / "b.py").write_text("y = 1\n")
        self.commit("feat: b", at=start + 2 * day + 3600)
        (self.root / "c.py").write_text("z = 1\n")
        self.commit("fix: c", at=start + 3 * day)
        p = stats.collect(self.root)["paths"]["bug"]["pair"]
        self.assertEqual(p["ref"], "main")
        self.assertEqual((p["tasks"], p["merged"], p["followup"]), (2, 2, 1))
        self.assertEqual(p["followup_rate"], 0.5)
        self.assertEqual(p["merge_h"], round((3 + (2 * 24 + 1)) / 2, 1))

    def test_cli_empty_and_json(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        r = subprocess.run([sys.executable, "-m", "ck", "info", "--stats"], cwd=self.root, capture_output=True,
                           text=True, encoding="utf-8", env=env, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dziennik hooków jest pusty", r.stdout)
        self.write({"t": int(time.time()), "event": "stop", "result": "pass", "ms": 5})
        r = subprocess.run([sys.executable, "-m", "ck", "info", "--stats", "--json", "--days", "1"], cwd=self.root,
                           capture_output=True, text=True, encoding="utf-8", env=env, stdin=subprocess.DEVNULL)
        data = json.loads(r.stdout)
        self.assertEqual(data["paths"][stats.NONE]["pass"], 1)

    def test_gates_review_verdict_is_recorded(self):
        script = ROOT / "modules/module-gates/hooks/scope.py"
        r = subprocess.run([sys.executable, str(script), "review", "--verdict", "important", "--important", "2"],
                           cwd=self.root, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual((rec["action"], rec["verdict"], rec["important"]), ("review", "important", 2))
        self.assertEqual(stats.collect(self.root)["paths"][stats.NONE]["reviewVetoes"], 1)

    def test_log_rotates(self):
        from ck import modhooks

        self.log.write_text("x" * 10)
        old = modhooks.LOG_MAX
        modhooks.LOG_MAX = 5
        try:
            modhooks._log(self.root, {"event": "stop", "result": "pass"})
        finally:
            modhooks.LOG_MAX = old
        self.assertEqual((self.log.parent / "log.1.jsonl").read_text(), "x" * 10)
        self.assertEqual(len(self.log.read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
