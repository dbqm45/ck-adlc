"""module-gates: the lesson loop (`lessons.py`, `/ck:lessons`, ADR-0017). Log records and commit dates are set by the
tests; the commands run as separate processes, as the agent runs them."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import SRC, TempDirMixin, git, make_repo

from ck import blocks, stats

GATES = Path(__file__).resolve().parents[1] / "modules" / "module-gates"
SCRIPT = GATES / "hooks" / "lessons.py"
KEY = "module-gates:scope:ci/a.yml"
REVIEW_KEY = "module-gates:edge-case:src"
RAW = "raw log text"
SECRET = "AKIA" + "QWERTYUIOPASDFGH"
LESSON = ("--kind", "project", "--what", "CI files are edited in tasks", "--change", "A rule about CI files")


def load(name="lessons"):
    spec = importlib.util.spec_from_file_location(f"gates_{name}", GATES / "hooks" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LessonBase(TempDirMixin, unittest.TestCase):
    """A repo with a main branch and a hook log; no tests."""

    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "proj", {"app.py": "x = 1\n", "AGENTS.md": "# Project\n\nText.\n"})
        git(self.root, "branch", "-M", "main")
        self.log = self.root / ".git/ck-adlc/hooks/log.jsonl"
        self.log.parent.mkdir(parents=True)

    def run_script(self, *args, env=None):
        env = env or dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=str(self.home))
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, env=env, capture_output=True, text=True,
                              encoding="utf-8", stdin=subprocess.DEVNULL)

    def ok(self, *args):
        r = self.run_script(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def refused(self, *args):
        r = self.run_script(*args)
        self.assertEqual((r.returncode, r.stdout), (1, ""), r.stderr)
        return r.stderr

    def mistakes(self, *times, subject="ci/a.yml", kind="scope"):
        """The same block in one new task for each time."""
        with self.log.open("a", encoding="utf-8") as f:
            for t in times:
                for rec in ({"event": "module", "action": "start", "labels": {"task": f"docs/ck/tasks/{t}.md"}},
                            {"event": "pre-tool", "session": "s", "result": "block", "module": "module-gates",
                             "kind": kind, "subjects": [subject], "reason": RAW}):
                    f.write(json.dumps({"t": t, **rec}) + "\n")

    def comments(self, *times):
        with self.log.open("a", encoding="utf-8") as f:
            for t in times:
                f.write(json.dumps({"t": t, "event": "module", "action": "start", "labels": {"task": f"{t}.md"}}) + "\n")
                f.write(json.dumps({"t": t, "event": "module", "module": "module-gates", "action": "review-comment",
                                    "kind": "edge-case", "subjects": ["src"], "note": RAW}) + "\n")

    def commit(self, msg, at):
        env = {**os.environ, "GIT_AUTHOR_DATE": f"@{at} +0000", "GIT_COMMITTER_DATE": f"@{at} +0000"}
        git(self.root, "add", "-A")
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", msg], check=True, env=env)

    def listed(self):
        return json.loads(self.ok("list", "--all", "--json"))

    def new(self):
        return [e["key"] for e in self.listed()["new"]]

    def file(self):
        found = list((self.root / "docs/ck/lessons").glob("*.md"))
        self.assertEqual(len(found), 1)
        return found[0]

    def merged(self, at=3000):
        """A lesson proposed after two mistakes and merged at the given time; returns its slug."""
        self.mistakes(1000, 2000)
        self.ok("propose", KEY, *LESSON)
        self.commit("lesson", at)
        return self.file().stem


class ListTest(LessonBase):
    """Requirement 4."""

    def test_nothing_with_a_missing_or_damaged_log(self):
        self.assertIn("No new repeated mistakes", self.ok("list"))
        self.log.write_bytes(b"\xff\x00 not json\n{\n")
        self.assertEqual(self.listed(), {"new": [], "damaged": [], "decided": []})

    def test_both_sources_most_frequent_first(self):
        self.mistakes(1000, 2000)
        self.comments(3000, 4000, 5000)
        out = self.ok("list")
        self.assertLess(out.index(REVIEW_KEY), out.index(KEY))
        self.assertIn("3 tasks, 1970-01-01 to 1970-01-01; source: review (found in review", out)
        self.assertIn("source: gate (a gate already stops it, so a new rule adds little; the cause may be the harness)", out)
        self.assertNotIn(RAW, out)
        data = json.loads(self.ok("list", "--json"))
        self.assertEqual([(e["key"], e["source"], e["count"]) for e in data["new"]],
                         [(REVIEW_KEY, "review", 3), (KEY, "gate", 2)])
        self.assertNotIn("decided", data)

    def test_all_adds_proposed_and_rejected(self):
        self.mistakes(1000, 2000)
        self.comments(3000, 4000)
        self.ok("propose", KEY, *LESSON)
        self.ok("reject", REVIEW_KEY, "--reason", "by design")
        self.assertIn("No new repeated mistakes", self.ok("list"))
        out = self.ok("list", "--all")
        self.assertIn("proposed, not merged", out)
        self.assertIn("rejected", out)

    def test_old_core_says_to_update(self):
        old = self.base / "old" / "ck"
        old.mkdir(parents=True)
        for name in ("__init__", "secrets", "stats"):
            (old / f"{name}.py").write_text("", encoding="utf-8")
        r = self.run_script("list", env=dict(os.environ, PYTHONPATH=str(old.parent)))
        self.assertEqual(r.returncode, 1)
        self.assertIn("ck update --self", r.stderr)

    def test_core_installed_as_a_tool_is_found_through_ck(self):
        """`python lessons.py` in a system Python that cannot import `ck`: `ck info` says where the package is."""
        scope = load("scope")
        reply = subprocess.CompletedProcess([], 0, json.dumps({"package": str(SRC)}), "")
        hidden = {n: None for n in list(sys.modules) if n == "ck" or n.startswith("ck.")}
        path = [p for p in sys.path if Path(p or ".").resolve() != SRC]
        with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", path), \
                mock.patch.object(scope.shutil, "which", return_value="ck") as which, \
                mock.patch.object(scope.subprocess, "run", return_value=reply):
            for name in hidden:
                del sys.modules[name]
            self.assertTrue(scope.load_core())
            self.assertIn(str(SRC), sys.path)
        with mock.patch.dict(sys.modules, {"ck": None}), mock.patch.object(scope.shutil, "which", return_value=None):
            self.assertFalse(scope.load_core())
            self.assertTrue(which.called)


class ProposeTest(LessonBase):
    """Requirement 5."""

    def test_file_has_the_fields_and_nothing_from_the_log(self):
        self.mistakes(1000, 90000)
        self.comments(3000)
        out = self.ok("propose", KEY, *LESSON)
        text = self.file().read_text(encoding="utf-8")
        self.assertIn(f"Branch: ck/lesson-{self.file().stem}", out)
        for line in (f"- Key: `{KEY}`", "- Kind: project", "- Status: proposed", "- Count: 2", "- First: 1970-01-01",
                     "- Last: 1970-01-02", "- What: CI files are edited in tasks", "- Change: A rule about CI files"):
            self.assertIn(line + "\n", text)
        self.assertNotIn(RAW, text)
        lesson = stats.parse_lesson(text.replace("\n", "\r\n"))          # also after autocrlf
        self.assertEqual((lesson["key"], lesson["count"], lesson["kind"]), (KEY, 2, "project"))

    def test_second_propose_and_unknown_key_are_refused(self):
        self.mistakes(1000, 2000)
        self.ok("propose", KEY, *LESSON)
        self.assertIn("already proposed", self.refused("propose", KEY, *LESSON))
        self.assertIn("not a new repeat", self.refused("propose", "module-gates:scope:nothing", *LESSON))

    def test_every_text_is_checked_in_every_command(self):
        self.mistakes(1000, 2000)
        self.mistakes(3000, 4000, subject=SECRET)
        bad = {"probable secret": f"key {SECRET}", "one line": "a\nb", "one line ": "a\u2028b",
               "block markers": blocks.MD_END, "block markers ": "<!-- hidden", "empty": " "}
        for why, text in bad.items():
            for args in (("propose", KEY, "--kind", "project", "--what", text, "--change", "c"),
                         ("propose", KEY, "--kind", "project", "--what", "w", "--change", text),
                         ("reject", KEY, "--reason", text), ("propose", text, *LESSON), ("reject", text, "--reason", "r")):
                with self.subTest(why=why, args=args):
                    self.assertIn(why.strip(), self.refused(*args))
        for args in (("propose", f"module-gates:scope:{SECRET}", *LESSON),
                     ("reject", f"module-gates:scope:{SECRET}", "--reason", "r")):
            self.assertIn("probable secret", self.refused(*args))
        self.assertFalse((self.root / "docs").exists())
        self.ok("propose", KEY, *LESSON)
        slug, before = self.file().stem, (self.root / "AGENTS.md").read_bytes()
        for why, text in bad.items():
            with self.subTest(why=why, command="rule"):
                self.assertIn(why.strip(), self.refused("rule", slug, "--text", text))
            with self.subTest(why=why, command="pr"):
                self.assertIn(why.strip(), self.refused("pr", slug, "--checked", text))
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), before)
        text = self.file().read_text(encoding="utf-8")                   # a file edited by hand is checked too
        self.file().write_text(text.replace("A rule about CI files", f"key {SECRET}"), encoding="utf-8")
        self.assertIn("probable secret", self.refused("pr", slug))


class DecisionTest(LessonBase):
    """Requirement 6."""

    def info(self):
        r = self.ck(self.root, "info", "--offline", "--json")
        return json.loads(r.stdout).get("lessons")

    def setUp(self):
        super().setUp()
        shutil.copytree(GATES, self.root / "module-gates", ignore=shutil.ignore_patterns("__pycache__"))
        for args in (("install", "--yes", "--adapter", "claude"), ("module", "add", "./module-gates", "--yes")):
            r = self.ck(self.root, *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.commit("module", 500)

    def both(self, new, damaged=0):
        """The same number of new repeats in `list` and in `ck info`."""
        self.assertEqual(len(self.new()), new)
        info = self.info()
        self.assertEqual((info["new"], len(info["damaged"])), (new, damaged))

    def test_info_line(self):
        self.assertNotIn("repeated mistake", self.ck(self.root, "info", "--offline").stdout)
        self.mistakes(1000, 2000)
        self.assertIn("lessons:  1 repeated mistake without a decision (/ck:lessons)",
                      self.ck(self.root, "info", "--offline").stdout)
        self.both(1)

    def test_rejected_never_comes_back_also_on_other_branches(self):
        self.mistakes(1000, 2000)
        git(self.root, "checkout", "-qb", "work")
        self.ok("reject", KEY, "--reason", "not worth it")
        text = self.file().read_text(encoding="utf-8")
        self.assertIn("- Status: rejected\n", text)
        self.assertIn("- Reason: not worth it\n", text)
        self.assertNotIn(RAW, text)
        self.both(0)
        self.commit("reject", 2500)
        git(self.root, "checkout", "-q", "main")
        self.assertFalse((self.root / "docs/ck/lessons").exists())
        self.mistakes(3000, 4000, 5000)
        self.both(0)
        self.assertIn("already rejected", self.refused("reject", KEY, "--reason", "again"))
        self.assertIn("already rejected", self.refused("propose", KEY, *LESSON))

    def test_file_on_main_is_enough_for_the_team(self):
        self.mistakes(1000, 2000)
        git(self.root, "branch", "old")
        self.ok("reject", KEY, "--reason", "not worth it")
        self.commit("reject", 2500)
        (self.root / ".git/ck-adlc/lessons.json").unlink()               # another checkout
        self.both(0)
        git(self.root, "checkout", "-q", "old")                           # a branch from before the merge
        self.both(0)

    def test_pull_request_closed_without_a_merge(self):
        self.mistakes(1000, 2000)
        git(self.root, "checkout", "-qb", "ck/lesson-x")
        self.ok("propose", KEY, *LESSON)
        self.commit("lesson", 2500)
        git(self.root, "checkout", "-q", "main")
        self.mistakes(3000, 4000)
        self.both(0)                                                     # before the merge new repeats do not count
        decided, = self.listed()["decided"]
        self.assertEqual((decided["status"], decided["merged"]), ("proposed", False))
        self.ok("reject", KEY, "--reason", "closed by the human")        # the file is on another branch only
        self.assertIn("- What: CI files are edited in tasks\n", self.file().read_text(encoding="utf-8"))
        self.assertEqual(self.listed()["decided"][0]["status"], "rejected")

    def test_merged_lesson_comes_back_after_two_new_tasks(self):
        self.merged(at=3000)
        self.assertTrue(self.listed()["decided"][0]["merged"])
        self.both(0)
        with self.log.open("a", encoding="utf-8") as f:                   # a task from before the merge is not new
            f.write(json.dumps({"t": 3001, "event": "pre-tool", "session": "s", "result": "block", "kind": "scope",
                                "module": "module-gates", "subjects": ["ci/a.yml"]}) + "\n")
        self.mistakes(4000)
        self.both(0)
        self.mistakes(5000)
        self.both(1)
        self.assertIn("the change did not help", self.ok("list"))
        self.assertTrue(self.listed()["new"][0]["again"])

    def test_updating_a_lesson_that_came_back(self):
        self.merged(at=3000)
        self.mistakes(4000, 90000, 180000)
        self.ok("propose", KEY, "--kind", "project", "--what", "Still edited", "--change", "A stronger rule")
        lesson = stats.parse_lesson(self.file().read_text(encoding="utf-8"))
        self.assertEqual((lesson["what"], lesson["change"], lesson["count"], lesson["last"]),
                         ("Still edited", "A stronger rule", 3, "1970-01-03"))
        self.assertEqual(len(lesson["history"]), 1)
        self.assertIn("2 tasks: CI files are edited in tasks Change: A rule about CI files", lesson["history"][0])
        self.both(0)                                                     # waits for the merge of the update
        self.assertFalse(self.listed()["decided"][0]["merged"])
        self.assertIn("already proposed", self.refused("propose", KEY, *LESSON))
        self.commit("update", 200000)
        self.both(0)                                                     # the date counts from this merge
        self.mistakes(300000, 400000)
        self.both(1)
        self.ok("propose", KEY, *LESSON)
        self.assertEqual(len(stats.parse_lesson(self.file().read_text(encoding="utf-8"))["history"]), 2)

    def test_later_edit_of_a_merged_file_does_not_move_the_date(self):
        self.merged(at=3000)
        self.mistakes(4000, 5000)
        self.file().write_text(self.file().read_text(encoding="utf-8") + "\nNote.\n", encoding="utf-8")
        self.commit("note", 6000)
        self.both(1)

    def test_reject_on_an_existing_file(self):
        self.merged()
        self.ok("reject", KEY, "--reason", "no longer needed")
        text = self.file().read_text(encoding="utf-8")
        for line in ("- Status: rejected", "- Reason: no longer needed", "- Kind: project",
                     "- Change: A rule about CI files"):
            self.assertIn(line + "\n", text)
        self.assertNotIn("proposed", text)
        self.mistakes(4000, 5000)
        self.both(0)

    def test_damaged_decisions_are_not_overwritten(self):
        self.mistakes(1000, 2000)
        store = self.root / ".git/ck-adlc/lessons.json"
        store.write_text("{broken", encoding="utf-8")
        for args in (("propose", KEY, *LESSON), ("reject", KEY, "--reason", "no")):
            with self.subTest(args[0]):
                self.assertIn("is damaged", self.refused(*args))
        self.assertEqual(store.read_text(encoding="utf-8"), "{broken")
        self.assertFalse((self.root / "docs/ck/lessons").exists())

    def test_damaged_file_is_reported_and_hides_nothing(self):
        self.mistakes(1000, 2000)
        self.ok("propose", KEY, *LESSON)
        (self.root / ".git/ck-adlc/lessons.json").unlink()
        good = self.file().read_text(encoding="utf-8")
        for bad in ("", good.replace("- Status: proposed", "- Status: done"),
                    good.replace("- Count", "- Count: 1\n- Count"), good.replace(f"`{KEY}`", "?")):
            with self.subTest(bad[:200]):
                self.file().write_text(bad, encoding="utf-8")
                self.both(1, damaged=1)
        self.assertIn(f"damaged lesson file, decides nothing: docs/ck/lessons/{self.file().name}", self.ok("list"))
        self.assertIn("damaged lesson file", self.ck(self.root, "info", "--offline").stdout)
        self.assertIn("is damaged", self.refused("propose", KEY, *LESSON))
        self.assertEqual(self.file().read_text(encoding="utf-8"), bad)

    def test_damaged_decisions_in_the_git_directory(self):
        self.mistakes(1000, 2000)
        store = self.root / ".git/ck-adlc/lessons.json"
        for bad in ("{", "[]", json.dumps({KEY: {"status": "rejected"}})):
            with self.subTest(bad):
                store.write_text(bad, encoding="utf-8")
                self.both(1, damaged=1)


class RuleTest(LessonBase):
    """Requirement 7."""

    def rule(self, *args, text="Do not edit CI files; describe the change in the report."):
        return self.run_script("rule", *args, "--text", text)

    def agents(self):
        return (self.root / "AGENTS.md").read_bytes()

    def refuses(self, why, slug, **kw):
        before = self.agents() if (self.root / "AGENTS.md").exists() else None
        r = self.rule(slug, **kw)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(why, r.stderr)
        self.assertEqual(self.agents() if (self.root / "AGENTS.md").exists() else None, before)

    def test_block_stays_and_update_keeps_the_section(self):
        slug = self.merged()
        self.assertEqual(self.ck(self.root, "install", "--yes", "--shared", "--adapter", "claude").returncode, 0)
        self.commit("ck", 3500)
        before = self.agents().decode("utf-8")
        a, b = blocks.span(before, blocks.MD_BEGIN, blocks.MD_END)
        self.assertEqual(self.rule(slug, text="First rule.").returncode, 0)
        self.assertEqual(self.rule(slug, text="Second rule.").returncode, 0)
        text = self.agents().decode("utf-8")
        self.assertEqual(text, before + "\n## Lessons\n\n- First rule.\n- Second rule.\n")
        c, d = blocks.span(text, blocks.MD_BEGIN, blocks.MD_END)
        self.assertEqual(text[c:d], before[a:b])
        self.assertEqual(self.ck(self.root, "update").returncode, 0)
        self.assertEqual(self.agents().decode("utf-8"), text)
        self.refuses("already in AGENTS.md", slug, text="First rule.")

    def test_section_in_the_middle_and_line_endings(self):
        add = load().add_rule
        block = f"{blocks.MD_BEGIN}\r\n## Lessons\r\n- ck\r\n{blocks.MD_END}\r\n"
        self.assertEqual(add(f"{block}# P\r\n\r\n## Lessons\r\n\r\n- a\r\n\r\n## Next\r\n", "b", "\r\n"),
                         f"{block}# P\r\n\r\n## Lessons\r\n\r\n- a\r\n- b\r\n\r\n## Next\r\n")
        self.assertEqual(add(f"## Lessons\r\n{block}", "b", "\r\n"), f"## Lessons\r\n\r\n- b\r\n{block}")
        self.assertEqual(add("# P", "b", "\n"), "# P\n\n## Lessons\n\n- b\n")
        self.assertEqual(add("## Lessons\n- a", "b", "\n"), "## Lessons\n- a\n- b\n")

    def test_too_long(self):
        slug = self.merged()
        self.refuses("201 characters, the limit is 200", slug, text="x" * 201)
        self.assertEqual(self.rule(slug, text="x" * 200).returncode, 0)

    def test_over_the_budget_of_lines(self):
        slug = self.merged()
        (self.root / "adlc.config.json").write_text(json.dumps({"context": {"budget": {"rulesLines": 6}}}), encoding="utf-8")
        self.refuses("AGENTS.md would have 7 lines, the budget is 6", slug)

    def test_only_project_lessons(self):
        self.mistakes(1000, 2000)
        self.ok("propose", KEY, "--kind", "harness", "--what", "w", "--change", "c")
        self.refuses("changes the harness", self.file().stem)

    def test_untracked_or_missing_agents_file(self):
        slug = self.merged()
        git(self.root, "rm", "-q", "--cached", "AGENTS.md")
        self.refuses("not in git", slug)
        (self.root / "AGENTS.md").unlink()
        self.refuses("not in git", slug)

    def test_unknown_or_rejected_lesson(self):
        slug = self.merged()
        self.refuses("no lesson file", "nothing")
        self.refuses("invalid lesson name", "../../AGENTS")
        self.ok("reject", KEY, "--reason", "r")
        self.refuses("the lesson is rejected", slug)


class PullRequestTest(LessonBase):
    """Requirements 8 and 9."""

    WARNING = "**Changes protections.**"

    def propose(self, kind="project"):
        self.mistakes(1000, 2000)
        git(self.root, "checkout", "-qb", "ck/lesson-x")
        self.ok("propose", KEY, "--kind", kind, *LESSON[2:])
        return self.file().stem

    def write(self, rel, text="x\n"):
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")

    def body(self, slug):
        title, _, body = self.ok("pr", slug, "--checked", "read by the human").partition("\n\n")
        self.assertLessEqual(len(title), 72)
        return title, body

    def test_text_without_a_warning(self):
        slug = self.propose()
        self.ok("rule", slug, "--text", "Do not edit CI files.")
        title, body = self.body(slug)
        self.assertEqual(title, f"docs: lesson {slug}")
        self.assertTrue(body.startswith("## What happens\n\nCI files are edited in tasks\n"))
        for part in ("2 tasks, 1970-01-01 to 1970-01-01", "## Change\n\nA rule about CI files",
                     "## How it was checked\n\nread by the human"):
            self.assertIn(part, body)
        self.assertNotIn(self.WARNING, body)
        self.assertNotIn(RAW, body)

    def test_guard_change_gives_a_warning_also_with_an_empty_setting(self):
        slug = self.propose()
        self.write("src/ck/guard.py")
        self.write(".github/workflows/ci.yml")
        self.write("src/app.py")
        for settings in (None, []):
            with self.subTest(settings):
                if settings is not None:
                    self.write("adlc.config.json", json.dumps({"gates": {"lessons": {"protections": settings}}}))
                _, body = self.body(slug)
                self.assertTrue(body.startswith(self.WARNING))
                self.assertIn("- `src/ck/guard.py`\n", body)
                self.assertIn("- `.github/workflows/ci.yml`\n", body)
                self.assertNotIn("src/app.py", body)

    def test_committed_pushed_and_deleted_files_count(self):
        self.write("src/ck/guard.py")
        self.commit("guard", 900)
        slug = self.propose()
        (self.root / "src/ck/guard.py").unlink()
        self.commit("change", 2500)
        remote = self.base / "remote.git"
        git(self.base, "init", "-q", "--bare", "-b", "main", str(remote))
        git(self.root, "remote", "add", "origin", str(remote))
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "push", "-q", "-u", "origin", "ck/lesson-x")
        self.assertIn("- `src/ck/guard.py`\n", self.body(slug)[1])

    def test_setting_adds_paths(self):
        slug = self.propose()
        shutil.copytree(GATES, self.root / "module-gates", ignore=shutil.ignore_patterns("__pycache__"))
        for args in (("install", "--yes", "--adapter", "claude"), ("module", "add", "./module-gates", "--yes"),
                     ("config", "set", "gates.lessons.protections", '["deploy/**"]', "--project")):
            self.assertEqual(self.ck(self.root, *args).returncode, 0)
        self.write("deploy/a.sh")
        self.write("src/ck/guard.py")
        body = self.body(slug)[1]
        self.assertIn("- `deploy/a.sh`\n", body)
        self.assertIn("- `src/ck/guard.py`\n", body)

    def test_lesson_that_came_back_shows_the_earlier_change(self):
        slug = self.merged()
        self.mistakes(4000, 5000)
        self.ok("propose", KEY, "--kind", "project", "--what", "Still", "--change", "Stronger")
        self.assertIn("The earlier change did not help:", self.body(slug)[1])

    def test_no_main_branch(self):
        slug = self.propose()
        git(self.root, "branch", "-qD", "main")
        self.assertIn("cannot compare with the main branch", self.refused("pr", slug))

    def test_harness_lesson_outside_ck_adlc(self):
        slug = self.propose("harness")
        self.write("src/ck/modhooks.py")                                 # one of the two files is not enough
        err = self.refused("pr", slug)
        self.assertIn("stage 2", err)
        self.assertIn("nothing was sent", err)
        self.write("modules/module-gates/ck-module.json", "{}\n")
        title, body = self.body(slug)
        self.assertEqual(title, f"fix: lesson {slug}")
        self.assertTrue(body.startswith(self.WARNING))


class CommandTest(TempDirMixin, unittest.TestCase):
    """Requirement 10."""

    def test_installs_in_all_four_tools(self):
        root = make_repo(self.base, "proj")
        shutil.copytree(GATES, root / "module-gates", ignore=shutil.ignore_patterns("__pycache__"))
        for args in (("install", "--yes", "--adapter", "claude,codex,gemini,copilot"),
                     ("module", "add", "./module-gates", "--yes")):
            r = self.ck(root, *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for rel in (".claude/commands/ck/lessons.md", ".codex/skills/ck-lessons/SKILL.md",
                    ".gemini/commands/ck/lessons.toml",
                    ".github/skills/ck-lessons/SKILL.md"):
            with self.subTest(rel):
                self.assertIn("lessons.py propose", (root / rel).read_text("utf-8"))

    def test_the_rules_the_agent_gets(self):
        text = " ".join((GATES / "commands/lessons.md").read_text("utf-8").split())
        confirm = text.index("Ask the human to confirm, and wait for the answer")
        self.assertLess(confirm, text.index("lessons.py propose <key>"))
        self.assertLess(confirm, text.index("git push"))
        self.assertIn("Without a tool for pull requests** give the human the printed title and body", text)
        self.assertIn("Never weaken a gate only to stop its blocks", text)
        self.assertIn("You never merge a lesson", text)
        self.assertIn("only described in the pull request; the human makes it", text)


if __name__ == "__main__":
    unittest.main()
