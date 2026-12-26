"""ADR-0026: `module-team` (teams of any field as a part of the common task) and `module-team-it` (the first team).

The scripts run inside the test process on a repo with the copies of the modules as `ck module add` leaves them; the whole
installation with all hooks is checked in `test_together.py`."""

import ast
import contextlib
import importlib.util
import io
import json
import ntpath
import os
import posixpath
import re
import shlex
import unittest
from pathlib import Path
from unittest import mock

import test_proof as tp
import test_report as tr
from helpers import SRC, TempDirMixin, git, make_repo

from ck import modules

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "modules"
SCRIPT = MODULES / "module-team/hooks/team.py"
IT = ("module-team-it",)


def load():
    spec = importlib.util.spec_from_file_location("ck_team", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


team = load() if SCRIPT.is_file() else None


def role(name, files='["texts/**"]', text="Read the text aloud.", head=""):
    return f"---\nname: {name}\ndescription: about {name}\n" + (f"files: {files}\n" if files else "") + f"{head}---\n{text}\n"


def a_team(name, roles, lead="work", **more):
    return json.dumps({"name": name, "description": "d", "roles": roles, "lead": lead, **more})


def source(name, files, requires=("module-team",), commands=()):
    """The files of a module that adds roles and teams."""
    slots = {s: [f"{s}/*"] for s in ("roles", "teams") if any(f.startswith(s + "/") for f in files)}
    files = {**files, **{f"commands/{c}.md": f"---\ndescription: {c}\n---\nStart a task with /ck:work.\n" for c in commands}}
    provides = {"fills": {"module-team": slots}, **({"commands": list(commands)} if commands else {})}
    manifest = {"name": name, "version": "0.1.0", "type": "t", "core": ">=0.0.1 <1.0", "requires": list(requires), "provides": provides}
    return {"ck-module.json": json.dumps(manifest).encode(), **{k: v.encode() for k, v in files.items()}}


EDITORIAL = source("module-press", {
    "roles/writer.md": role("writer", '["texts/**"]', "Say one thing in one sentence."), "roles/editor.md": role("editor", '["texts/final/**"]'),
    "teams/editorial.json": a_team("editorial", ["writer", "editor"], "press")}, commands=["press"])


def put(root, *mods):
    """The copies and the manifest of an installation: names of modules of this repo, or files of others."""
    listed, hooks = {}, []
    for m in mods:
        files = modules.read_dir(MODULES / m) if isinstance(m, str) else m
        mod = modules.validate(files)
        listed[mod.name] = {"version": mod.version}
        hooks += [{"module": mod.name, "event": h["event"], "tools": h.get("tools") or [], "timeoutSec": h["timeoutSec"], "env": [],
                   "run": f".ck-adlc/modules/{mod.name}/{h['run']}", "sha256": modules.sha256(files[h["run"]])} for h in mod.hooks
                  if mod.name == "module-team"]
        for rel, data in files.items():
            p = root / ".ck-adlc/modules" / mod.name / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    (root / ".ck-adlc/manifest.json").write_text(json.dumps({"version": "0", "files": {}, "modules": listed, "hooks": hooks}), encoding="utf-8")


ALL = ("module-gates", "module-paths", "module-team", "module-team-it")


class Base(tr.Base):
    USED = ALL
    FILES = {**tr.Base.FILES, "web/page.tsx": "a\n", "docs/x.txt": "a\n", ".gitignore": tr.Base.FILES[".gitignore"] + "/.ck-adlc/\n"}

    def setUp(self):
        super().setUp()
        self.assertIsNotNone(team, "there is no module-team")
        put(self.root, *self.USED)

    def t(self, *args, code=0):
        """The script of the team, as the agent runs it."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            got = team.main([str(a) for a in args])
        text = out.getvalue() + err.getvalue()
        self.assertEqual(got, code, text)
        return text

    def pre(self, *files, session="s1", root=None):
        root = root or self.root
        return team.pre({"event": "pre-tool", "cwd": str(root), "session_id": session, "paths": [str(root / f) for f in files]}, root)

    def put_in(self, rel, text, session="s1"):
        """A write with a tool, which the hook has to let through."""
        self.assertEqual(self.pre(rel, session=session), {})
        self.write(rel, text)

    def begin(self, roles="backend", *more, task=True):
        if task:
            self.started("quick", "--dod", "value() returns 1.")
        return self.t("start", "--team", "it", "--roles", roles, *more)

    def finished(self, *args):
        return tr.report_in(self.cli("finish", *(args or ("--unproven", "x"))))

    def said(self, out):
        """The lines of the team in the report, without its name."""
        return [ln.removeprefix("- module-team: ") for ln in out.splitlines() if ln.startswith("- module-team: ")]


class ListTest(Base):
    """Requirement 6: the teams and roles of all installed modules, and the files that are wrong."""

    def listed(self):
        got = json.loads(self.t("list", "--json"))
        return got, {w["file"]: w["why"] for w in got["wrong"]}

    def test_two_modules_and_a_role_of_another_one(self):
        put(self.root, *ALL, EDITORIAL, source("module-mix", {"teams/mix.json": a_team("mix", ["writer", "backend"])}))
        left = self.root / ".ck-adlc/modules/module-old"                     # left behind: not in the manifest
        (left / "roles").mkdir(parents=True)
        (left / "ck-module.json").write_bytes(source("module-old", {"roles/old.md": role("old")})["ck-module.json"])
        (left / "roles/old.md").write_text(role("old"), encoding="utf-8")
        got, wrong = self.listed()
        self.assertEqual((wrong, sorted(got["teams"]), got["teams"]["mix"]["roles"]), ({}, ["editorial", "it", "mix"], ["writer", "backend"]))
        self.assertEqual({n: r["module"] for n, r in got["roles"].items() if n in ("writer", "backend", "old")},
                         {"writer": "module-press", "backend": "module-team-it"})
        out = self.t("list")
        for part in ("team it (module-team-it): ", "role writer (module-press): about writer\n  files: texts/**", "agent: ck-gates-reviewer",
                     "roles: writer, editor; lead: press\n", "lead: work; review: review"):
            self.assertIn(part, out)

    def test_each_wrong_file_has_its_reason_and_hides_nothing(self):
        cases = {
            "roles/a.md": (role("a", head="color: red\n"), "unknown field color"), "roles/b.md": (role("other"), "name 'other' has to be the name of the file"),
            "roles/c.md": (role("c", head="agent: ck-nobody\n"), "the agent 'ck-nobody' is not installed"), "roles/d.md": ("text", "it has to start with a header"),
            "roles/e.md": (role("e", text="x\n" * 151), "the limit is 150"), "roles/f.md": (role("f", '["../x"]'), "files: '../x'"),
            "roles/g.md": (role("g", text=""), "neither knowledge nor an agent"), "roles/h.md": (role("h", '["x"'), "a value that cannot be read"),
            "roles/i.md": (role("i").replace("description: about i\n", ""), "description is missing"),
            "teams/a.json": (a_team("a", ["nobody"]), "no such role is installed, or its file is wrong: nobody"),
            "teams/b.json": (a_team("b", ["good"], "nothing"), "lead: the command 'nothing' is not in any installed module"),
            "teams/c.json": (a_team("c", ["good"], review="nothing"), "review: the command 'nothing'"), "teams/d.json": ("{", "it is not JSON"),
            "teams/e.json": (a_team("e", ["good"], more=1), "unknown field more"), "teams/f.json": (a_team("f", []), "a list of different role names"),
            "teams/g.json": (a_team("g", ["good"]).replace(', "lead": "work"', ""), "lead: the command None"),
            "roles/j.md": (role("j", head="agent:\n"), "the agent [] is not installed"), "teams/h.json": (a_team("h", ["good"], ["work"]), "lead: the command ['work']"),
            "teams/i.json": (a_team("i", ["good"], review={}), "review: the command {}")}
        good = {"roles/good.md": "\ufeff" + role("good", None, head="files:\n  - \"a/**\"\n  - b.md\n").replace("\n", "\r\n"),
                "teams/good.json": a_team("good", ["good"])}
        put(self.root, *ALL, source("module-mix", {**{k: v[0] for k, v in cases.items()}, **good}))
        got, wrong = self.listed()
        for f, (_, why) in cases.items():
            with self.subTest(file=f):
                self.assertIn(why, wrong.get(f"module-mix: {f}", ""))
        self.assertEqual(len(wrong), len(cases))
        self.assertEqual((sorted(got["teams"]), got["roles"]["good"]["files"]), (["good", "it"], ["a/**", "b.md"]))
        self.assertIn("Files that do not count:\n- module-mix: ", self.t("list"))

    def test_no_team(self):
        put(self.root, "module-team")
        self.assertIn("ck module new <directory> --for module-team", self.t("list"))

    def test_the_templates_make_a_good_team(self):
        owner = modules.validate(modules.read_dir(MODULES / "module-team"))
        put(self.root, *ALL, modules.new_files("module-legal", owner))
        got, wrong = self.listed()
        self.assertEqual((wrong, got["teams"]["legal"]["roles"]), ({}, ["legal"]))


class TaskTest(Base):
    """Requirement 7: the team is a part of the common task."""

    def route(self, *files, settings=None, path="quick"):
        return team.suggest({"phase": "route", "path": path, "files": list(files), "settings": settings or {}}, self.root)

    def test_the_route_names_the_roles(self):
        got = json.loads(self.cli("route", "--kind", "task", "--unclear", "no", "--oracle", "yes", "--paths", "calc.py,web/page.tsx", "--lines", "3"))
        lines = got["modules"][0]["lines"]
        self.assertEqual(lines[0], "the team it has roles for these files: frontend: 1 (web/page.tsx); backend: 1 (calc.py)")
        self.assertIn(f"`{team.SELF} start --team it --roles frontend,backend`", lines[2])
        for args in ({"files": ["docs/x.txt"]}, {"files": []}, {"files": ["calc.py"], "settings": {"suggest": False}}, {"files": ["calc.py"], "path": "human"}):
            with self.subTest(args=args):
                self.assertEqual(self.route(*args.pop("files"), **args), {})
        self.assertNotIn("modules", json.loads(self.cli("route", "--kind", "task", "--unclear", "no", "--oracle", "yes", "--paths", "docs/x.txt", "--lines", "3")))

    def test_start_and_its_refusals(self):
        def refused(part, *args):
            self.assertIn(part, self.t("start", *args, code=1))
            self.assertFalse(team.state_file(self.root).exists())

        refused("there is no active task", "--team", "it", "--roles", "backend")
        put(self.root, *ALL, source("module-mix", {"roles/loose.md": role("loose", None), "teams/mix.json": a_team("mix", ["loose"])}))
        self.started("quick", "--dod", "x")
        refused("no team 'no'", "--team", "no", "--roles", "backend")
        refused("the team it has no role 'loose'", "--team", "it", "--roles", "loose")
        refused("belongs to the agent ck-gates-reviewer", "--team", "it", "--roles", "reviewer")
        refused("has no files of its own", "--team", "mix", "--roles", "loose")
        refused("pass --roles", "--team", "it", "--roles", ",")
        refused("not in --roles", "--team", "it", "--roles", "backend", "--files", "frontend=x")
        for bad in ("", "/x", "../x", "a/../b", 'a"b', "a$(b)", "a`b`", "~/x", "a\\b"):
            with self.subTest(pattern=bad):
                refused("--files backend: ", "--team", "it", "--roles", "backend", "--files", f"backend={bad}")
        refused("too long", "--team", "it", "--roles", "backend", "--files", "backend=" + ",".join(f"folder{i}/**" for i in range(30)))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.t("start", "--team", "it")
        self.assertIn("- loose: notes/**, x.txt.", self.t("start", "--team", "mix", "--roles", "loose", "--files", "loose=notes/**,x.txt"))
        self.assertEqual(team.current(self.root, team.common_task(self.root))["roles"], {"loose": ["notes/**", "x.txt"]})

    def test_the_report(self):
        self.write("web/old.tsx", "changed before the team\n")
        self.write("web/again.tsx", "changed before the team\n")
        self.started("quick", "--dod", "x")
        self.begin("backend,frontend", task=False)
        self.t("brief", "backend")
        self.put_in("calc.py", tp.FIXED)
        self.commit()
        self.put_in("tests/test_value.py", tp.TEST)
        self.t("brief", "frontend")
        self.put_in("web/again.tsx", "again\n")
        self.write("srv/api/new.go", "x\n")                                  # as from the shell
        self.put_in("docs/x.txt", "b\n")
        out = self.finished()
        want = ["the team it (module-team-it), from ", "role backend: loaded; files changed since the start: 3 (calc.py, srv/api/new.go, tests/test_value.py)",
                "role frontend: loaded; files changed since the start: 1 (web/again.tsx)", "changed files of no chosen role: 1 (docs/x.txt)",
                "role reviewer: belongs to the agent ck-gates-reviewer; ck does not see whether it ran", team.NOT_MEASURED,
                "changed without the hook of the team seeing it, for example through the shell: 1 (srv/api/new.go)"]
        got = self.said(out)
        self.assertEqual((got[0][:len(want[0])], got[1:]), (want[0], want[1:]))
        self.assertNotIn("web/old.tsx", "".join(got))
        self.assertIn("- module-team: changed without the hook", tr.points(out))
        self.assertEqual(self.said(self.finished()), got)                    # a second finish: the same, and once

    def test_a_role_that_was_not_loaded(self):
        self.begin("backend,frontend")
        self.write("web/page.tsx", "b\n")
        got = self.said(self.finished())
        self.assertIn("role backend: not loaded; files changed since the start: none", got)
        self.assertIn("role frontend: not loaded; files changed since the start: 1 (web/page.tsx)", got)

    def test_without_a_team_the_report_says_nothing(self):
        self.started("quick", "--dod", "x")
        self.write("calc.py", tp.FIXED)
        self.assertNotIn("module-team", self.finished())

    def test_a_reopened_task_goes_on(self):
        self.begin()
        self.t("brief", "backend")
        self.put_in("calc.py", tp.FIXED)
        self.finished()
        self.assertEqual(self.pre("calc.py", session="s2"), {})              # not active
        self.write("calc.py", tp.FIXED + "# more\n")
        self.stop()
        self.assertTrue(self.pre("calc.py", session="s2")["block"])          # active again, with its team
        self.assertEqual(self.pre("calc.py"), {})
        self.assertIn("role backend: loaded; files changed since the start: 1 (calc.py)", self.said(self.finished()))

    def test_a_second_start_keeps_what_was_done(self):
        self.begin()
        self.t("brief", "backend")
        self.put_in("calc.py", tp.FIXED)
        self.commit()
        self.begin("backend,frontend", task=False)
        self.assertEqual(self.pre("calc.py"), {})
        self.assertIn("role backend: loaded; files changed since the start: 1 (calc.py)", self.said(self.finished()))

    def test_with_another_task_it_is_off(self):
        self.begin()
        self.started("quick", "--dod", "x", "--replace", title="Another")
        self.assertEqual(self.pre("calc.py"), {})
        self.write("calc.py", tp.FIXED)
        self.assertNotIn("module-team", self.finished())

    def test_the_module_comes_back_during_the_task(self):
        self.begin()
        self.t("brief", "backend")
        self.assertEqual(self.pre("calc.py"), {})
        put(self.root, "module-gates", "module-paths")
        self.assertNotIn("module-team", self.cli("handoff", "--note", "n"))
        put(self.root, *ALL)
        self.assertEqual(self.pre("calc.py"), {})
        self.assertTrue(self.pre("calc.py", session="s2")["block"])

    def test_a_feature_in_another_session_and_on_another_machine(self):
        self.spec()
        self.cli("spec-check")
        self.review()
        self.t("start", "--team", "it", "--roles", "backend,frontend", "--files", "backend=calc.py,src/[id]/**", "frontend=web/**")
        self.cli("handoff", "--note", "n")
        text = self.read(self.rel.replace(".md", ".handoff.md"))
        self.assertIn("## From other modules\n\n- module-team: the team it works on this task: backend, frontend\n", text)
        self.assertTrue(self.pre("calc.py", session="s2")["block"])
        self.t("brief", "backend")
        self.assertEqual(self.pre("calc.py", session="s2"), {})
        command = re.search(r"`python (\S+) (start [^`]+)`", text)
        self.assertEqual(command.group(1), ".ck-adlc/modules/module-team/hooks/team.py")
        self.commit("spec")
        clone = self.base / "clone"
        git(self.base, "clone", "-q", str(self.root), str(clone))
        clone = Path(os.path.realpath(clone))
        put(clone, *ALL)
        os.chdir(clone)
        for args in ((), ("--replace",)):
            with mock.patch.object(self, "root", clone):
                self.cli("resume", self.rel, *args)
                if not args:
                    self.assertEqual(self.pre("calc.py"), {})                # no team here yet
                    self.t(*shlex.split(command.group(2)))
                self.assertTrue(self.pre("calc.py")["block"])
                self.assertEqual(team.load_team(clone)["roles"], {"backend": ["calc.py", "src/[id]/**"], "frontend": ["web/**"]})

    def test_the_longest_command_is_whole_in_the_handoff_file(self):
        self.started("quick", "--dod", "x")
        start = ("--team", "it", "--roles", "backend", "--files")
        room = team.COMMAND_CHARS - len(f'{team.SELF} start {" ".join(start)} "backend="')
        self.t("start", *start, "backend=" + "x" * (room + 1), code=1)
        self.t("start", *start, "backend=" + "x" * room)
        self.cli("handoff", "--note", "n")
        self.assertIn(f'`{team.SELF} start {" ".join(start)} "backend={"x" * room}"`\n', self.read(self.rel.replace(".md", ".handoff.md")))

    def test_a_worktree_has_its_own_team(self):
        self.begin()
        other = self.base / "tree"
        self.git("worktree", "add", "-q", str(other))
        other = Path(os.path.realpath(other))
        put(other, *ALL)
        self.assertEqual(self.pre("calc.py", root=other), {})
        os.chdir(other)
        with mock.patch.object(self, "root", other):
            self.begin("frontend")
            self.assertTrue(self.pre("web/page.tsx")["block"])
            self.assertEqual(self.pre("calc.py"), {})
        self.assertTrue(self.pre("calc.py")["block"])

    def test_end(self):
        self.assertIn("no team", self.t("end"))
        self.begin()
        self.t("end")
        self.put_in("calc.py", tp.FIXED)
        self.assertIn("the team was ended before the end of the task", "".join(self.said(self.finished())))

    def test_a_start_after_an_end_does_not_hide_the_end(self):
        self.begin()
        self.t("end")
        self.put_in("calc.py", tp.FIXED)
        for _ in range(2):
            self.begin(task=False)
        self.assertIn("the team was off for a time", "".join(self.said(self.finished())))

    def test_a_name_in_other_letters_was_seen(self):
        self.begin()
        self.t("brief", "backend")
        self.assertEqual(self.pre("CALC.py"), {})
        self.write("calc.py", tp.FIXED)
        self.assertNotIn("without the hook of the team", self.finished())


class BriefTest(Base):
    """Requirement 8: the knowledge of a role is loaded before it writes."""

    def refused(self, *files, session="s1"):
        got = self.pre(*files, session=session)
        self.assertTrue(got.get("block"), got)
        return got["reason"]

    def test_refusal_before_and_passage_after(self):
        self.begin("backend,frontend")
        reason = self.refused("calc.py")
        self.assertIn(f"calc.py belongs to the role backend, and this session has not read its knowledge yet. Run `{team.SELF} brief backend`", reason)
        self.assertEqual(self.pre("docs/x.txt"), {})
        self.assertIn("The record is loaded by the id", self.t("brief", "backend"))
        self.assertEqual(self.pre("calc.py"), {})
        self.assertEqual(self.pre("CALC.PY"), {})
        self.assertIn("brief frontend", self.refused("web/page.tsx"))
        self.assertIn("brief frontend", self.refused("calc.py", "web/page.tsx"))
        hook = io.StringIO()
        with contextlib.redirect_stdout(hook):
            team.hook(json.dumps({"event": "pre-tool", "root": str(self.root), "cwd": str(self.root / "web"), "paths": ["page.tsx"]}))
        self.assertTrue(json.loads(hook.getvalue())["block"])                # relative to the folder of the tool

    def test_another_session_needs_a_brief_of_its_own(self):
        self.begin()
        self.t("brief", "backend")
        self.assertEqual(self.pre("calc.py", session=""), {})                # an empty session is a session too
        self.refused("calc.py")
        self.t("brief", "backend")
        self.assertEqual(self.pre("calc.py"), {})
        self.assertEqual(self.pre("calc.py", session=""), {})
        self.refused("calc.py", session="s3")

    def test_two_roles_for_one_file(self):
        self.begin("backend,frontend", "--files", "frontend=calc.py")
        self.assertIn("the role backend or frontend", self.refused("calc.py"))
        self.t("brief", "frontend")
        self.assertEqual(self.pre("calc.py"), {})

    def test_the_role_that_is_left_still_asks(self):
        put(self.root, *ALL, EDITORIAL, source("module-mix", {"teams/mix.json": a_team("mix", ["writer", "backend"])}))
        self.started("quick", "--dod", "x")
        self.t("start", "--team", "mix", "--roles", "writer,backend", "--files", "writer=calc.py")
        put(self.root, *ALL)
        reason = self.refused("calc.py")
        self.assertIn("the role backend,", reason)
        self.assertIn("brief backend`", reason)

    def test_what_passes(self):
        self.assertEqual(self.pre("calc.py"), {})
        self.started("quick", "--dod", "x")
        self.assertEqual(self.pre("calc.py"), {})                            # a task without a team
        self.begin(task=False)
        for f in (self.rel, self.rel.replace(".md", ".handoff.md"), "docs/x.txt", ".git/x.py", "../x.py"):
            with self.subTest(file=f):
                self.assertEqual(self.pre(f), {})
        put(self.root, "module-gates", "module-paths", "module-team")        # the role is gone: nothing to read
        self.assertEqual(self.pre("calc.py"), {})
        put(self.root, *ALL)
        self.refused("calc.py")
        self.cli("clear")
        self.assertEqual(self.pre("calc.py"), {})

    def test_a_brief_without_a_task_is_not_recorded(self):
        self.assertIn("Not recorded", self.t("brief", "backend"))
        self.begin()
        self.refused("calc.py")
        self.assertIn("Not recorded", self.t("brief", "frontend"))
        self.assertIn("belongs to the agent ck-gates-reviewer", self.t("brief", "reviewer", code=1))
        self.assertIn("no knowledge for the role 'nobody'", self.t("brief", "nobody", code=1))

    def test_a_damaged_state(self):
        for bad in (b"{", b"\xff", b"[]", b'{"task": "x"}'):
            with self.subTest(bad=bad):
                self.cli("clear")
                self.begin()
                team.state_file(self.root).write_bytes(bad)
                self.assertIn(f"End the team: `{team.SELF} end`", self.refused("docs/x.txt"))
                self.assertEqual(self.pre("../elsewhere.txt"), {})
                self.assertIn("the state of the team cannot be read", team.speak({"phase": "finish"}, self.root)["open"][0])
                self.t("end")
                self.assertEqual(self.pre("calc.py"), {})
                self.begin(task=False)
                self.refused("calc.py")

    def test_a_cut_line_of_the_log(self):
        self.begin()
        self.t("brief", "backend")
        with team.state_file(self.root).with_name("log.jsonl").open("a", encoding="utf-8") as f:
            f.write('{"write": ["ca\n[]\n')
        self.assertEqual(self.pre("calc.py"), {})

    def test_paths(self):
        for root, raw, cwd, m, want in (
                (r"C:\Repo", r"c:\repo\Src\api\a.go", r"C:\Repo", ntpath, "Src/api/a.go"), (r"C:\Repo", r"src\..\a.go", r"C:\Repo\x", ntpath, "x/a.go"),
                (r"C:\Repo", "C:/Repo/src/a.go", r"C:\Repo", ntpath, "src/a.go"), (r"C:\Repo", r"D:\Repo\a.go", r"C:\Repo", ntpath, None),
                (r"C:\Repo", r"C:\Repo2\a.go", r"C:\Repo", ntpath, None), ("/r", "/r/a/..b.go", "/r", posixpath, "a/..b.go"),
                ("/r", "../x.go", "/r", posixpath, None)):
            with self.subTest(raw=raw):
                self.assertEqual(team.relative(root, raw, cwd, m), want)
        for rel, pattern, want in (("src/api/a.go", "src/api/**", True), ("src/apis/a.go", "src/api/**", False), ("a.go", "**/*.go", True),
                                   ("x/y/a.go", "**/*.go", True), ("x/y/a.go", "x/*.go", False), ("x/Dockerfile", "Dockerfile*", True),
                                   ("SRC/A.GO", "src/*.go", True), ("app/[id]/page.ts", "app/[id]/**", True), ("app/i/page.ts", "app/[id]/**", False),
                                   ("my.go/a.ts", "*.go", False), ("a/api/b/c.ts", "**/api/**", True), ("a.md", "?.md", True)):
            with self.subTest(rel=rel, pattern=pattern):
                self.assertEqual(team.matches(rel, [pattern]), want)


class CommandTest(TempDirMixin, unittest.TestCase):
    """Requirement 9: `/ck:team` and its agent."""

    def test_the_steps_are_in_order(self):
        path = MODULES / "module-team/commands/team.md"
        self.assertTrue(path.is_file(), "there is no command /ck:team")
        text = path.read_text("utf-8")
        steps = ("Run the script with `list`", "choose the team", "For a small task take one role and say why", "the roles with the reason for each, the files of each role and the order",
                 "end the turn with the question", "Run the `lead` command", "before the first change: `start --team", "run `brief <role>`", "give the work to the agent `ck-team-executor`, one role after another",
                 "run the `review` command", "End the task as the lead command says")
        places = [text.find(s) for s in steps]
        self.assertNotIn(-1, places, dict(zip(steps, places)))
        self.assertEqual(places, sorted(places))
        self.assertIn("each role works in a context of its own, with the knowledge of this role only", (MODULES / "module-team/agents/team-executor.md").read_text("utf-8"))

    def test_both_modules_in_the_four_tools(self):
        for name in ("module-team", "module-team-it"):
            self.assertTrue((MODULES / name).is_dir(), f"there is no {name}")
            mod = modules.validate(modules.read_dir(MODULES / name))
            self.assertEqual([str(f) for f in modules.audit(mod) if f.severity == "high"], [])
        root = make_repo(self.base, "proj")
        for rel, data in modules.read_dir(MODULES / "module-team").items():
            (root / "module-team" / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / "module-team" / rel).write_bytes(data)
        for args in (("install", "--shared", "--yes", "--adapter", "claude,codex,gemini,copilot"), ("module", "add", "./module-team", "--yes")):
            r = self.ck(root, *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for rel in (".claude/agents/ck-team-executor.md", ".codex/agents/ck-team-executor.toml",
                    ".gemini/agents/ck-team-executor.md", ".github/agents/ck-team-executor.agent.md"):
            self.assertTrue((root / rel).is_file(), rel)
        for rel in (".claude/commands/ck/team.md", ".gemini/commands/ck/team.toml", ".codex/skills/ck-team/SKILL.md", ".github/skills/ck-team/SKILL.md"):
            self.assertIn("Run the script with `list`", (root / rel).read_text("utf-8"), rel)


class FirstTeamTest(Base):
    """Requirement 10: the team `it`, and proof that it is not special."""

    def test_the_team(self):
        roles, teams, wrong = team.catalog(self.root)
        self.assertEqual((wrong, teams["it"]["roles"], teams["it"]["lead"], teams["it"]["review"]),
                         ([], ["frontend", "backend", "devops", "reviewer"], "work", "review"))
        self.assertEqual((roles["reviewer"]["agent"], roles["reviewer"]["text"]), ("ck-gates-reviewer", ""))
        for name in ("frontend", "backend", "devops"):
            text = roles[name]["text"]
            self.assertTrue(text.startswith("The rules of this repo come first"), name)
            for part in ("## Before the change", "## Frequent mistakes", "## Proof", "## Ask the human"):
                self.assertIn(part, text, name)
        self.assertIn("You never deploy, apply or publish anything without the human", roles["devops"]["text"])

    def test_typical_files(self):
        roles = team.catalog(self.root)[0]
        for rel, want in (("src/components/Button.tsx", "frontend"), ("app/styles/main.scss", "frontend"), ("web/index.html", "frontend"), ("src/components/use.ts", "frontend"),
                          ("app/models.py", "backend"), ("src/api/users.ts", "backend"), ("db/migrations/001.sql", "backend"), ("cmd/main.go", "backend"),
                          ("Dockerfile", "devops"), (".github/workflows/ci.yml", "devops"), ("infra/main.tf", "devops"), ("deploy/k8s/app.yaml", "devops"),
                          ("docker-compose.prod.yml", "devops"), ("src/lib/date.ts", ""), ("README.md", ""), ("package.json", "")):
            with self.subTest(rel=rel):
                self.assertEqual([n for n, r in roles.items() if matches_any(rel, r)], [want] if want else [])

    def test_no_code_knows_a_name(self):
        names = {"it", "frontend", "backend", "devops", "reviewer", "editorial", "writer", "editor"}
        found = [f"{p.name}:{node.lineno} {node.value!r}" for folder in (SRC / "ck", MODULES / "module-team") for p in folder.rglob("*.py")
                 for node in ast.walk(ast.parse(p.read_text("utf-8"))) if isinstance(node, ast.Constant) and node.value in names]
        self.assertEqual(found, [])

    def test_another_team_goes_the_same_way(self):
        for name, used in (("next to it", (*ALL, EDITORIAL)), ("without it", ("module-gates", "module-paths", "module-team", EDITORIAL))):
            with self.subTest(name=name):
                put(self.root, *used)
                self.cli("clear")
                self.git("clean", "-qfd")
                got = team.suggest({"path": "quick", "files": ["texts/a.txt"], "settings": {}}, self.root)
                self.assertIn("the team editorial has roles for these files: writer: 1 (texts/a.txt)", got["lines"][0])
                self.assertIn("lead: press", self.t("list"))
                self.started("quick", "--dod", "x", title=name)
                self.t("start", "--team", "editorial", "--roles", "writer,editor")
                self.assertTrue(self.pre("texts/a.txt")["block"])
                self.assertIn("Say one thing in one sentence.", self.t("brief", "writer"))
                self.put_in("texts/a.txt", "x\n")
                said = self.said(self.finished())
                self.assertTrue(said[0].startswith("the team editorial (module-press)"))
                self.assertIn("role writer: loaded; files changed since the start: 1 (texts/a.txt)", said)
                self.assertIn("role editor: not loaded; files changed since the start: none", said)


def matches_any(rel, a_role):
    return bool(a_role["files"]) and team.matches(rel, a_role["files"])


if __name__ == "__main__":
    unittest.main()
