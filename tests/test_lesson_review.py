"""module-gates: the review of the rules that came from lessons (ADR-0025), one class per requirement of its specification.
As in test_lessons.py, the tests set the times of log records and commits; here also the `Date` of a lesson, which the script
takes from the clock."""

import contextlib
import datetime as dt
import io
import json
import os
import re
import shutil
import unittest
from unittest import mock

from helpers import SRC, git
from test_gates import GatesBase
from test_lessons import GATES, KEY, LESSON, RAW, REVIEW_KEY, SECRET, LessonBase, load

from ck import fsutil, repo, stats

RULE = "Do not edit CI files; describe the change in the report."
OTHER_KEY = "module-gates:scope:b.py"
WRITERS = ("keep", "retire")


class ReviewBase(LessonBase):
    """A repo with lessons that have a rule; no tests."""

    def setUp(self):
        super().setUp()
        git(self.root, "config", "maintenance.auto", "false")            # after a commit it writes to .git in the background

    def path(self, slug):
        return self.root / "docs/ck/lessons" / f"{slug}.md"

    def text(self, slug):
        return self.path(slug).read_text(encoding="utf-8")

    def lesson(self, slug):
        return stats.parse_lesson(self.text(slug))

    def agents(self, text=None):
        path = self.root / "AGENTS.md"
        if text is not None:
            path.write_bytes(text.encode("utf-8"))
        return path.read_bytes().decode("utf-8")

    def store(self):
        path = self.root / ".git/ck-adlc/lessons.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def dated(self, slug, t):
        """The given time as the date of the lesson and of its `Sent`, in the file and in the git directory: the script takes
        the real one, but tasks and merges are in 1970."""
        date = dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()
        text = re.sub(rf"(?m)^(- (?:Date|Sent): ){stats.LESSON_DATE.pattern}", lambda m: m.group(1) + date, self.text(slug))
        self.path(slug).write_text(text, encoding="utf-8")
        store = self.store()
        for lesson in store.values():
            if lesson["key"] == self.lesson(slug)["key"]:
                lesson.update(date=date, **({"sent": date + lesson["sent"][len(date):]} if lesson.get("sent") else {}))
        (self.root / ".git/ck-adlc/lessons.json").write_text(json.dumps(store), encoding="utf-8")

    def propose(self, key, *args):
        """The slug of the lesson."""
        return re.search(r"lessons/([\w-]+)\.md", self.ok("propose", key, *(args or LESSON))).group(1)

    def ruled(self, rule=RULE, at=3000, subject="ci/a.yml"):
        """A lesson with a rule, dated 2500 and merged at the given time; returns its slug."""
        self.mistakes(1000, 2000, subject=subject)
        slug = self.propose(f"module-gates:scope:{subject}")
        self.ok("rule", slug, "--text", rule)
        self.dated(slug, 2500)
        self.commit("lesson", at)
        return slug

    def commented(self, rule="Handle the empty list."):
        """The same for a reviewer's comment."""
        self.comments(1000, 2000)
        slug = self.propose(REVIEW_KEY)
        self.ok("rule", slug, "--text", rule)
        self.dated(slug, 2500)
        self.commit("lesson", 3000)
        return slug

    def tasks(self, count, start=4000):
        """New tasks without a mistake."""
        with self.log.open("a", encoding="utf-8") as f:
            for t in range(start, start + count):
                f.write(json.dumps({"t": t, "event": "module", "action": "start", "labels": {"task": f"{t}.md"}}) + "\n")

    def decide(self, command, slug, *args, at=None):
        """A decision with a reason; `at`: also its date, and merged right after it."""
        out = self.ok(command, slug, "--reason", "no longer needed", *args)
        if at:
            self.dated(slug, at)
            self.commit(command, at + 1)
        return out

    def review(self, *args):
        return json.loads(self.ok("review", "--json", *args))

    def files(self, *more):
        """The content of every file of the repo and of the decisions in the git directory."""
        found = [p for p in self.root.rglob("*") if p.is_file() and ".git" not in p.relative_to(self.root).parts]
        found += [p for name in (".git/ck-adlc", *more) for p in (self.root / name).rglob("*") if p.is_file()]
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in found}

    def refuses(self, why, *args):
        """Refused, and every file stays as it was."""
        before = self.files()
        r = self.run_script(*args)
        self.assertEqual((r.returncode, r.stdout), (1, ""), f"{args} was not refused: {r.stdout}{r.stderr}")
        self.assertIn(why, r.stderr)
        self.assertEqual(self.files(), before)
        return r.stderr


class LessonRuleTest(ReviewBase):
    """Requirement 1."""

    def test_fields_after_propose_and_rule(self):
        self.mistakes(1000, 2000)
        self.comments(3000, 4000)
        slug, comment = self.propose(KEY), self.propose(REVIEW_KEY)
        self.assertIn("- Source: gate\n", self.text(slug), "the lesson file has no Source")
        self.assertIn("- Source: review-comment\n", self.text(comment))
        self.assertNotRegex(self.text(slug), "- (Rule|Review): ")
        before, store = self.lesson(slug), self.store()
        self.ok("rule", slug, "--text", RULE)
        self.assertIn(f"- Rule: {RULE}\n", self.text(slug))
        self.assertGreater(self.lesson(slug)["date"], before["date"])
        self.assertEqual(self.store(), store)                            # not a decision for other branches
        self.assertEqual([e["source"] for e in self.listed()["decided"]], ["review", "gate"])

    def test_note_added_by_hand_stays(self):
        slug = self.ruled()
        text = self.text(slug).replace("\n- Date", "\n- Owner: team\n- Date") + "\nNote.\n"
        self.path(slug).write_text(text, encoding="utf-8")
        self.commit("note", 3100)
        self.decide("keep", slug, at=5000)
        self.decide("keep", slug)                                        # now with a history
        text = self.text(slug)
        for line in ("Note.", "- Owner: team"):
            self.assertEqual(text.split("\n").count(line), 1, f"{line!r} is lost or doubled in:\n{text}")
        self.assertEqual(len(self.lesson(slug)["history"]), 2)

    def test_second_rule_takes_the_place_of_the_first(self):
        slug = self.ruled("First rule.")
        self.agents(self.agents().replace("- First rule.\n", "- Before.\n- First rule.\n- After.\n"))
        self.assertIn("replaced", self.ok("rule", slug, "--text", "Second rule."))
        self.assertTrue(self.agents().endswith("## Lessons\n\n- Before.\n- Second rule.\n- After.\n"), self.agents())
        self.assertEqual(self.lesson(slug)["rule"], "Second rule.")
        self.refuses("already in AGENTS.md", "rule", slug, "--text", "Second rule.")
        self.refuses("already in AGENTS.md", "rule", slug, "--text", "After.")

    def test_old_line_changed_by_hand(self):
        slug = self.ruled("First rule.")
        self.agents(self.agents().replace("First rule.", "First rule, reworded."))
        out = self.ok("rule", slug, "--text", "Second rule.")
        self.assertTrue(self.agents().endswith("- First rule, reworded.\n- Second rule.\n"), self.agents())
        self.assertIn("not found word for word", out)
        self.assertIn("Lines without a lesson:\n  - First rule, reworded.\n", out)
        self.assertNotIn("  - Second rule.", out)

    def test_after_a_decision(self):
        slug = self.ruled()
        for command, why, at in (("keep", "keep this rule", 5000), ("retire", "remove this rule", 6000)):
            with self.subTest(command):
                self.decide(command, slug)
                self.refuses(why, "rule", slug, "--text", "New.")
                self.dated(slug, at)
                self.commit(command, at + 1)
                self.refuses(why, "rule", slug, "--text", "New.")

    def test_lesson_that_came_back_keeps_its_rule(self):
        for kind in ("project", "harness"):
            with self.subTest(kind):
                subject = f"{kind}.yml"
                slug = self.ruled(f"Rule for {kind}.", subject=subject)
                self.mistakes(4000, 5000, subject=subject)
                self.propose(f"module-gates:scope:{subject}", "--kind", kind, "--what", "Still", "--change", "Stronger")
                self.assertEqual((self.lesson(slug)["kind"], self.lesson(slug).get("rule")), (kind, f"Rule for {kind}."))

    def sent(self, slug, *times, version):
        """Mistakes made with a version of the module."""
        with self.log.open("a", encoding="utf-8") as f:
            for t in times:
                for rec in ({"event": "module", "action": "start", "labels": {"task": f"{t}.md"}},
                            {"event": "pre-tool", "result": "block", "module": "module-gates", "kind": "scope",
                             "subjects": ["ci/a.yml"], "version": version}):
                    f.write(json.dumps({"t": t, **rec}) + "\n")

    def test_sent_lesson_after_a_decision(self):
        version = json.loads((GATES / "ck-module.json").read_text("utf-8"))["version"]
        slug = self.ruled()
        self.mistakes(4000, 5000)
        self.propose(KEY, "--kind", "harness", "--what", "w", "--change", "c")
        self.dated(slug, 5500)
        self.commit("harness lesson", 6000)
        self.ok("sent", slug)
        git(self.root, "checkout", "-q", "--", "docs")                   # Sent is only in the git directory
        self.assertNotIn("- Sent: ", self.text(slug))
        start = self.files()
        for command in WRITERS:
            with self.subTest(command):
                for rel, data in start.items():
                    (self.root / rel).write_bytes(data)
                self.ok(command, slug, "--reason", "r")
                lesson = self.lesson(slug)
                self.assertEqual(lesson.get("sent"), f"{lesson['date']}, {version}, by hand")
                self.assertIn("already sent", self.refused("sent", slug))
                git(self.root, "branch", "-f", "before")                # the commit from before the decision
                self.commit(command, 7000)
                self.sent(slug, 8000, 9000, version=version)
                self.assertEqual(self.new(), [])
                self.sent(slug, 10000, 11000, version="99.0.0")
                entry, = self.listed()["new"]
                self.assertTrue(entry["sent"])
                self.assertNotIn("removed", entry)
                self.assertIn("still repeats after an update", self.ok("list"))
                git(self.root, "reset", "-q", "--hard", "before")

    def test_stale_branch(self):
        git(self.root, "branch", "none")
        slug = self.ruled("First rule.")
        git(self.root, "branch", "old")
        self.ok("rule", slug, "--text", "Second rule.")
        self.dated(slug, 3500)
        self.commit("second", 4000)
        for branch, why in (("none", "is not on this branch"), ("old", "is not the newest version")):
            git(self.root, "checkout", "-q", branch)
            for args in (("rule", slug, "--text", "x"), *((c, slug, "--reason", "r") for c in WRITERS)):
                with self.subTest(branch=branch, args=args):
                    err = self.refuses(why, *args)
                    self.assertIn("first update the branch", err)

    def test_failed_second_write(self):
        slug = self.ruled()
        write, cwd = fsutil.write_bytes, os.getcwd()

        def fail(path, data):
            if path.name == "AGENTS.md":
                raise OSError("disk full")
            write(path, data)

        for args in (("rule", slug, "--text", "New."), ("retire", slug, "--reason", "r")):
            with self.subTest(args[0]):
                before, err = self.files(), io.StringIO()
                os.chdir(self.root)
                try:
                    with mock.patch.object(fsutil, "write_bytes", fail), contextlib.redirect_stderr(err), \
                            contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(load().main(list(args)), 1)
                finally:
                    os.chdir(cwd)
                self.assertIn("disk full", err.getvalue())
                self.assertEqual(self.files(), before)

    def test_file_without_the_new_fields(self):
        slug = self.merged()
        old = re.sub(r"(?m)^- Source: .*\n", "", self.text(slug))
        lesson = stats.parse_lesson(old)
        self.assertEqual({"source", "rule", "review"} & set(lesson), set())
        self.assertEqual((lesson["key"], lesson["count"]), (KEY, 2))
        self.path(slug).write_text(old, encoding="utf-8")
        self.ok("rule", slug, "--text", RULE)
        self.assertEqual(self.lesson(slug).get("rule"), RULE)

    def test_damaged_fields(self):
        self.mistakes(1000, 2000)
        text = self.text(self.propose(KEY))
        text = re.sub(r"(?m)^- Source: .*\n", "", text)
        for good in ("- Source: gate", "- Source: review-comment", f"- Rule: {'x' * 200}", "- Review: kept",
                     "- Review: removed"):
            with self.subTest(good[:30]):
                self.assertIsNotNone(stats.parse_lesson(f"{text}{good}\n"))
        for bad in ("- Source: review", "- Source: Gate", f"- Rule: {'x' * 201}", "- Rule: a\u2028b", "- Rule: a\x0bb",
                    "- Review: yes", "- Review: kept, removed",
                    "- Source: gate\n- Source: gate", "- Rule: a\n- Rule: a", "- Review: kept\n- Review: removed"):
            with self.subTest(bad[:40]):
                self.assertIsNone(stats.parse_lesson(f"{text}{bad}\n"), "a damaged field was accepted")
        saved = self.store()[KEY]
        for more in ({"rule": "a\nb"}, {"rule": 7}, {"rule": " a"}, {"source": ["gate"]}, {"review": True}):
            with self.subTest(more):
                self.assertIsNone(stats.check_lesson({**saved, **more}), "a damaged field was accepted")


class CountTest(ReviewBase):
    """Requirement 2."""

    def rules(self, **kw):
        self.assertTrue(hasattr(stats, "reviews"), "the core does not count the rules that wait for a review")
        return stats.reviews(self.root, **kw)

    def one(self):
        entry, = self.rules(every=True)
        return entry

    def due(self):
        """Keys that are due; the short way of `ck info` and the full one agree."""
        due = [e["key"] for e in self.rules() if e["due"]]
        self.assertEqual(due, [e["key"] for e in self.rules(every=True) if e["due"]])
        return due

    def test_nineteen_and_twenty_tasks(self):
        slug = self.ruled()
        self.tasks(19)
        self.assertEqual(self.due(), [])
        self.assertEqual(self.one()["tasks"], 19)
        self.tasks(1, start=5000)
        self.assertEqual(self.due(), [KEY])
        self.assertEqual(self.one(), {
            "key": KEY, "file": f"docs/ck/lessons/{slug}.md", "rule": RULE, "source": "gate", "since": "1970-01-01",
            "tasks": 20, "count": 0, "last": None, "logFrom": None, "due": True})

    def test_a_task_once_and_a_session_without_a_task(self):
        self.ruled()
        self.tasks(18)
        self.tasks(18)                                                   # started again
        self.assertEqual(self.one()["tasks"], 18)
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": 5000, "session": "s", "event": "module", "action": "abandon"}) + "\n")
            f.write(json.dumps({"t": 5001, "session": "s", "event": "stop", "result": "pass"}) + "\n")
        self.assertEqual(self.one()["tasks"], 19)

    def test_the_later_one_of_the_date_and_the_merge(self):
        slug = self.ruled(at=3000)                                       # dated 2500
        self.tasks(30, start=2600)
        self.tasks(20, start=4000)
        self.assertEqual(self.one()["tasks"], 20)
        self.dated(slug, 4009)
        self.commit("date", 3500)                                        # the clock of the commit is behind
        self.assertEqual(self.one()["tasks"], 10)
        self.assertEqual(self.due(), [])

    def test_mistake_in_one_task_and_in_two(self):
        self.ruled()
        self.tasks(19)
        self.mistakes(90000)
        entry = self.one()
        self.assertEqual((entry["count"], entry["last"], entry["tasks"]), (1, "1970-01-02", 20))
        self.assertEqual(self.due(), [KEY])
        self.mistakes(90001)
        self.assertEqual(self.new(), [KEY])
        self.assertEqual(self.due(), [])
        self.assertEqual(self.one()["count"], 2)

    def test_merged_keep_starts_the_count_again(self):
        slug = self.ruled()
        self.tasks(25)
        self.assertEqual(self.due(), [KEY])
        self.decide("keep", slug, at=6000)
        self.assertEqual(self.one()["tasks"], 0)
        self.assertEqual(self.due(), [])
        self.tasks(20, start=7000)
        self.assertEqual(self.due(), [KEY])

    def test_never_due(self):
        self.tasks(30)
        self.assertEqual(self.rules(every=True), [])
        self.mistakes(1000, 2000)
        slug = self.propose(KEY)
        self.dated(slug, 2500)
        self.commit("without a rule", 3000)
        self.assertEqual(self.rules(every=True), [])
        git(self.root, "checkout", "-qb", "work")
        self.ok("rule", slug, "--text", RULE)
        self.dated(slug, 2600)
        self.commit("not merged", 3100)
        self.assertEqual(self.rules(every=True), [])
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--ff-only", "work")
        self.assertEqual(self.due(), [KEY])
        self.path(slug).write_text(self.text(slug).replace("Status: proposed", "Status: rejected"), encoding="utf-8")
        self.assertEqual(self.rules(every=True), [])

    def test_harness_lesson_with_a_rule(self):
        slug = self.ruled()
        self.path(slug).write_text(self.text(slug).replace("Kind: project", "Kind: harness"), encoding="utf-8")
        self.commit("harness", 3001)
        self.tasks(20)
        self.assertEqual(self.due(), [KEY])

    def test_log_that_starts_later(self):
        self.ruled()
        self.assertIsNone(self.one()["logFrom"])
        self.log.unlink()
        self.tasks(20, start=90000)
        self.assertEqual((self.one()["logFrom"], self.one()["since"]), ("1970-01-02", "1970-01-01"))
        self.assertEqual(self.due(), [KEY])

    def test_no_git_command_for_a_rule_that_cannot_be_due(self):
        self.ruled()
        self.ruled("Another rule.", subject="b.py")
        self.tasks(19)
        self.assertTrue(hasattr(stats, "reviews"), "the core does not count the rules that wait for a review")
        state = stats.lesson_state(self.root)
        new = stats.repeats(self.root, state)["new"]
        with mock.patch.object(repo, "_git", wraps=repo._git) as run:
            self.assertEqual(stats.reviews(self.root, state, new), [])
            self.assertEqual(run.call_count, 0)
            self.assertEqual(len(stats.reviews(self.root, state, new, every=True)), 2)
            self.assertGreater(run.call_count, 0)

    def test_no_main_branch_and_an_impossible_date(self):
        slug = self.ruled()
        self.tasks(20)
        date = self.lesson(slug)["date"]
        self.path(slug).write_text(self.text(slug).replace(date, "1970-02-31T00:00:00+00:00"), encoding="utf-8")
        self.commit("by hand", 3100)
        self.assertEqual(self.due(), [KEY])                              # the merge counts
        self.refuses("impossible date 1970-02-31", "keep", slug, "--reason", "r")
        self.path(slug).write_text(self.text(slug).replace("1970-02-31T00:00:00", "9999-12-31T23:59:59"), encoding="utf-8")
        self.commit("by hand", 3200)
        self.refuses("impossible date 9999-12-31", "retire", slug, "--reason", "r")
        git(self.root, "checkout", "-qb", "work")
        git(self.root, "branch", "-qD", "main")
        self.assertEqual(self.rules(every=True), [])


class InfoTest(ReviewBase):
    """Requirement 3."""

    def setUp(self):
        super().setUp()
        shutil.copytree(GATES, self.root / "module-gates", ignore=shutil.ignore_patterns("__pycache__"))
        for args in (("install", "--yes", "--adapter", "claude"), ("module", "add", "./module-gates", "--yes")):
            r = self.ck(self.root, *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.commit("module", 500)

    def info(self):
        """(the line about lessons or None, `lessons` in --json, exit code, number of warnings)."""
        r, j = self.ck(self.root, "info", "--offline"), self.ck(self.root, "info", "--offline", "--json")
        self.assertEqual(r.returncode, j.returncode)
        data = json.loads(j.stdout)
        return (next((ln for ln in r.stdout.splitlines() if ln.startswith("lessons:")), None), data["lessons"], r.returncode,
                len(data["warnings"]))

    def test_the_line(self):
        self.ruled()
        line, data, code, warnings = self.info()
        self.assertIsNone(line)
        self.assertEqual(data, {"new": 0, "review": 0, "damaged": []}, "ck info does not count the rules to review")
        self.tasks(20)
        self.assertEqual(self.info(), ("lessons:  1 rule to review (/ck:lessons)", {"new": 0, "review": 1, "damaged": []},
                                       code, warnings))
        self.mistakes(5000, 5001, subject="new.py")
        self.assertEqual(self.info()[0], "lessons:  1 repeated mistake without a decision, 1 rule to review (/ck:lessons)")
        self.ruled("Another rule.", subject="b.py")
        self.mistakes(5000, 5001, subject="new2.py")
        self.assertEqual(self.info(), ("lessons:  2 repeated mistakes without a decision, 2 rules to review (/ck:lessons)",
                                       {"new": 2, "review": 2, "damaged": []}, code, warnings))

    def test_only_new_repeats(self):
        self.mistakes(1000, 2000)
        line, data, _, _ = self.info()
        self.assertEqual(line, "lessons:  1 repeated mistake without a decision (/ck:lessons)")
        self.assertEqual(data["review"], 0)


class ReviewTest(ReviewBase):
    """Requirement 4."""

    LIMITS = "come only from this checkout, and ck does not know whether these tasks could make the mistake at all"

    def test_source_gate_with_the_mistake_in_one_task(self):
        slug = self.ruled()
        self.tasks(19)
        self.mistakes(90000)
        out = self.ok("review")
        for part in (f"- {RULE}\n", f"docs/ck/lessons/{slug}.md", "20 tasks since 1970-01-01, the mistake in 1 of them",
                     "the last time on 1970-01-02", "a gate stops this mistake without the rule too", "risks little",
                     self.LIMITS):
            self.assertIn(part, out)
        self.assertNotIn("the log starts", out)
        self.assertNotIn("without a lesson:", out)
        self.assertNotIn("word for word", out)
        self.assertNotIn(RAW, out)

    def test_source_review_comment_and_a_log_that_starts_later(self):
        self.commented()
        self.log.unlink()
        self.tasks(20, start=90000)
        out = self.ok("review")
        self.assertIn("no gate stops it; that it did not appear can mean that the rule works, not that it is not needed", out)
        self.assertIn("the mistake in 0 of them; the log starts only on 1970-01-02", out)
        self.assertNotIn("the last time", out)
        self.assertIn(self.LIMITS, out)

    def test_no_source(self):
        slug = self.ruled()
        self.path(slug).write_text(self.text(slug).replace("- Source: gate\n", ""), encoding="utf-8")
        self.commit("old", 3001)
        self.tasks(20)
        out = self.ok("review")
        self.assertIn("ck does not know whether a gate stops it", out)
        self.assertIn(self.LIMITS, out)

    def test_rule_changed_by_hand_and_lines_without_a_lesson(self):
        slug = self.ruled()
        self.agents(self.agents().replace(RULE, "Changed.") + "Free text.\n\n# Next\n\n- Not a rule.\n")
        self.tasks(20)
        out = self.ok("review")
        self.assertIn("not word for word in AGENTS.md of this branch", out)
        self.assertIn("Lines without a lesson:\n  - Changed.\n  Free text.\n", out)
        self.assertNotIn("Not a rule", out)
        data = self.review()
        self.assertEqual(data["lines"], ["- Changed.", "Free text."])
        entry, = data["rules"]
        self.assertEqual((entry["slug"], entry["inAgents"], entry["due"], entry["tasks"]), (slug, False, True, 20))

    def test_rule_decided_on_this_branch(self):
        slug = self.ruled()
        self.tasks(20)
        git(self.root, "checkout", "-qb", "work")
        clean = self.files()
        for command, done in (("keep", "kept"), ("retire", "removed")):
            with self.subTest(command):
                for rel, data in clean.items():
                    (self.root / rel).write_bytes(data)
                self.decide(command, slug)
                out = self.ok("review")
                self.assertIn(f"already decided on this branch: {done}", out)
                self.assertIn("No rules to review", out)
                self.assertNotIn("word for word", out)
                entry, = self.review()["rules"]
                self.assertEqual((entry["decided"], entry["due"], entry["rule"], entry["tasks"]), (done, False, RULE, 20))
        git(self.root, "stash", "-q")
        git(self.root, "checkout", "-q", "main")
        self.assertTrue(self.review()["rules"][0]["due"])                # another branch, before the merge

    def test_line_of_a_lesson_rejected_after_it_came_back(self):
        self.ruled()
        self.mistakes(4000, 5000)
        self.propose(KEY)
        self.assertEqual(self.review()["lines"], [])
        self.ok("reject", KEY, "--reason", "r")
        data = self.review("--all")
        self.assertEqual((data["rules"], data["lines"]), ([], [f"- {RULE}"]))

    def test_all_and_nothing_due(self):
        self.assertIn("No rules to review", self.ok("review"))
        self.assertEqual(self.review(), {"rules": [], "missing": None, "lines": [], "damaged": []})
        self.ruled()
        self.tasks(5, start=2600)
        self.ruled("Another rule.", at=3100, subject="b.py")
        self.tasks(17)
        self.tasks(1, start=3050)                                        # only after the first merge
        out = self.ok("review")
        self.assertIn("waits for 2 more tasks", out)
        self.assertNotIn(RULE, out)
        self.assertEqual((self.review()["missing"], self.review()["rules"]), (2, []))
        out = self.ok("review", "--all")
        self.assertIn(f"- {RULE}\n", out)
        self.assertIn("- Another rule.\n", out)
        self.assertEqual(sorted((e["key"], e["tasks"], e["due"]) for e in self.review("--all")["rules"]),
                         [(OTHER_KEY, 17, False), (KEY, 18, False)])
        self.tasks(1, start=6000)
        self.assertIn("waits for 1 more task.", self.ok("review"))

    def test_new_repeat_only_with_all(self):
        self.ruled()
        self.tasks(20)
        self.mistakes(5000, 5001)
        self.assertEqual(self.review()["rules"], [])
        self.assertIn("a new repeat", self.ok("review", "--all"))

    def test_no_section_and_no_agents_file(self):
        self.ruled()
        self.tasks(20)
        self.agents("# Project\n")
        for _ in range(2):
            data = self.review()
            self.assertEqual((data["lines"], data["rules"][0]["inAgents"]), ([], False))
            self.assertIn("not word for word", self.ok("review"))
            (self.root / "AGENTS.md").unlink(missing_ok=True)

    def test_damaged_lesson_file_is_named(self):
        slug = self.ruled()
        self.path(slug).write_text("x", encoding="utf-8")
        self.commit("damaged", 3500)
        self.assertIn(f"decides nothing: docs/ck/lessons/{slug}.md", self.ok("review"))


class DecisionTest(ReviewBase):
    """Requirement 5."""

    def test_keep_and_retire(self):
        slug, other = self.ruled(), self.ruled("Another rule.", subject="b.py")
        self.tasks(19)
        self.mistakes(90000)
        git_before, agents = self.files(".git"), self.agents()
        out = self.decide("keep", slug)
        self.assertRegex(out, r"Branch: ck/lesson-review-\d{4}-\d\d-\d\d ")
        self.assertEqual(self.agents(), agents)
        lesson = self.lesson(slug)
        self.assertEqual((lesson["review"], lesson["rule"], lesson["status"]), ("kept", RULE, "proposed"))
        self.assertRegex(lesson["history"][-1], rf'^\d{{4}}-\d\d-\d\d, rule kept: "{re.escape(RULE)}"; '
                         r"20 tasks since 1970-01-01, the mistake in 1 of them, the last time on 1970-01-02 "
                         r"\(in one checkout\)\. Reason: no longer needed$")
        self.decide("retire", other)
        self.assertEqual(self.agents(), agents.replace("- Another rule.\n", ""))
        lesson = self.lesson(other)
        self.assertEqual((lesson["review"], lesson.get("rule"), lesson["status"]), ("removed", None, "proposed"))
        self.assertRegex(lesson["history"][-1],
                         r', rule removed: "Another rule\."; 20 tasks since .* Reason: no longer needed$')
        self.assertEqual({k: v for k, v in self.files(".git").items() if k.startswith(".git/")},
                         {k: v for k, v in git_before.items() if k.startswith(".git/")})

    def test_every_other_byte_stays(self):
        slug = self.ruled()
        clean = self.files()
        for text in ("# P\n\n## Lessons\n\n- a\n- {}\n- b\n\n## Next\nx",
                     "# P\r\n\r\n## Lessons\r\n\r\n- {}\r\n- b\r\n\r\ny\r\n",
                     "\ufeff## Lessons\r\n- a\n  - {}  \r\n\u2028- b\n", "## Lessons\n- a\n- {}"):
            with self.subTest(text):
                for rel, data in clean.items():
                    (self.root / rel).write_bytes(data)
                self.agents(text.replace("{}", RULE))
                self.decide("retire", slug)
                rest = "".join(ln for ln in re.split(r"(?<=\n)", text) if "{}" not in ln)
                self.assertEqual(self.agents(), rest)

    def test_line_changed_by_hand(self):
        slug = self.ruled()
        self.ruled("Another rule.", subject="b.py")
        clean = self.files()
        self.agents(self.agents().replace(RULE, "Reworded."))
        for command in WRITERS:
            err = self.refuses("not word for word in AGENTS.md", command, slug, "--reason", "r")
            self.assertIn("Lines without a lesson:\n  - Reworded.\n", err)
            self.assertNotIn("  - Another rule.", err)
            self.assertIn("--text", err)
            self.assertEqual("--gone" in err, command == "retire")
            self.refuses("no such line", command, slug, "--reason", "r", "--text", "Not there.")
            self.refuses("belongs to another lesson", command, slug, "--reason", "r", "--text", "Another rule.")
        changed = self.files()
        self.decide("keep", slug, "--text", "- Reworded.")
        self.assertEqual(self.lesson(slug)["rule"], "Reworded.")
        self.assertIn('rule kept: "Reworded."', self.lesson(slug)["history"][-1])
        for rel, data in changed.items():
            (self.root / rel).write_bytes(data)
        self.decide("retire", slug, "--text", "Reworded.")
        self.assertNotIn("Reworded", self.agents())
        self.assertIn("- Another rule.\n", self.agents())
        for rel, data in clean.items():
            (self.root / rel).write_bytes(data)
        self.refuses("no other line can be named", "retire", slug, "--reason", "r", "--text", "Another rule.")
        self.agents(self.agents().replace(f"- {RULE}\n", "- Twice.\n- Twice.\n"))
        for command in WRITERS:
            self.refuses("2 times", command, slug, "--reason", "r", "--text", "Twice.")

    def test_too_long_or_unsafe_line(self):
        slug = self.ruled()
        long = "x" * 201
        self.agents(self.agents().replace(RULE, long))
        self.refuses("the limit is 200", "keep", slug, "--reason", "r", "--text", long)
        for args, why in ((("--reason", f"key {SECRET}"), "probable secret"), (("--reason", " "), "empty"),
                          (("--reason", "a\nb"), "one line"), (("--reason", "r", "--text", "<!-- x"), "block markers")):
            for command in WRITERS:
                with self.subTest(command=command, args=args):
                    self.refuses(why, command, slug, *args)

    def test_gone(self):
        slug = self.ruled()
        self.refuses("still in AGENTS.md", "retire", slug, "--reason", "r", "--gone")
        self.agents("# Project\n")
        self.refuses("--gone", "retire", slug, "--reason", "r")
        self.decide("retire", slug, "--gone")
        self.assertEqual(self.agents(), "# Project\n")
        self.assertEqual((self.lesson(slug)["review"], self.lesson(slug).get("rule")), ("removed", None))
        self.assertIn(f'rule removed: "{RULE}"', self.lesson(slug)["history"][-1])

    def test_line_of_an_older_lesson_is_adopted(self):
        slug = self.merged()
        self.agents("# Project\n\n## Lessons\n\n- Old rule.\n")
        for command in WRITERS:
            self.refuses("does not know the rule", command, slug, "--reason", "r")
        self.refuses("does not know the rule", "retire", slug, "--reason", "r", "--text", "Old rule.")
        self.decide("keep", slug, "--text", "Old rule.")
        lesson = self.lesson(slug)
        self.assertEqual((lesson["rule"], lesson["review"]), ("Old rule.", "kept"))
        self.assertRegex(lesson["history"][-1], r'rule kept: "Old rule\."; no numbers\. Reason: ')
        self.assertNotIn("tasks", lesson["history"][-1])

    def test_not_adopted(self):
        slug = self.ruled()
        self.agents(self.agents() + "- Free.\n")
        self.decide("retire", slug, at=5000)
        self.refuses("already removed", "keep", slug, "--reason", "r", "--text", "Free.")
        self.mistakes(1000, 2000, subject="b.py")
        harness = self.propose(OTHER_KEY, "--kind", "harness", "--what", "w", "--change", "c")
        self.dated(harness, 5500)
        self.commit("harness", 6000)
        self.refuses("does not know the rule", "keep", harness, "--reason", "r", "--text", "Free.")

    def test_not_merged_new_repeat_and_second_decision(self):
        self.mistakes(1000, 2000)
        slug = self.propose(KEY)
        self.ok("rule", slug, "--text", RULE)
        for command in WRITERS:
            self.refuses("not on the main branch", command, slug, "--reason", "r")
        self.dated(slug, 2500)
        self.commit("lesson", 3000)
        clean = self.files()
        for first, done in (("keep", "kept"), ("retire", "removed")):
            self.decide(first, slug)
            for command in WRITERS:
                err = self.refuses(f"already decided about the rule ({done})", command, slug, "--reason", "r")
                self.assertIn(f"To undo it: git checkout main -- docs/ck/lessons/{slug}.md", err)
                self.assertEqual("put its line back" in err, first == "retire")
            for rel, data in clean.items():
                (self.root / rel).write_bytes(data)
        self.mistakes(4000, 5000)
        self.refuses("is a new repeat", "keep", slug, "--reason", "r")
        self.decide("retire", slug)

    def test_reject_names_retire(self):
        slug = self.ruled()
        self.refuses(f"lessons.py retire {slug}", "reject", KEY, "--reason", "r")
        self.decide("keep", slug)
        self.refuses(f"lessons.py retire {slug}", "reject", KEY, "--reason", "r")

    def test_agents_file_not_in_git(self):
        slug = self.ruled()
        git(self.root, "rm", "-q", "--cached", "AGENTS.md")
        self.refuses("not in git", "retire", slug, "--reason", "r")


class ReturnTest(ReviewBase):
    """Requirement 6."""

    def test_two_tasks_after_the_merge_of_the_removal(self):
        slug = self.ruled()
        self.decide("retire", slug)
        self.mistakes(4000, 5000)
        self.assertEqual(self.new(), [])                                 # the removal is not merged
        self.dated(slug, 6000)
        self.commit("retire", 6001)
        self.assertEqual(self.new(), [])
        self.mistakes(7000)
        self.assertEqual(self.new(), [])
        self.mistakes(8000)
        entry, = self.listed()["new"]
        self.assertEqual((entry["again"], entry.get("removed")), (True, True))
        out = self.ok("list")
        self.assertIn("repeated after its rule was removed", out)
        self.assertNotIn("did not help", out)
        self.propose(KEY)
        lesson, text = self.lesson(slug), self.text(slug)
        self.assertEqual((lesson.get("review"), lesson.get("rule")), (None, None))
        self.assertIn("Reason: no longer needed", text)
        body = self.ok("pr", slug)
        self.assertIn("What was decided before:\n\n", body)
        self.assertIn("Reason: no longer needed", body)
        self.assertNotIn("did not help", body)
        self.ok("rule", slug, "--text", RULE)
        self.assertEqual(self.agents().count(f"- {RULE}\n"), 1)
        self.assertEqual(self.lesson(slug)["rule"], RULE)

    def test_other_lessons_that_come_back(self):
        for decision, heading in ((None, "The earlier change did not help:"), ("keep", "What was decided before:")):
            with self.subTest(decision):
                subject = f"{decision}.py"
                slug = self.ruled(f"Rule {decision}.", subject=subject)
                if decision:
                    self.decide(decision, slug, at=3500)
                self.mistakes(4000, 5000, subject=subject)
                key = f"module-gates:scope:{subject}"
                entry, = (e for e in self.listed()["new"] if e["key"] == key)
                self.assertNotIn("removed", entry)
                self.assertIn("the change did not help", self.ok("list"))
                self.propose(key)
                self.assertNotIn("- Review: ", self.text(slug))
                self.assertIn(f"{heading}\n\n", self.ok("pr", slug))


class ReviewPullRequestTest(ReviewBase):
    """Requirement 7."""

    def test_all_decisions_in_one_text(self):
        slug, other, third = self.ruled(), self.ruled("Another rule.", subject="b.py"), self.ruled("Third.", subject="c.py")
        git(self.root, "checkout", "-qb", "ck/lesson-review-x")
        self.assertIn("no decision about a rule", self.refused("pr", "--review"))
        self.decide("keep", slug)
        self.commit("keep", 4000)
        self.ok("retire", other, "--reason", "a linter does it")
        title, _, body = self.ok("pr", "--review", "--checked", "read by the human").partition("\n\n")
        self.assertEqual(title, "docs: review of lesson rules")
        self.assertTrue(body.startswith("## What was decided\n"), body)
        self.assertIn(f"- `{slug}`: {self.lesson(slug)['history'][-1]}\n", body)
        self.assertIn(f"- `{other}`: {self.lesson(other)['history'][-1]}\n", body)
        self.assertIn("a linter does it", body)
        self.assertNotIn(third, body)
        self.assertIn("## How it was checked\n\nread by the human\n", body)
        self.assertIn("A human reviews and merges it.", body)
        (self.root / "src/ck").mkdir(parents=True)
        (self.root / "src/ck/guard.py").write_text("x\n", encoding="utf-8")
        body = self.ok("pr", "--review").partition("\n\n")[2]
        self.assertTrue(body.startswith("**Changes protections.**"), body)
        self.assertIn("- `src/ck/guard.py`\n", body)

    def test_merged_decision_does_not_count(self):
        slug, other = self.ruled(), self.ruled("Another rule.", subject="b.py")
        self.decide("retire", slug, at=4000)
        self.assertIn("no decision about a rule", self.refused("pr", "--review"))
        self.decide("retire", other)
        body = self.ok("pr", "--review")
        self.assertIn(other, body)
        self.assertNotIn(slug, body)

    def test_refusals(self):
        slug = self.ruled()
        self.assertIn(f"# Lesson: {slug}", self.text(slug))
        self.assertIn(f"docs: lesson {slug}\n", self.ok("pr", slug))
        self.decide("keep", slug)
        self.assertIn("lessons.py pr --review", self.refused("pr", slug))
        self.assertIn("without the name of a lesson", self.refused("pr", slug, "--review"))
        self.assertEqual(self.run_script("pr").returncode, 2)
        git(self.root, "checkout", "-qb", "work")
        git(self.root, "branch", "-qD", "main")
        self.assertIn("cannot compare with the main branch", self.refused("pr", "--review"))


class BudgetTest(ReviewBase):
    """Requirement 8."""

    def test_full_budget(self):
        slug = self.ruled("First rule.")
        lines = len(self.agents().splitlines())
        for limit in (lines, 3):                                         # full, and already over the limit
            (self.root / "adlc.config.json").write_text(json.dumps({"context": {"budget": {"rulesLines": limit}}}),
                                                        encoding="utf-8")
            self.assertIn("replaced", self.ok("rule", slug, "--text", f"Rule for {limit}."), "a replacement was refused")
            self.assertEqual(len(self.agents().splitlines()), lines)
        self.agents(self.agents().replace("Rule for 3.", "By hand."))
        err = self.refuses(f"AGENTS.md would have {lines + 1} lines, the budget is 3 (context.budget.rulesLines); a human "
                           "removes or shortens something first", "rule", slug, "--text", "New.")
        self.assertIn("lessons.py review --all", err)


class MergeGateTest(GatesBase):
    """Requirement 9."""

    def setUp(self):
        super().setUp()
        git(self.root, "checkout", "-q", self.main)
        git(self.root, "branch", "-M", "main")
        self.ok("config", "set", "gates.merge.agent", "ff-only", "--project")
        remote = self.base / "remote.git"
        git(self.base, "init", "-q", "--bare", "-b", "main", str(remote))
        git(self.root, "remote", "add", "origin", str(remote))
        git(self.root, "push", "-q", "-u", "origin", "main")

    def test_chain_with_a_command_that_writes_a_lesson(self):
        chain = "&& git commit -am x && git push origin main"
        for command in ("rule x --text y", "keep x --reason y", "retire x --reason y"):
            script = f"python .ck-adlc/modules/module-gates/hooks/lessons.py {command}"
            with self.subTest(command):
                code, err = self.pre("Bash", {"command": f"{script} {chain}"})
                self.assertEqual(code, 2, f"the merge gate does not know: {command}")
                self.assertIn("a human merges lessons", err)
                self.assertEqual(self.pre("Bash", {"command": script}), (0, ""))
        code, err = self.pre("Bash", {"command": f"python .ck-adlc/x/lessons.py review --all {chain}"})
        self.assertEqual(code, 0, err)

    def test_api_write_to_the_branch_of_a_review(self):
        write = "gh api -X PUT repos/o/r/contents/docs/ck/lessons/x.md -f message=m -f content=eA=="
        code, err = self.pre("Bash", {"command": f"{write} -f branch=ck/lesson-review-2026-12-25"})
        self.assertEqual(code, 0, err)
        self.assertEqual(self.pre("Bash", {"command": write})[0], 2)


class CommandTest(unittest.TestCase):
    """Requirement 10."""

    def test_the_agent_asks_and_the_human_decides(self):
        text = " ".join((GATES / "commands/lessons.md").read_text("utf-8").split())
        self.assertIn("## Review of the rules", text, "the command has no part about the review of the rules")
        part = text[text.index("## Review of the rules"):text.index("## Send a harness lesson")]
        order = ["After the new repeats", "lessons.py review", "one rule at a time", "Show the human the facts",
                 "whether a test or a linter could take its place", "your recommendation", "Ask: keep or remove?",
                 "No clear answer means no change", "ck/lesson-review-<date>", "lessons.py keep <slug>",
                 "lessons.py retire <slug>", "lessons.py pr --review", "a human reviews and merges it"]
        for step in order:
            self.assertIn(step, part)
        self.assertEqual(sorted(order, key=part.index), order)
        self.assertIn("All decisions go on one branch", part)
        self.assertIn("one pull request for all decisions", part)
        self.assertIn("You never merge", part)

    def test_every_command_is_in_the_readme(self):
        usage = io.StringIO()
        with contextlib.redirect_stdout(usage), self.assertRaises(SystemExit):
            load().main(["--help"])
        commands = re.search(r"\{([\w,]+)\}", usage.getvalue()).group(1).split(",")
        self.assertIn("retire", commands)
        readme = (GATES / "README.md").read_text("utf-8")
        table = readme[readme.index("| Command (`python"):].split("\n\n")[0]
        for command in commands:
            with self.subTest(command):
                self.assertRegex(table, rf"`{command}[ `]")


class OldCoreTest(ReviewBase):
    """Requirement 11."""

    def setUp(self):
        super().setUp()
        self.old = self.base / "old"
        shutil.copytree(SRC / "ck", self.old / "ck", ignore=shutil.ignore_patterns("__pycache__"))
        path = self.old / "ck/stats.py"
        path.write_text(path.read_text("utf-8").replace("def reviews(", "def _other("), encoding="utf-8")
        installed = self.root / ".ck-adlc/modules/module-gates"           # `send` reads the settings of the module
        installed.mkdir(parents=True)
        for name in ("ck-module.json", "config.schema.json"):
            shutil.copy(GATES / name, installed / name)

    def run_old(self, *args):
        return self.run_script(*args, env=self.environ(PYTHONPATH=str(self.old)))

    def test_commands_that_write_a_lesson(self):
        slug = self.ruled()
        self.mistakes(1000, 2000, subject="b.py")
        harness = self.propose(OTHER_KEY, "--kind", "harness", "--what", "w", "--change", "c")
        self.mistakes(1000, 2000, subject="c.py")
        before = self.files()
        for args in (("propose", "module-gates:scope:c.py", *LESSON), ("reject", "module-gates:scope:c.py", "--reason", "r"),
                     ("rule", slug, "--text", "New."), ("keep", slug, "--reason", "r"), ("retire", slug, "--reason", "r"),
                     ("sent", harness), ("review",), ("pr", "--review")):
            with self.subTest(args[0]):
                r = self.run_old(*args)
                self.assertEqual((r.returncode, r.stdout), (1, ""), f"{args[0]} works with a core without reviews")
                self.assertIn("ck update --self", r.stderr)
                self.assertEqual(self.files(), before)

    def test_the_other_commands_work(self):
        slug = self.ruled()
        self.mistakes(1000, 2000, subject="b.py")
        harness = self.propose(OTHER_KEY, "--kind", "harness", "--what", "w", "--change", "c")
        for args in (("list", "--all"), ("pr", slug),
                     ("send", harness, "--what", "The gate refuses a write", "--change", "Say how to allow it")):
            with self.subTest(args[0]):
                r = self.run_old(*args)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
        received = load("received")
        lesson = received.make({"gate": "module-gates:scope", "source": "gate", "tasks": 2, "what": "w", "change": "c",
                                "versions": "ck 0.11.0, module-gates 0.7.0", "status": "open"})
        name = received.name_of(lesson)
        for rel, text in (("src/ck/modhooks.py", ""), ("modules/module-gates/ck-module.json", "{}"),
                          (received.path_of(name), received.render(lesson))):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text, encoding="utf-8")
        for args in (("received",), ("resolve", name, "--result", "done")):
            with self.subTest(args[0]):
                r = self.run_old(*args)
                self.assertEqual((r.returncode, r.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
