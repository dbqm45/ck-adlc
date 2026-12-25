"""Telemetry: `ck info --stats` from the hook log and git history (Stage 5)."""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from ck import stats

ROOT = Path(__file__).resolve().parents[1]


def git(root: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True,
                          env=env).stdout


class DayTest(unittest.TestCase):
    def test_a_far_day_as_on_windows(self):
        """fromtimestamp of Windows ends in the year 3000; a lesson edited by hand can have a later date."""
        class Windows(dt.datetime):
            @classmethod
            def fromtimestamp(cls, t, tz=None):
                if t > 32536850399:
                    raise OSError(22, "Invalid argument")
                return super().fromtimestamp(t, tz)

        with mock.patch.object(stats.dt, "datetime", Windows):
            for t, day in ((0, "1970-01-01"), (86399.9, "1970-01-01"), (1766684431, "2025-12-25"), (1e11 - 1, "5138-11-16"),
                           (253402300799, "9999-12-31")):
                try:
                    found = stats._day(t)
                except OSError as e:
                    found = str(e)
                self.assertEqual(found, day, "wrong day")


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
            {"t": t + 1, "event": "module", "action": "start", "labels": {"path": "bug", "task": "docs/ck/tasks/a.md"},
             "routed": "feature"},
            {"t": t + 2, "event": "module", "action": "repro", "labels": {"path": "bug", "task": "docs/ck/tasks/a.md"}},
            {"t": t + 3, "event": "stop", "result": "block", "kind": "verify", "ms": 400, "labels": {"path": "bug"}},
            {"t": t + 4, "event": "stop", "result": "block", "kind": "verify", "ms": 600, "labels": {"path": "bug"}},
            {"t": t + 5, "event": "pre-tool", "result": "block", "kind": "scope", "labels": {"path": "bug"}},
            {"t": t + 122, "event": "module", "action": "verify", "labels": {"path": "bug", "task": "docs/ck/tasks/a.md"}},
            {"t": t + 130, "event": "stop", "result": "pass", "ms": 500, "labels": {"path": "bug"}},
            {"t": t + 140, "event": "module", "module": "module-gates", "action": "review", "verdict": "important"},
            {"t": t + 200, "event": "module", "action": "start", "labels": {"path": "quick", "task": "docs/ck/tasks/b.md"}},
            {"t": t + 201, "event": "stop", "result": "escalate", "kind": "quick-limit", "ms": 50,
             "labels": {"path": "quick"}},
            {"t": t + 300, "event": "stop", "result": "pass", "ms": 10},
            {"t": t + 400, "event": "module", "action": "start", "labels": {"path": "quick", "task": "docs/ck/tasks/c.md"}},
            {"t": t + 401, "event": "module", "action": "abandon", "how": "clear",
             "labels": {"path": "quick", "task": "docs/ck/tasks/c.md"}},
        )
        data = stats.collect(self.root)
        bug, quick = data["paths"]["bug"], data["paths"]["quick"]
        self.assertEqual((bug["turns"], bug["pass"], bug["block"], bug["verifierRounds"]), (3, 1, 2, 2))
        self.assertEqual(bug["roundsPerTurnEnd"], 2.0)
        self.assertEqual(bug["stopMsMedian"], 500)
        self.assertEqual(bug["preTool"], {"scope": 1})
        self.assertEqual(bug["deescalated"], 1)
        self.assertEqual(bug["gateWaitMinMedian"], 2.0)
        self.assertEqual((bug["reviews"], bug["reviewVetoes"]), (1, 1))   # no label: the last task
        self.assertEqual(data["paths"]["feature"]["routed"], 1)
        self.assertEqual((quick["escalate"], quick["pathEscalated"]), (1, 1))
        self.assertEqual(quick["turns"], 2)                              # turn without a label: the current task
        text = "\n".join(stats.render(data))
        self.assertIn("verifier rounds: 2", text)
        self.assertIn("de-escalations 1", text)
        self.assertIn("with Important findings 1", text)
        self.assertEqual((quick["started"], quick["abandoned"]), (2, 1))
        self.assertEqual(quick["pair"]["tasks"], 1)                      # the abandoned c.md is outside the main pair
        self.assertIn("abandoned 1", text)

    def test_time_to_merge_and_followups(self):
        day = 86400
        start = 2_000_000
        self.write({"t": start, "event": "module", "action": "start",
                    "labels": {"path": "bug", "task": "docs/ck/tasks/a.md"}},
                   {"t": start + 10, "event": "module", "action": "start",
                    "labels": {"path": "bug", "task": "docs/ck/tasks/b.md"}})
        # task a: branch, merge after 3 h, then a fix in the same file after 2 days
        git(self.root, "checkout", "-qb", "fa")
        (self.root / "docs/ck/tasks").mkdir(parents=True)
        (self.root / "docs/ck/tasks/a.md").write_text("a\n")
        (self.root / "app.py").write_text("x = 2\n")
        self.commit("fix: a", at=start + 3600)
        git(self.root, "checkout", "-q", "main")
        env = {**os.environ, "GIT_AUTHOR_DATE": f"@{start + 3 * 3600} +0000",
               "GIT_COMMITTER_DATE": f"@{start + 3 * 3600} +0000"}
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge a", "fa", env=env)
        (self.root / "app.py").write_text("x = 3\n")
        self.commit("fix(app): correct a", at=start + 2 * day)
        # task b: merge after 1 h, later only a feat in another file
        (self.root / "docs/ck/tasks/b.md").write_text("b\n")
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
        self.assertIn("the hook log is empty", r.stdout)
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

    def test_a_task_that_waits_for_the_human_is_not_finished(self):
        """The real commands write the log: a bug and a quick change with a weakened old test (ADR-0023)."""
        test = "import unittest\nfrom calc import value\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        {}\n"
        unit = f'"{sys.executable}" -m unittest discover -s tests'
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "HOME": home.name, "USERPROFILE": home.name}
        env.pop("CLAUDECODE", None)

        def paths(*args):
            r = subprocess.run([sys.executable, str(ROOT / "modules/module-paths/hooks/paths.py"), *args], cwd=self.root, env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        def counts(path):
            r = subprocess.run([sys.executable, "-m", "ck", "info", "--stats", "--json"], cwd=self.root, env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")
            data = json.loads(r.stdout)["paths"][path]
            return data["finished"], data["notProven"]

        (self.root / "adlc.config.json").write_text(json.dumps({"paths": {"proof": {"oldTests": unit}}}), encoding="utf-8")
        (self.root / "calc.py").write_text("def value():\n    return 2\n", encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests/test_calc.py").write_text(test.format("self.assertEqual(value(), 2)"), encoding="utf-8")
        self.commit("calc", at=1_000_100)
        proof = ["--cmd", unit, "--expect", "2 != 1"]
        for path, start, prove, old, waits, after in (
                ("bug", ["--current", "2", "--expected", "1", "--unchanged", "x"], ["verify"], "value()", True, (1, 0)),
                ("bug", ["--current", "2", "--expected", "1", "--unchanged", "x"], ["verify"], "", False, (2, 0)),
                ("quick", ["--dod", "x."], ["finish", *proof], "value()", True, (1, 0)),
                ("quick", ["--dod", "x."], ["finish", "--unproven", "x"], "value()", True, (2, 1))):
            with self.subTest(path=path, prove=prove, waits=waits):
                paths("start", path, "--title", f"{path} {after}", *start)
                if old:
                    (self.root / "tests/test_calc.py").write_text(test.format(old), encoding="utf-8")
                (self.root / "tests/test_new.py").write_text(test.format("self.assertEqual(value(), 1)"), encoding="utf-8")
                repro = ["--cmd", unit.replace("-s tests", "-s tests -p test_new.py"), "--expect", "2 != 1"]
                if path == "bug":
                    paths("repro", *repro)
                (self.root / "calc.py").write_text("def value():\n    return 1\n", encoding="utf-8")
                paths(*prove)
                if waits:
                    self.assertEqual(counts(path), (after[0] - 1, 0))
                    paths("checked")
                self.assertEqual(counts(path), after)
                last = json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])
                self.assertEqual("status" in last, waits, last)              # none for a verified bug: old cores do not know the word
                git(self.root, "checkout", "-q", "--", ".")
                (self.root / "tests/test_new.py").unlink()

    def test_finished_tasks_and_how_many_were_not_proven(self):
        """ADR-0022, requirement 8."""
        def event(t, task, action, path="quick", **more):
            return {"t": t, "event": "module", "action": action, "labels": {"path": path, "task": task}, **more}

        self.write(event(1, "a.md", "finish"),                               # written before the statuses
                   event(2, "b.md", "finish", status="done, not proven"),
                   event(3, "c.md", "finish", status="done, not proven"), event(4, "c.md", "finish", status="done"),
                   event(5, "d.md", "finish", status="done"), event(6, "d.md", "reopen"),
                   event(7, "e.md", "verify", "bug"),
                   event(8, "f.md", "finish", "feature", status="to check"),
                   event(9, "g.md", "finish", "feature", status="to check"), event(10, "g.md", "checked", "feature"))
        data = stats.collect(self.root)
        self.assertEqual({p: (x["finished"], x["notProven"]) for p, x in data["paths"].items()},
                         {"quick": (3, 1), "bug": (1, 0), "feature": (1, 0)})
        text = "\n".join(stats.render(data))
        self.assertIn("finished 3 (not proven 1)", text)

    # repeated mistakes (lesson loop, requirement 3)

    @staticmethod
    def start(t, task):
        return {"t": t, "event": "module", "module": "module-paths", "action": "start",
                "labels": {"path": "quick", "task": task}}

    @staticmethod
    def block(t, subject="a.py", session="s1", result="block", **more):
        return {"t": t, "event": "pre-tool", "session": session, "result": result, "module": "module-gates",
                "kind": "scope", "labels": {}, "subjects": [subject] if subject else [], **more}

    @staticmethod
    def comment(t, subject="src", kind="edge-case"):
        return {"t": t, "event": "module", "module": "module-gates", "action": "review-comment", "kind": kind,
                **({"subjects": [subject]} if subject else {})}

    def new(self):
        return {e["key"]: e for e in stats.repeats(self.root)["new"]}

    def test_one_task_is_not_a_repeat(self):
        self.write(self.start(100, "a.md"), self.block(101), self.block(102), self.block(103, session="s2"),
                   {"t": 104, "event": "module", "action": "finish", "labels": {"task": "a.md"}},
                   self.block(105, session="s3"))                       # finish does not close the task
        self.assertEqual(self.new(), {})

    def test_two_tasks_are_a_repeat_with_count_and_dates(self):
        day = 86400
        self.write(self.start(100, "a.md"), self.block(101), self.block(102),
                   self.start(day, "b.md"), self.block(day + 1, result="escalate"),
                   self.start(2 * day, "c.md"), self.block(2 * day + 1, subject="other.py"))
        self.assertEqual(self.new(), {"module-gates:scope:a.py": {
            "key": "module-gates:scope:a.py", "module": "module-gates", "kind": "scope", "subject": "a.py",
            "source": "gate", "count": 2, "first": "1970-01-01", "last": "1970-01-02", "again": False}})

    def test_review_comments_after_finish(self):
        for t, task in ((100, "a.md"), (200, "b.md")):
            self.write(self.start(t, task), {"t": t + 1, "event": "module", "action": "finish", "labels": {"task": task}},
                       self.comment(t + 2), self.comment(t + 3, subject="", kind="other"))
        self.assertEqual([(k, e["source"], e["count"]) for k, e in self.new().items()],
                         [("module-gates:edge-case:src", "review", 2)])

    def test_without_a_task_the_session_counts_and_without_a_session_the_day(self):
        self.write(self.start(100, "a.md"), {"t": 101, "event": "module", "action": "abandon", "labels": {"task": "a.md"}},
                   self.block(102, "one", "s1"), self.block(103, "one", "s1"),
                   self.block(104, "two", "s1"), self.block(105, "two", "s2"),
                   self.comment(106, "day"), self.comment(107, "day"), self.comment(108, "days"),
                   self.comment(90000, "days"))
        self.assertEqual(set(self.new()), {"module-gates:scope:two", "module-gates:edge-case:days"})

    def test_what_does_not_count(self):
        for t, task in ((100, "a.md"), (200, "b.md")):
            self.write(self.start(t, task), self.block(t + 1, subject=""), self.block(t + 2, "p", result="pass"),
                       self.block(t + 3, "e", result="error-pass"),
                       {"t": t + 4, "event": "module", "action": "verify", "subjects": ["v"]})
        self.assertEqual(self.new(), {})

    def test_most_frequent_first(self):
        for i in range(3):
            self.write(self.start(100 * i, f"{i}.md"), self.block(100 * i + 1, "z"),
                       *([self.block(100 * i + 2, "a")] if i else []))
        self.assertEqual([(e["subject"], e["count"]) for e in stats.repeats(self.root)["new"]], [("z", 3), ("a", 2)])

    def test_sent_lesson_comes_back_only_with_a_newer_version(self):
        """Sending lessons, requirement 8."""
        date = "2026-01-01T00:00:00+00:00"
        lesson = {"key": "module-gates:scope:a.py", "kind": "harness", "status": "proposed", "count": 2,
                  "first": "1970-01-01",
                  "last": "1970-01-01", "date": date, "what": "w", "change": "c", "file": "docs/ck/lessons/x.md"}
        store = self.log.parents[1] / "lessons.json"
        for i, version in enumerate(("0.7.0", "0.10.0", None, "x", "0.7.1", 8)):
            self.write(self.start(100 * i, f"{i}.md"), self.block(100 * i + 1, version=version))
        for sent, new in ((f"{date}, 0.7.0, by hand", True), (f"{date}, 0.7.1, by hand", False),
                          (f"{date}, 0.9.0, https://example.com/1", False),
                          ("2025-12-31T23:59:59+00:00, 0.7.0, by hand", False)):       # older than the proposal
            with self.subTest(sent):
                store.write_text(json.dumps({lesson["key"]: {**lesson, "sent": sent}}), encoding="utf-8")
                self.assertEqual([(e["count"], e["again"], e["sent"]) for e in self.new().values()],
                                 [(2, True, True)] if new else [])
        store.write_text(json.dumps({lesson["key"]: {**lesson, "sent": f"{date}, 0.7.0, ftp://x"}}), encoding="utf-8")
        self.assertEqual(len(stats.repeats(self.root)["damaged"]), 1)

    def test_missing_and_damaged_log(self):
        self.assertEqual(stats.repeats(self.root), {"new": [], "decided": [], "damaged": []})
        self.log.write_bytes(b'{"t": "x"}\n[1]\nnot json\n\xff\xfe\n{"t": NaN, "result": "block", "subjects": ["a"]}\n')
        for t, task in ((100, "a.md"), (200, "b.md")):
            self.write(self.start(t, task), self.block(t + 1, "a\n`b`", module=7), self.block(t + 2, "ok"),
                       self.block(t + 3, None, subjects="text"), self.block(t + 4, None, subjects=[None, {}]))
        self.assertEqual(set(self.new()), {"_:scope:a__b_", "module-gates:scope:ok"})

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



class TaskTimeTest(unittest.TestCase):
    """ADR-0024: the time of the harness per path, as medians of the finished tasks."""
    setUp, tearDown, commit, write = StatsTest.setUp, StatsTest.tearDown, StatsTest.commit, StatsTest.write
    KEYS = ("runsMsMedian", "ownMsMedian", "turnEndsMsMedian")

    def task(self, name, path, start, runs, own, end, last="finish"):
        """(records of the hook log, records of the commands) of one task."""
        labels = {"labels": {"path": path, "task": name}}
        log = [{"t": start, "event": "module", "action": "start", **labels},
               {"t": start + 1, "event": "stop", "result": "block", "kind": "verify", "ms": end - 1},
               {"t": start + 2, "event": "module", "action": last, **labels},
               {"t": start + 3, "event": "stop", "result": "pass", "ms": 1, **labels},
               {"t": start + 4, "event": "stop", "result": "pass", "ms": 5000, **labels}]
        times = [{"t": start, "task": name, "command": "start", "exit": 0, "ms": own - 10, "runs": 0},
                 {"t": start + 2, "task": name, "command": last, "exit": 0, "ms": runs + 10, "runs": runs},
                 {"t": start + 3, "task": name, "command": "report", "exit": 0, "ms": 5000, "runs": 0}]
        return log, times

    def fill(self, *tasks, extra=()):
        self.write(*(r for log, _ in tasks for r in log))
        with self.log.with_name("times.jsonl").open("a", encoding="utf-8") as f:
            f.write("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for _, times in tasks for r in (*extra, *times)))

    def times(self, days=None):
        paths = stats.collect(self.root, days)["paths"]
        return {p: tuple(x.get(k) for k in self.KEYS) for p, x in paths.items()}

    def tasks(self, now=1000):
        return (self.task("a", "quick", now, 100, 50, 10), self.task("b", "quick", now + 10, 300, 70, 20),
                self.task("c", "quick", now + 20, 200, 60, 90), self.task("d", "bug", now + 30, 1000, 500, 40, "verify"))

    def test_two_paths(self):
        self.fill(*self.tasks())
        self.assertEqual(self.times(), {"quick": (200, 60, 20), "bug": (1000, 500, 40)})
        text = "\n".join(stats.render(stats.collect(self.root)))
        self.assertIn("time of the harness on a finished task (medians): runs of the project's commands 1.0 s, own work of paths.py 0.5 s", text)

    def test_only_finished_tasks(self):
        open_task = self.task("e", "quick", 2000, 9000, 9000, 9000)
        self.fill(*self.tasks(), (open_task[0][:2], open_task[1][:1]))
        self.write({"t": 3000, "event": "module", "action": "reopen", "labels": {"path": "quick", "task": "c"}})
        self.assertEqual(self.times()["quick"], (200, 60, 15))

    def test_no_file_with_times(self):
        self.write(*(r for log, _ in self.tasks() for r in log))
        data = stats.collect(self.root)
        self.assertEqual({p: tuple(x.get(k, "no key") for k in self.KEYS) for p, x in data["paths"].items()},
                         {"quick": (None,) * 3, "bug": (None,) * 3})
        self.assertNotIn("time of the harness", "\n".join(stats.render(data)))

    def test_damaged_records(self):
        self.fill(*self.tasks(), extra=["{", "[]", "7", "\x00", json.dumps({"task": "a", "command": "finish", "exit": 0, "ms": "x", "runs": 1}),
                                        json.dumps({"t": "x", "task": "a", "command": "start", "exit": 0, "ms": 1, "runs": 1}),
                                        json.dumps({"task": ["a"], "command": {}, "exit": 0, "ms": 1, "runs": None})])
        self.assertEqual(self.times(), {"quick": (200, 60, 20), "bug": (1000, 500, 40)})

    def test_numbers_that_are_too_large(self):
        big = 10 ** 400
        self.fill(*self.tasks(), extra=[{"t": big, "task": "a", "command": "finish", "exit": 0, "ms": 1, "runs": 1},
                                        {"t": 1, "task": "a", "command": "test", "exit": 0, "ms": big, "runs": big}])
        self.write({"t": 1500, "event": "stop", "result": "pass", "ms": big, "labels": {"path": "quick", "task": "a"}},
                   {"t": 1500, "event": "module", "action": "repro", "labels": {"path": "bug", "task": "z"}},
                   {"t": big, "event": "module", "action": "verify", "labels": {"path": "bug", "task": "z"}})
        self.assertEqual(self.times(), {"quick": (200, 60, 20), "bug": (1000, 500, 40)})
        stats.render(stats.collect(self.root))

    def test_a_start_that_was_cut_off(self):
        now, day = int(time.time()), 86400
        old, new = self.task("a", "quick", now - 3 * day, 100, 50, 10), self.task("b", "quick", now - 100, 300, 70, 20)
        late = [{**r, "t": now - 50} if i else r for i, r in enumerate(old[0])], [{**r, "t": now - 50} if i else r for i, r in enumerate(old[1])]
        self.fill(late, new)
        self.assertEqual(self.times(1)["quick"], (300, 70, 20))
        self.assertEqual(self.times()["quick"], (200, 60, 15))

    def test_a_resumed_task_has_partial_times(self):
        log, times = self.task("a", "feature", 1000, 100, 50, 10)
        log[0]["action"] = times[0]["command"] = "resume"
        self.fill((log, times))
        self.assertEqual(self.times()["feature"], (None,) * 3)

    def test_the_order_is_that_of_the_file(self):
        self.fill(*[([{**r, "t": 5000 - i} for i, r in enumerate(log)], [{**r, "t": 5000 - i} for i, r in enumerate(times)])
                    for log, times in self.tasks()[:1]])
        self.assertEqual(self.times()["quick"], (100, 50, 10))

    def test_the_other_metrics_stay(self):
        self.write(*(r for log, _ in self.tasks() for r in log))
        before = stats.collect(self.root)
        self.fill(*((([], times)) for _, times in self.tasks()))
        after = stats.collect(self.root)
        for data in (before, after):
            for x in data["paths"].values():
                for key in self.KEYS:
                    x.pop(key, None)
        self.assertEqual(after, before)
        self.assertEqual((after["records"], after["paths"]["quick"]["turns"]), (20, 9))


if __name__ == "__main__":
    unittest.main()
