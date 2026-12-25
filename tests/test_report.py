"""ADR-0024: the report of a finished task, made from the saved proof, and the time of the harness on it."""

import inspect
import io
import json
import os
import re
import signal
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import test_proof as tp
from ck import stats

SKILLS = tp.HOOKS.parent / "skills"
HEAD, LAST = "Report of the harness: ", "Not in this report: the verifiers and hooks at the end of the turn, and the review."
NONE = f"Open points:\n- none\n\n{LAST}"
TIME = re.compile(r"\nTime of the harness on this task:\n(?:- .*\n)+")
KEEP = "1. value() is a number.\n   Test: tests/test_value.py, passes before the change"
MANUAL = tp.FIRST + "\n2. It looks right.\n   Test: manual, look at the page"
PLAIN = tp.case("value", "self.assertTrue(value())")


def report_in(out):
    """The last report in this output, without the time."""
    text = out[out.rindex(HEAD):] if HEAD in out else ""
    return TIME.sub("", text[:text.find(LAST) + len(LAST)])


def points(out):
    text = report_in(out)
    return text[text.find("Open points:"):]


class Base(tp.FeatureProof):
    """The three paths, each to the end."""
    SETTINGS = {}

    def setUp(self):
        super().setUp()
        self.settings.update(self.SETTINGS)

    def started(self, path, *args, title="Discount"):
        out = self.cli("start", path, "--title", title, *args)
        self.rel = json.loads(out.splitlines()[0])["file"]

    def quick(self, *args, title="Discount", code=0):
        if not self.state():
            self.started("quick", "--dod", "value() returns 1.", title=title)
            self.write("tests/test_value.py", tp.TEST)
            self.write("calc.py", tp.FIXED)
        return self.cli("finish", *(args or ("--cmd", tp.unit(), "--expect", tp.WRONG)), code=code)

    def bug(self, *extra, current="2", test=tp.TEST, expect=tp.WRONG):
        self.started("bug", "--current", current, "--expected", "1", "--unchanged", "The rest.")
        self.write("tests/test_value.py", test)
        self.cli("repro", "--cmd", tp.unit(), "--expect", expect, *extra)
        self.write("calc.py", tp.FIXED)
        return self.cli("verify")

    def feature(self):
        return self.done()

    def report(self, code=0):
        return self.cli("report", code=code)

    def stop(self):
        out = io.StringIO()
        with redirect_stdout(out):
            tp.paths.hook(json.dumps({"event": "stop", "root": str(self.root), "cwd": str(self.root), "host": "claude"}))
        return json.loads(out.getvalue())

    def stop_with_settings(self):
        out = io.StringIO()
        with redirect_stdout(out):
            tp.paths.hook(json.dumps({"event": "stop", "root": str(self.root), "cwd": str(self.root), "settings": self.settings}))
        return json.loads(out.getvalue())

    def log(self, name="log"):
        return self.root / f".git/ck-adlc/hooks/{name}.jsonl"

    def section(self):
        text = self.read(self.rel)
        self.assertLessEqual(text.count("\n## Report\n"), 1)
        return text.partition("\n## Report\n")[2]


class ReportTest(Base):
    """Requirement 1: the report is made from the saved proof."""

    def test_every_path(self):
        for path, again, parts in (
                ("feature", self.feature, ("requirement 1: value() returns 1.", f"  with the break: fails with the expected message `{tp.BROKEN}` (exit code 1)")),
                ("bug", self.bug, ("- the bug\n",)), ("quick", self.quick, ("- the quick change\n",))):
            with self.subTest(path=path):
                self.git("reset", "-q", "--hard", self.head)
                self.git("clean", "-qfd")
                out = again()
                self.assertIn(HEAD, out)
                got = self.report()
                self.assertEqual(report_in(got), report_in(out))
                status = "verified" if path == "bug" else "done"
                for part in (HEAD + "Discount", f"Path: {path}. Status: `{status}`.", f"  command: {tp.unit()}\n",
                             f"  on the old version: fails with the expected message `{tp.WRONG}` (exit code 1)\n",
                             "  on the final version: passes\n", "- old tests on the new code: not run, because", *parts):
                    self.assertIn(part, got)
                self.assertRegex(got, TIME)
                self.assertTrue(got.endswith(NONE + "\n"), got)
                self.assertNotIn('"report"', self.cli("status"))
                self.assertGreater(out.index(HEAD), out.index("Old tests on the new code:"))      # after the present lists
                self.cli("clear")

    def test_no_test_runs_and_the_task_file_is_not_the_source(self):
        self.feature()
        want = report_in(self.report())
        text = self.read(self.rel).replace(tp.WRONG, "nothing").replace('"result"', '"x"').replace("not run", "hold")
        self.write(self.rel, text)
        with mock.patch.object(tp.paths, "run_cmd", side_effect=AssertionError("a run")):
            self.assertEqual(report_in(self.report()), want)

    def holds_no_more(self, why):
        got = self.report(code=1)
        self.assertTrue(got.startswith("THIS REPORT DOES NOT HOLD ANY MORE: "), got)
        self.assertIn(why, got.splitlines()[0])
        self.assertNotRegex(got, r"Status: `(done|verified)`")
        self.assertIn("Status: not proven now", got)

    def test_a_change_after_the_proof(self):
        for path, make, old, new in (("quick", self.quick, "value() returns 1.", "value() returns 5."),
                                     ("bug", self.bug, "## Current\n\n2", "## Current\n\n3"),
                                     ("feature", self.feature, "- The signature", "- The name")):
            with self.subTest(path=path):
                self.git("reset", "-q", "--hard", self.head)
                self.git("clean", "-qfd")
                make()
                want = report_in(self.report())
                text = self.read(self.rel)
                self.assertIn(old, text)
                for rel, other, why in (("calc.py", tp.FIXED + "\n", "the code or a test changed"),
                                        ("tests/test_value.py", tp.TEST + "\n", "the code or a test changed"),
                                        (self.rel, text.replace(old, new, 1), "the text of the task changed")):
                    before = self.read(rel)
                    self.write(rel, other)
                    self.holds_no_more(why)
                    self.write(rel, before)
                    self.assertEqual(report_in(self.report()), want)
                (self.root / self.rel).unlink()
                self.holds_no_more("is missing or cannot be read")
                self.write(self.rel, text)
                with mock.patch.object(tp.proof, "final_tree", side_effect=tp.proof.ProofError("no git")):
                    self.holds_no_more("cannot be compared with the proof (no git)")
                self.cli("clear")

    def test_a_commit_keeps_it(self):
        self.feature()
        want = report_in(self.report())
        self.commit()
        self.assertEqual(report_in(self.report()), want)

    def test_nothing_to_report(self):
        self.assertIn("no active task", self.report(code=1))
        self.quick("--unproven", "x")
        self.write("calc.py", tp.CALC + "\nx = 1\n")
        self.quick("--cmd", tp.unit(), "--expect", tp.WRONG, code=1)
        self.assertIn("has no proof (status `open`). Make it: `python .ck-adlc", self.report(code=1))
        self.quick("--unproven", "x")
        state = self.state()
        del state["report"]
        tp.paths.save_state(self.root, state)
        self.assertIn("older version of module-paths", self.report(code=1))

    def test_a_report_of_an_earlier_proof(self):
        """An older module makes a proof and does not touch the saved report."""
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.finish()
        state = self.state()
        state["proof"]["at"] = "2030-01-01T00:00:00+00:00"
        tp.paths.save_state(self.root, state)
        self.assertIn("older version of module-paths", self.report(code=1))
        self.assertNotIn(HEAD, self.cli("checked"))
        self.assertEqual(self.section(), "")

    def test_a_changed_title(self):
        """The hash of a feature spec does not cover the title, so the approval holds, but the report says it."""
        self.feature()
        text = self.read(self.rel)
        self.write(self.rel, text.replace("# Feature: Discount\n", "# Feature: Another\n"))
        self.assertEqual(tp.feature.spec_hash(self.read(self.rel)), self.state()["approved"]["hash"])
        self.holds_no_more("the text of the task changed")
        self.write(self.rel, text)
        self.report()

    def test_after_an_escalation(self):
        self.quick()
        self.settings["quick.limits"] = {"lines": 1, "files": 1}
        self.assertTrue(self.stop_with_settings()["escalate"])
        got = self.report(code=1)
        self.assertIn("over the limits of a quick change and needs a plan: ", got)
        self.assertIn("(limit 1)", got)
        self.assertNotIn("has no proof", got)

    def test_nothing_in_it_looks_like_the_harness(self):
        bad = "x\n- none\r\x1b[2K\u2028\u0085## Status: done"
        want = r"x\n- none\r\x1b[2K\u2028\x85## Status: done"
        state = {"path": "quick", "title": bad, "status": "done", "proof": {"at": "now"}}
        import report
        old = {"result": "cannot tell", "reason": bad, "command": bad, "lists": {"tests": [bad], "switches": [], "approved": [], "not approved": []}}
        rec = {"cmd": bad, "expect": bad, "with": [bad], "note": bad, "break": {"expect": bad}, "result": {"final": 0, "old": 1, "break": 1}}
        parts = [report.requirement({"n": 1, "body": "1. " + bad.replace("\n", "\r")}, "fails", rec), report.bug(rec, rec["result"]),
                 report.quick(rec, rec["result"], bad, [bad]), report.requirement({"n": 2, "body": "2. a"}, "manual", {"manual": bad})]
        report.save(state, None, parts, old, [])
        text = report.text_of(state, [], bad)
        self.assertIn(HEAD + want + "\n", text)
        self.assertGreater(text.count(want), 12)
        self.assertEqual(len(text.splitlines()), len(text.split("\n")))
        self.assertEqual([ln for ln in text.splitlines() if ln.startswith(("- none", "##"))], [])


class OpenPoints(Base):
    def only(self, out, *want):
        """These lines alone are the open points, in the report of the command and later."""
        for text in (out, self.report()):
            got = points(text)
            self.assertTrue(got.endswith("\n\n" + LAST), got)
            found = [ln for ln in got.splitlines()[1:-2] if ln.startswith("- ")]
            self.assertEqual(len(found), len(want), got)
            for part, ln in zip(want, found):
                self.assertIn(part, ln)
            self.assertNotIn("- none", found)


class OpenPointsTest(OpenPoints):
    """Requirement 2: what is not proven is always listed."""

    def test_a_clean_task(self):
        self.assertEqual(points(self.feature()), NONE)

    def test_not_proven(self):
        self.only(self.quick("--unproven", "only a comment"), "the task is not proven, because only a comment")

    def test_not_proven_and_waiting(self):
        self.started("quick", "--dod", "x")
        self.write("tests/test_calc.py", "import nothing\n")
        self.write("calc.py", tp.FIXED)
        with mock.patch.object(tp.proof.OldTests, "judge", return_value=("broken", "it fails twice", "")):
            out = self.quick("--unproven", "a comment")
        self.assertIn("Status: `to check`", out)
        self.only(out, "the task is not proven, because a comment", "for the review: Changed old tests:",
                  "old tests on the new code: broken, because it fails twice: waits for the human")
        out = self.cli("checked")
        self.assertIn("Status: `done, not proven`", out)
        self.only(out, "the task is not proven", "for the review", "broken, because it fails twice: confirmed by Test, 20")

    def test_checked_by_hand(self):
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.only(self.finish(), "requirement 2 is checked by hand (look at the page): waits for the human")
        self.only(self.cli("checked"), "requirement 2 is checked by hand (look at the page): confirmed by Test, 20")

    def test_passes_before_the_change(self):
        self.approved(KEEP)
        self.write("tests/test_value.py", PLAIN)
        self.write("calc.py", tp.FIXED)
        self.save(expect=None)
        self.brk(patch=tp.diff("calc.py", tp.FIXED, tp.FIXED.replace("1", "0")), expect="0 is not true")
        out = self.finish()
        self.assertIn("  on the old version: passes\n", report_in(out))
        self.only(out, "requirement 1: its test passes before the change")

    def test_inside_the_code(self):
        self.approved(tp.INSIDE)
        code = "import unittest\n" + tp.FIXED + tp.TEST.split("\n", 2)[2]
        self.write("calc.py", code)
        self.save(cmd=tp.unit("calc"), expect=None)
        self.brk(patch=tp.diff("calc.py", code, code.replace("return 1", "return 7")))
        out = self.finish()
        self.assertIn("  on the old version: not run\n", report_in(out))
        self.only(out, "requirement 1: its tests are inside the code")

    def test_load(self):
        self.approved()
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk(patch=tp.diff("calc.py", tp.FIXED, tp.FIXED.replace("value", "other")), expect="cannot import name", extra=("--load",))
        self.only(self.finish(), "requirement 1: `--load`")
        self.cli("clear")
        self.git("reset", "-q", "--hard", self.head)
        self.write("calc.py", "def value(:\n")
        self.commit()
        self.only(self.bug("--load", expect="SyntaxError"), "the bug: `--load`")

    def test_only_its_own_files(self):
        self.approved()
        self.write("calc.py", tp.FIXED + "new = 1\n")
        self.write("tests/__init__.py", "from calc import new\n")
        with mock.patch.object(tp.proof.OldTests, "judge", return_value=("hold", "fine", "")):
            real = tp.proof.Versions.on_old
            with mock.patch.object(tp.proof.Versions, "on_old", lambda v, *a, **kw: (*real(v, *a, **kw)[:2], "", "only its own")):
                self.save()
                self.brk(patch=tp.diff("calc.py", tp.FIXED + "new = 1\n", tp.FIXED.replace("1", "7") + "new = 1\n"))
                out = self.finish()
        self.assertIn("requirement 1: on the old version the test ran with only its own test files", points(out))
        self.assertIn("requirement 1: on the old version the test ran with only its own test files", points(self.report()))

    def test_with_and_the_name_of_the_file(self):
        self.approved()
        self.write("calc.py", tp.FIXED)
        self.write("run.py", "import sys, unittest\nsys.argv = ['x', 'tests.test_' + 'value']\nunittest.main(module=None)\n")
        self.save(cmd=f"{tp.PY} run.py", extra=("--with", "run.py"))
        self.brk()
        self.only(self.finish(), "requirement 1: the command does not contain `test_value`",
                  "requirement 1: added to the old version with `--with`: run.py")

    def test_old_tests(self):
        """A result other than `hold` waits; with `hold` the files for the review are named."""
        self.started("quick", "--dod", "x")
        self.write("calc.py", tp.FIXED)
        self.write("tests/test_calc.py", tp.case("other", "self.assertTrue(value())"))
        for word, want in (("hold", ()), ("flaky", ("flaky, because why: waits for the human",)), ("broken", ("broken, because why: waits",)),
                           ("cannot tell", ("cannot tell, because why: waits",))):
            with self.subTest(result=word), mock.patch.object(tp.proof.OldTests, "judge", return_value=(word, "why", "")):
                self.write("calc.py", tp.FIXED + f"# {word}\n")
                self.write("tests/test_value.py", tp.TEST)
                out = self.quick()
                self.only(out, "for the review: Changed old tests", *want)
                self.assertIn("  - tests/test_calc.py (1 removed line)", points(out))

    def test_a_contract(self):
        self.write("openapi.yaml", "a: 1\n")
        self.approved()
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.only(self.finish(), "the implementation changed a contract (`openapi.yaml`)")
        self.cli("clear")
        self.git("clean", "-qfd")
        self.git("checkout", "-q", ".")
        self.write("openapi.yaml", "a: 1\n")
        self.commit()
        self.started("bug", "--current", "2", "--expected", "1", "--unchanged", "x")
        self.write("tests/test_value.py", tp.TEST)
        self.cli("repro", "--cmd", tp.unit(), "--expect", tp.WRONG)
        self.write("calc.py", tp.FIXED)
        self.write("openapi.yaml", "a: 2\n")
        self.only(self.cli("verify"), "the change touches a contract (`openapi.yaml`), and a bug has no section Contract")

    def test_a_quick_change_over_its_limits(self):
        self.settings["quick.limits"] = {"lines": 1, "files": 5}
        self.only(self.quick(), "the change is over the limits of a quick change and needs a plan: ")
        self.settings["quick.limits"] = {"lines": 100, "files": 5}
        self.write("infra/main.tf", "x\n")
        self.write("package.json", "{}\n")
        out = self.quick()
        self.only(out, "paths that need a plan: infra/main.tf; dependencies: package.json")

    def test_more_files_than_the_list_names(self):
        for i in range(7):
            self.write(f"infra/{i}.tf", "x\n")
        self.settings["quick.limits"] = {"lines": 100, "files": 50}
        self.only(self.quick(), "infra/0.tf, infra/1.tf, infra/2.tf, infra/3.tf, infra/4.tf and 2 more")

    def test_protected_paths_that_were_not_checked(self):
        with mock.patch.dict(sys.modules, {"ck": None}), mock.patch.object(tp.proof.shutil, "which", return_value=None):
            out = self.quick()
        self.only(out, "the protected paths (`gates.scope.protectedPaths`) were not checked")

    def test_a_policy_that_cannot_be_loaded(self):
        from ck import config
        real = config.load
        for kind, want in (("org", ["the protected paths (`gates.scope.protectedPaths`) were not checked, or not all of them"]), ("unknown", [])):
            def load(root, *args, kind=kind, **kw):
                found = real(root, *args, **kw)
                found.issues.append(config.Issue("extends", "project", kind, "why"))
                return found

            with self.subTest(kind=kind), mock.patch.object(config, "load", load):
                out = self.quick()
                self.assertIn(want[0] if want else NONE, points(out))

    def test_an_approval_despite_a_conflict(self):
        self.spec()
        self.cli("spec-review", "--verdict", "conflict", "--notes", "Rule 7\nsays 2")
        self.cli("approve", "--despite-conflict")
        self.write("tests/test_value.py", tp.TEST)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.only(self.finish(), r"the spec was approved despite a conflict with the domain (by Test, 20")
        self.assertIn(r"Rule 7\nsays 2", points(self.report()))

    def test_an_old_format(self):
        self.spec()
        self.write(self.rel, self.read(self.rel).replace("Format: 2\n", ""))
        self.review()
        self.write("calc.py", tp.FIXED)
        self.only(self.finish(), "the task is not proven, because the spec is in the old format", "The spec is in the old format")


class SectionTest(OpenPoints):
    """Requirement 3: the report is a section of the task file."""

    def same(self, out):
        """The section is the printed report without the time, and the last section."""
        got = self.section()
        self.assertTrue(got, "no section `## Report` in the task file")
        self.assertIn(report_in(out), got)
        self.assertNotIn("Time of the harness", got)
        self.assertNotIn("\n## ", got)

    def test_after_each_command(self):
        for make in (self.quick, self.bug, self.feature):
            with self.subTest(make=make.__name__):
                self.git("reset", "-q", "--hard", self.head)
                self.git("clean", "-qfd")
                self.same(make())
                self.write("other.py", "x = 1\n")
                out = self.cli("verify") if make == self.bug else self.quick() if make == self.quick else self.finish()
                self.same(out)
                self.assertNotIn("block", self.stop())
                self.cli("clear")

    def test_after_the_confirmation(self):
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.same(self.finish())
        self.assertIn("waits for the human", self.section())
        h = self.state()["check"]["hash"]
        self.same(self.cli("checked"))
        self.assertIn("confirmed by Test", self.section())
        self.assertEqual(self.state()["check"]["hash"], h)
        self.assertNotIn("block", self.stop())

    def test_it_goes_when_the_status_goes_back(self):
        self.git("checkout", "-qb", "feature")
        self.feature()
        self.commit()
        finished = self.read(self.rel)
        for change in ("other.py", None):
            if change:
                self.write(change, "x = 1\n")
            else:
                self.write(self.rel, finished)                               # as `git checkout` would restore it
            self.assertTrue(self.stop()["block"])
            self.assertEqual(self.section(), "")
            self.assertIn("\nStatus: approved\n", self.read(self.rel))
            self.assertIn("has no proof", self.report(code=1))
        self.finish()
        self.save()                                                          # another test, so another proof
        self.assertEqual(self.section(), "")

    def test_it_goes_with_repro_and_with_a_failed_proof(self):
        self.bug()
        self.write("calc.py", tp.CALC)
        self.cli("repro", "--cmd", tp.unit(), "--expect", tp.WRONG)
        self.assertEqual(self.section(), "")
        self.write("calc.py", tp.FIXED)
        self.cli("verify")
        self.assertNotEqual(self.section(), "")
        self.write("calc.py", tp.FIXED.replace("1", "3"))
        self.cli("verify", code=1)
        self.assertEqual(self.section(), "")

    def test_it_goes_with_an_escalation(self):
        self.quick()
        self.settings["quick.limits"] = {"lines": 1, "files": 1}
        self.assertTrue(self.stop_with_settings()["escalate"])
        self.assertEqual(self.section(), "")

    def test_no_task_file(self):
        self.started("quick", "--dod", "x")
        self.write("calc.py", tp.FIXED)
        self.write("tests/test_value.py", tp.TEST)
        (self.root / self.rel).unlink()
        out = self.quick()
        self.assertFalse((self.root / self.rel).exists())
        self.only(out, "there was no readable task file at the proof")
        self.assertNotIn("to the commit", out)

    def test_a_bug_without_its_file(self):
        """No file is made up, and the real one that comes back is not an edited text."""
        self.started("bug", "--current", "2", "--expected", "1", "--unchanged", "The rest.")
        self.write("tests/test_value.py", tp.TEST)
        self.cli("repro", "--cmd", tp.unit(), "--expect", tp.WRONG)
        self.write("calc.py", tp.FIXED)
        text = self.read(self.rel)
        (self.root / self.rel).unlink()
        out = self.cli("verify")
        self.assertFalse((self.root / self.rel).exists())
        self.only(out, "there was no readable task file at the proof")
        self.assertIn(" Add the test to the commit.", out)
        self.assertEqual(report_in(self.report()), report_in(out))
        self.write(self.rel, text)
        self.assertEqual(report_in(self.report()), report_in(out))

    def test_an_older_file_that_says_more(self):
        """The file comes back from git with a better result than the last proof gave."""
        self.git("checkout", "-qb", "feature")
        self.quick()
        self.assertIn(NONE, self.section())
        self.commit()
        self.write("calc.py", tp.FIXED + "# later\n")
        out = self.quick("--unproven", "only a comment")
        self.git("checkout", "--", self.rel)
        self.assertTrue(self.stop()["block"])
        self.assertIn("\nStatus: done, not proven\n", self.read(self.rel))
        self.assertIn("the task is not proven, because only a comment", self.section())
        self.same(out)

    def test_an_older_file_that_says_confirmed(self):
        self.git("checkout", "-qb", "feature")
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.finish()
        self.cli("checked")
        self.assertIn("confirmed by Test", self.section())
        self.commit()
        self.write("other.py", "x = 1\n")
        out = self.finish()
        self.git("checkout", "--", self.rel)
        self.assertTrue(self.stop()["block"])
        self.assertIn("\nStatus: to check\n", self.read(self.rel))
        self.assertIn("waits for the human", self.section())
        self.assertNotIn("confirmed by", self.section())
        checked = self.read(self.rel).partition("\n## Checked by hand\n\n")[2].partition("\n## ")[0]
        self.assertEqual(checked.strip(), f"(waits for the human: `checked {self.state()['check']['hash']}`)")
        self.same(out)

    def test_a_file_without_records(self):
        """The report is found by the records before it, so without them only the status is corrected."""
        self.git("checkout", "-qb", "feature")
        self.quick("--unproven", "only a comment")
        self.write(self.rel, "# Quick change: Discount\n\nPath: quick\nStatus: done\nFormat: 2\n\n## DoD\n\nvalue() returns 1.\n")
        self.assertTrue(self.stop()["block"])
        self.assertIn("\nStatus: done, not proven\n", self.read(self.rel))
        self.assertEqual(self.section(), "")
        self.same(self.quick())

    def refused(self, older, again):
        """`checked` for this older task file: nothing changes."""
        state = self.state()
        self.write(self.rel, older)
        out = self.cli("checked", code=1)
        self.assertIn("has no result of the last proof", out)
        self.assertIn(f"Run `{again}` again", out)
        self.assertEqual(self.read(self.rel), older)
        self.assertEqual(self.state(), state)

    def test_no_confirmation_of_a_file_without_records(self):
        """The human would confirm a file that does not show the proof, and its report could not be removed later."""
        self.approved(MANUAL)
        approved = self.read(self.rel)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        saved = self.read(self.rel)
        self.finish()
        self.refused(saved, "finish")
        self.same(self.finish())
        self.refused(approved, "finish")
        self.assertIn("no saved test", self.finish(code=1))
        self.save()
        self.brk()
        self.same(self.finish())
        self.same(self.cli("checked"))

    def test_no_confirmation_of_an_older_file_of_a_bug(self):
        self.write("tests/test_old.py", tp.case("old", "self.assertEqual(value(), 2)"))
        self.commit()
        self.started("bug", "--current", "2", "--expected", "1", "--unchanged", "The rest.")
        started = self.read(self.rel)
        self.write("tests/test_value.py", tp.TEST)
        self.cli("repro", "--cmd", tp.unit(), "--expect", tp.WRONG)
        reproduced = self.read(self.rel)
        self.write("calc.py", tp.FIXED)
        self.write("tests/test_old.py", tp.case("old", "self.assertEqual(value(), 1)"))
        self.cli("verify")
        self.assertEqual(self.state()["status"], "to check")          # no command for the old tests, so the human checks them
        for older in (started, reproduced):
            self.refused(older, "verify")
            self.same(self.cli("verify"))
        self.same(self.cli("checked"))

    def test_a_heading_after_the_records_does_not_stop_the_confirmation(self):
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.finish()
        text = self.read(self.rel)
        self.write(self.rel, text.replace("\n## Checked by hand\n", "\n## DoD\n\nThe page works.\n\n## Checked by hand\n"))
        self.cli("checked")
        self.assertEqual(self.state()["status"], "done")

    def test_a_file_that_is_not_of_the_last_proof(self):
        """The records of an earlier proof cannot be confirmed as the last one, and a heading after the records does not keep a
        report that does not hold."""
        self.git("checkout", "-qb", "feature")
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.finish()
        self.cli("checked")
        self.commit()
        self.write("other.py", "x = 1\n")
        self.finish()
        last = self.read(self.rel)
        self.git("checkout", "--", self.rel)
        self.assertTrue(self.stop()["block"])
        wrong = "a file of an earlier proof passes for the last one"
        with self.subTest("the records of an earlier proof"):
            state, older = self.state(), self.read(self.rel)
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = tp.paths.main(["checked"])
            out = err.getvalue()
            self.assertEqual(code, 1, wrong)
            self.assertIn("has no result of the last proof", out)
            self.assertEqual((self.state(), self.read(self.rel)), (state, older))
        for title in ("DoD", "Approval", "After the fix", "Tests", "Proof"):
            with self.subTest(title):
                self.write(self.rel, last)
                self.finish()
                self.write(self.rel, self.read(self.rel).replace("\n## Report\n", f"\n## {title}\n\nMine.\n\n## Report\n"))
                self.write("other.py", f"# {title}\n")
                self.assertTrue(self.stop()["block"])
                self.assertEqual(self.section(), "", wrong)
        self.cli("clear")
        with self.subTest("a second DoD of a quick change"):
            self.quick()
            self.write(self.rel, self.read(self.rel).replace("\n## Report\n", "\n## DoD\n\nMine.\n\n## Report\n"))
            self.write("other.py", "x = 2\n")
            self.assertTrue(self.stop()["block"])
            self.assertEqual(self.section(), "", wrong)

    def test_the_file_of_the_last_proof_with_more_in_it(self):
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.finish()
        text, state = self.read(self.rel), self.state()
        for title in ("DoD", "After the fix", "Tests", "Proof", "Old tests", "Notes"):
            with self.subTest(title):
                tp.paths.save_state(self.root, state)
                self.write(self.rel, text + f"\n## {title}\n\nMine.\n")
                self.cli("checked")
                self.assertIn(f"\n## {title}\n\nMine.\n", self.read(self.rel))
                self.assertIn("confirmed by Test", self.section())
        with self.subTest("line ends of Windows"):
            tp.paths.save_state(self.root, state)
            self.write(self.rel, text.replace("\n", "\r\n"))
            self.cli("checked")
        with self.subTest("proven by 0.9.1"):
            older = json.loads(json.dumps(state))
            del older["check"]["records"]
            tp.paths.save_state(self.root, older)
            self.write(self.rel, text)
            self.cli("checked")

    def test_no_confirmation_of_an_earlier_proof_of_a_bug(self):
        self.write("tests/test_old.py", tp.case("old", "self.assertEqual(value(), 2)"))
        self.git("checkout", "-qb", "feature")
        self.commit()
        self.started("bug", "--current", "2", "--expected", "1", "--unchanged", "The rest.")
        self.write("tests/test_value.py", tp.TEST)
        self.cli("repro", "--cmd", tp.unit(), "--expect", tp.WRONG)
        self.write("calc.py", tp.FIXED)
        self.write("tests/test_old.py", tp.case("old", "self.assertEqual(value(), 1)"))
        self.cli("verify")
        earlier = self.read(self.rel).replace("Status: to check", "Status: verified")
        self.write("other.py", "x = 1\n")
        self.cli("verify")
        self.write(self.rel, earlier)
        self.assertTrue(self.stop()["block"])
        self.refused(self.read(self.rel), "verify")
        self.same(self.cli("verify"))
        self.same(self.cli("checked"))

    def test_a_section_of_the_task_with_this_name_stays(self):
        self.spec()
        text = self.read(self.rel)
        own = "## Report\n\nWhat the page shows.\n\n"
        self.write(self.rel, text.replace("## Unchanged\n", own + "## Unchanged\n"))
        self.assertIn("the heading `## Report` before `## Spec review`", self.cli("spec-check", code=1))
        with mock.patch.object(tp.feature, "heading_problems", return_value=[]):         # approved before this rule
            self.review()
        self.write("tests/test_value.py", tp.TEST)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        for _ in range(2):
            self.finish()
            text = self.read(self.rel)
            self.assertEqual((text.count(own), text.count("\n## Report\n")), (1, 2))
        self.write("calc.py", tp.FIXED + "# later\n")
        self.assertTrue(self.stop()["block"])
        text = self.read(self.rel)
        self.assertEqual((text.count(own), text.count("\n## Report\n")), (1, 1))

    def test_what_follows_the_section_stays(self):
        self.feature()
        self.write(self.rel, self.read(self.rel) + "\n## Notes\n\nMine.\n")
        self.finish()
        self.assertIn("\n## Notes\n\nMine.\n\n## Report\n", self.read(self.rel))
        self.section()

    def test_approve_and_resume_with_it(self):
        self.approved(MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.finish()
        before = tp.feature.spec_hash(self.read(self.rel))
        self.commit()
        self.cli("clear")
        for name in ("log", "times"):                                        # another checkout has none of them
            self.log(name).unlink()
        self.assertIn('"status": "reviewed"', self.cli("resume", self.rel))
        self.cli("approve")
        self.assertEqual(self.section(), "")
        self.assertEqual(tp.feature.spec_hash(self.read(self.rel)), before)
        self.finish()
        self.assertIn("(counted from `resume`: work in another checkout is not in it)", self.report())


def command(name, ms=100, runs=0, task="a", code=0, **more):
    return {"t": 1, "task": task, "command": name, "exit": code, "ms": ms, "runs": runs, **more}


def action(name, task="a", **more):
    return {"t": 1, "event": "module", "action": name, "labels": {"path": "quick", "task": task}, **more}


def turn(ms, result="pass", task="a", **more):
    return {"t": 1, "event": "stop", "result": result, "ms": ms, "labels": {"path": "quick", "task": task} if task else {}, **more}


class TimeTest(Base):
    """Requirement 4: the time of the harness on a task."""

    def times(self):
        path = self.log("times")
        return [json.loads(ln) for ln in path.read_text("utf-8").splitlines()] if path.exists() else []

    def process(self, *args, **kw):
        return subprocess.run([sys.executable, str(tp.HOOKS / "paths.py"), *args], cwd=self.root, capture_output=True, text=True,
                              encoding="utf-8", **kw)

    def test_a_run_of_a_known_length(self):
        self.process("start", "quick", "--title", "x", "--dod", "d.")
        self.write("calc.py", tp.FIXED)
        r = self.process("finish", "--cmd", f'{tp.PY} -c "import time; time.sleep(0.6)"')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.times()), 2, "a record for each command")
        start, finish = self.times()
        self.assertEqual((start["command"], start["exit"], start["runs"], finish["command"], finish["exit"]), ("start", 0, 0, "finish", 0))
        self.assertEqual(start["task"], self.state()["file"])
        self.assertEqual(set(finish), {"t", "task", "command", "exit", "ms", "runs"})
        self.assertGreaterEqual(finish["runs"], 1200)                        # the final and the old version
        self.assertGreater(finish["ms"], finish["runs"])
        self.assertIn("Time of the harness on this task:", r.stdout)
        self.assertIn("the end of this turn is not in it", r.stdout)

    def test_which_commands_and_which_task(self):
        self.cli("status")
        self.cli("route", "--unclear", "no", "--oracle", "yes")
        self.assertEqual(self.times(), [])
        self.started("quick", "--dod", "x", title="one")
        first = self.rel
        self.cli("route", "--unclear", "no", "--oracle", "yes")
        self.cli("start", "quick", "--title", "two", "--dod", "x", code=1)
        self.cli("finish", code=1)
        self.started("quick", "--dod", "x", "--replace", title="two")
        self.cli("clear")
        self.assertEqual([(r["command"], r["exit"], r["task"]) for r in self.times()],
                         [("start", 0, first), ("start", 1, first), ("finish", 1, first), ("start", 0, self.rel), ("clear", 0, self.rel)])
        self.assertEqual({r.get("action") for r in json.loads("[" + ",".join(self.log().read_text("utf-8").splitlines()) + "]")},
                         {"route", "start", "abandon"})                      # no new records in the hook log

    @unittest.skipIf(os.name == "nt", "signals of POSIX")
    def test_an_interrupted_command(self):
        self.started("quick", "--dod", "x")
        self.write("calc.py", tp.FIXED)
        mark = self.base / "started"
        p = subprocess.Popen([sys.executable, str(tp.HOOKS / "paths.py"), "finish", "--cmd",
                              f"{tp.PY} -c \"import time; open(r'{mark}', 'w').close(); time.sleep(60)\""], cwd=self.root,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.kill)
        end = time.monotonic() + 60
        while not mark.exists():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)
        p.send_signal(signal.SIGTERM)
        p.wait(60)
        last = self.times()[-1]
        self.assertEqual((last["command"], last["exit"]), ("finish", 128 + signal.SIGTERM))
        self.assertGreater(last["runs"], 0)

    def test_a_file_that_cannot_be_written(self):
        self.log("times").mkdir(parents=True)
        self.assertIn("Quick change finished", self.quick())
        self.assertIn("runs and own work: not known, because `times.jsonl` does not have the beginning", self.report())

    def test_the_file_is_moved_at_its_limit(self):
        import report
        self.started("quick", "--dod", "x")
        with mock.patch.object(report, "TIMES_MAX", 10):
            self.cli("status")
            self.cli("status")
        self.assertEqual((len(self.log("times.1").read_text().splitlines()), len(self.times())), (1, 1))
        self.assertEqual(len(report.records_of(self.log("times"))), 2)

    def test_sums(self):
        import report
        records = [command("start", 100, task="b"), command("start", 1000), command("test", 500, 400), command("test", 300, 200, code=1),
                   command("start", 50, code=1), command("status", 7, task="b"), command("finish", 2000, 1500), command("finish", 100, code=1),
                   command("finish", 1000, 600), command("report", 40), command("handoff", 40)]
        self.assertEqual(report.command_time(records, "a"), (2700, 2250, "start"))
        self.assertEqual(report.command_time(records, "a", closed=False), (2700, 2330, "start"))
        self.assertIsNone(report.command_time(records, "b"))                 # not finished
        self.assertEqual(report.command_time([{**r, "t": -i} for i, r in enumerate(records)], "a"), (2700, 2250, "start"))
        again = records + [command("start", 10), command("start", 5, code=1), command("verify", 20, 5)]
        self.assertEqual(report.command_time(again, "a"), (5, 30, "start"))
        self.assertIsNone(report.command_time(records[2:], "a"))
        self.assertIsNone(report.command_time(records[:6], "a"))
        resumed = [command("test"), command("resume", 1, code=1), command("resume", 10), command("resume", 10), command("finish", 100, 60)]
        self.assertEqual(report.command_time(resumed, "a"), (60, 60, "resume"))
        damaged = [{"task": "a"}, command("start"), command("test", "x"), command("test", 5, None), command("test", float("nan")),
                   command("test", True), command("test", -1), command(["x"]), command("finish", 100, 900)]
        self.assertEqual(report.command_time(damaged, "a"), (100, 200, "start"))

    def test_ends_of_a_turn(self):
        import report
        log = [action("start", "b"), turn(1, task="b"), action("start"), turn(100), turn(200, "block", None), action("finish"),
               turn(400, "block"), turn(800, "block", None), turn(1600, "pass"), turn(3200, "pass"), turn(6400, "block")]
        self.assertEqual(report.turn_time(log, "a"), (3100, 5, "start"))
        self.assertEqual(report.turn_time(log, "a", closed=False), (12700, 7, "start"))
        for end in ("pass", "escalate", "error-pass"):
            self.assertEqual(report.turn_time([action("start"), action("verify"), turn(1, "block"), turn(2, end), turn(4)], "a"), (3, 2, "start"))
        self.assertEqual(report.turn_time([{**r, "t": -i} for i, r in enumerate(log)], "a"), (3100, 5, "start"))
        self.assertIsNone(report.turn_time(log[3:], "a"))
        self.assertIsNone(report.turn_time(log[:5], "a"))
        self.assertEqual(report.turn_time([action("start"), turn(5), action("start"), turn(7), action("checked")], "a"), (7, 1, "start"))
        other = [action("resume"), action("resume", "b"), turn(1, task=None), action("resume"), turn(2, task=None), action("finish"),
                 action("start", "b"), turn(4, task=None), {"event": "stop", "labels": 5}, turn("x"), {"event": "module", "action": "finish"}]
        self.assertEqual(report.turn_time(other, "a"), (2, 1, "resume"))

    def test_a_resume_that_restored_nothing(self):
        self.approved()
        for name in ("log", "times"):
            self.log(name).unlink()
        self.assertIn("nothing to restore", self.cli("resume", self.rel))
        self.assertIs(self.times()[-1]["restored"], False)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        for out in (self.finish(), self.report()):
            self.assertIn("- runs and own work: not known", out)
            self.assertIn("- ends of a turn: not known", out)

    def test_damaged_records(self):
        """The module leaves out the same records as the core, and a number that is too large raises nothing."""
        import report
        big = 10 ** 400
        good = [command("start", 100), command("finish", 200, 50)]
        self.write_log("times", good[0], *[command("test", 5, t=t) for t in ("x", None, big, -1)], command("test", big), command("test", 5, big), good[1])
        self.write_log("log", action("start"), turn(big), turn(7, t="x"), turn(7), action("finish"))
        self.assertEqual(report.records_of(self.log("times")), stats.read(self.root, name="times", by_time=False))
        self.assertEqual(report.command_time(report.records_of(self.log("times")), "a"), (50, 250, "start"))
        self.assertEqual(report.turn_time(report.records_of(self.log()), "a"), (7, 1, "start"))
        self.assertIn("Quick change finished", self.quick())
        stats.render(stats.collect(self.root))

    def write_log(self, name, *records):
        self.log(name).parent.mkdir(parents=True, exist_ok=True)
        self.log(name).write_text("".join(json.dumps(r) + "\n" for r in records), "utf-8")

    def test_in_the_report(self):
        self.quick()
        task, out = self.rel, self.report()
        self.assertNotIn("the end of this turn", out)
        times = [command("start", 1000, task=task), command("finish", 62_500, 61_000, task=task)]
        log = [action("start", task), action("finish", task), turn(1000, "block", None), turn(500, task=task)]
        self.write_log("times", *times)
        self.write_log("log", *log)
        out = self.report()
        for part in ("`prepare`): 1 min 1 s\n", "own work of `paths.py`: 2.5 s\n", "verifiers: 1.5 s, 2 times\n"):
            self.assertIn(part, out)
        self.write_log("times", *times[1:])
        out = self.report()
        self.assertIn("runs and own work: not known", out)
        self.assertIn("verifiers: 1.5 s", out)
        self.write_log("times", *times)
        self.write_log("log", *log[1:])
        out = self.report()
        self.assertIn("own work of `paths.py`: 2.5 s\n", out)
        self.assertIn("ends of a turn: not known, because the hook log", out)

    def test_inside_the_command_up_to_now(self):
        """Not up to the previous proof: a turn and a command after it count."""
        self.quick()
        task = self.rel
        self.write_log("times", command("start", 1000, task=task), command("finish", 1000, 0, task=task), command("status", 100_000, task=task))
        self.write_log("log", action("start", task), action("finish", task), turn(10, task=task), turn(5000, task=task))
        self.assertIn("verifiers: 0.0 s, 1 time\n", self.report())
        out = self.quick()
        self.assertIn("own work of `paths.py`: 1 min ", out)
        self.assertIn("verifiers: 5.0 s, 2 times; the end of this turn is not in it\n", out)

    def test_the_same_rules_in_the_core(self):
        import report
        for name in ("is_time", "records_of", "bounds", "command_time", "turn_time"):
            self.assertEqual(inspect.getsource(getattr(report, name)), inspect.getsource(getattr(stats, name)))


class SkillTest(unittest.TestCase):
    """Requirement 7: the agent passes the report on."""

    def test_every_path(self):
        for path in ("quick", "bug", "feature"):
            text = " ".join((SKILLS / f"ck-path-{path}" / "SKILL.md").read_text("utf-8").split())
            for part in ("Show the human the report that", "as it is, translated into their language if needed, with all open points",
                         "Write your own remarks apart from it"):
                self.assertIn(part, text, path)


if __name__ == "__main__":
    unittest.main()
