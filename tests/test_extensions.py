"""ADR-0026: modules that add files to other modules (`slots`, `fills`), and `ck module new`."""

import json
import unittest

from helpers import TempDirMixin, make_repo

from ck import modules

TEMPLATE = "---\nname: {{name}}\n---\nText.\n"


def module(name, requires=(), files=None, **provides):
    """The files of a module; `files` are other files, `provides` its fields."""
    manifest = {"name": name, "version": "0.1.0", "type": "t", "core": ">=0.0.1 <1.0", "requires": list(requires), "provides": provides}
    return {"ck-module.json": json.dumps(manifest).encode(), **{k: v.encode() for k, v in (files or {}).items()}}


SLOTS = {"roles": {"help": "knowledge of a role", "files": "*.md", "template": "templates/role.md"},
         "teams": {"help": "a team", "files": "*.json", "template": "templates/team.json"}}
OWNER_FILES = {"templates/role.md": TEMPLATE, "templates/team.json": "{\"name\": \"{{name}}\"}\n"}


def owner(slots=None):
    return module("module-crew", files=OWNER_FILES, slots=SLOTS if slots is None else slots)


def filler(name="module-crew-it", fills=None, files=None, requires=("module-crew",)):
    return module(name, requires, {"roles/backend.md": "x\n", "roles/devops.md": "x\n"} if files is None else files,
                  fills={"module-crew": {"roles": ["roles/*.md"]}} if fills is None else fills)


class FormatTest(unittest.TestCase):
    """Requirement 4: the two fields and their refusals."""

    def setUp(self):
        self.assertTrue(hasattr(modules, "parse_slots"), "ck does not know the slots of a module")

    def refused(self, files, *parts):
        with self.assertRaises(modules.ModuleError) as e:
            modules.validate(files, "module-crew here")
        for part in ("module-crew here", *parts):
            self.assertIn(part, str(e.exception))

    def test_the_fields(self):
        self.assertEqual(modules.validate(owner()).slots, SLOTS)
        self.assertEqual(modules.validate(filler()).fills, {"module-crew": {"roles": ["roles/backend.md", "roles/devops.md"]}})
        plain = modules.validate(module("module-x"))
        self.assertEqual((plain.slots, plain.fills, modules.links(plain)), ({}, {}, {}))

    def test_wrong_slots(self):
        role = SLOTS["roles"]
        for slots, part in (([], "provides.slots: an object"), ({"Roles": role}, "provides.slots.Roles"), ({"roles": "x"}, "exactly these texts"),
                            ({"roles": {k: v for k, v in role.items() if k != "help"}}, "exactly these texts"),
                            ({"roles": {**role, "more": "x"}}, "exactly these texts"), ({"roles": {**role, "help": " "}}, "exactly these texts"),
                            ({"roles": {**role, "files": "roles/*.md"}}, "the form is *.<extension>"), ({"roles": {**role, "files": "*"}}, "the form is"),
                            ({"roles": {**role, "template": "none.md"}}, "template 'none.md'"),
                            ({"roles": {**role, "template": "templates/team.json"}}, "fits *.md")):
            with self.subTest(slots=slots):
                self.refused(owner(slots) if slots else module("module-crew", slots=slots), part)

    def test_wrong_fills(self):
        for files, part in ((filler(fills=[]), "provides.fills: an object"), (filler(fills={"module-crew": []}), "provides.fills.module-crew"),
                            (filler(fills={"module-crew": {"roles": "roles/*.md"}}), "provides.fills.module-crew.roles: a list"),
                            (filler(fills={"module-crew": {"roles": []}}), "provides.fills.module-crew.roles: a list"),
                            (filler(fills={"module-crew": {"roles": ["roles/*.md", "none/*"]}}), "'none/*' does not match any file"),
                            (filler(requires=()), "add module-crew to requires"),
                            (filler(files={"roles/a.md": "x", "roles/more/A.md": "x"}), "two files are named a.md")):
            with self.subTest(part=part):
                self.refused(files, part)

    def together(self, *mods):
        return modules.collisions([modules.validate(m) for m in mods], {"ck-harness"})

    def test_between_modules(self):
        self.assertEqual(self.together(owner(), filler(), filler("module-crew-pr", files={"roles/writer.md": "x"})), [])
        for mods, parts in (([owner({"teams": SLOTS["teams"]}), filler()], ("module-crew-it", "the slot roles of module-crew", "it has: teams")),
                            ([module("module-crew"), filler()], ("module-crew-it", "it has: none")),
                            ([owner(), filler(files={"roles/a.txt": "x"}, fills={"module-crew": {"roles": ["roles/*"]}})],
                             ("module-crew-it", "roles/a.txt does not fit the slot roles", "*.md")),
                            ([owner(), filler(), filler("module-crew-pr", files={"roles/Backend.md": "x"})],
                             ("module-crew-pr", "roles/Backend.md", "module-crew-it already has a file")),
                            ([filler()], ("module-crew-it requires module module-crew",))):
            with self.subTest(parts=parts):
                errors = self.together(*mods)
                self.assertEqual(len(errors), 1, errors)
                for part in parts:
                    self.assertIn(part, errors[0])


class RepoBase(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.assertTrue(hasattr(modules, "parse_slots"), "ck does not know the slots of a module")
        self.root = make_repo(self.base, "proj")

    def put(self, files, at=None):
        name = json.loads(files["ck-module.json"])["name"]
        for rel, data in files.items():
            p = (at or self.root) / name / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return f"./{name}"

    def run_ck(self, code, *args, root=None):
        r = self.ck(root or self.root, *args)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def install(self, *mods):
        self.run_ck(0, "install", "--yes", "--adapter", "claude")
        for m in mods:
            self.run_ck(0, "module", "add", self.put(m), "--yes")

    def files(self):
        """Everything but git, with the content."""
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*")
                if p.is_file() and ".git" not in p.relative_to(self.root).parts and "backup" not in p.parts}


class CheckTest(RepoBase):
    """Requirement 4: the commands."""

    def test_check_outside_and_inside_a_repo(self):
        self.assertIn("not checked here: module-crew, which is not installed", self.run_ck(0, "module", "check", self.put(filler(), self.base), root=self.base))
        path = self.put(filler())
        out = self.run_ck(0, "module", "check", path)
        for part in ("not checked here: module-crew", "not checked here: the slot roles of module-crew", "adds to module-crew: roles backend, devops"):
            self.assertIn(part, out)
        self.install(owner())
        out = self.run_ck(0, "module", "check", path)
        self.assertNotIn("not checked", out)
        self.put(filler(fills={"module-crew": {"parts": ["roles/*.md"]}}))
        out = self.run_ck(1, "module", "check", path)
        self.assertIn("module-crew-it: fills the slot parts of module-crew, which has no such slot", out)

    def test_check_compares_only_with_what_the_module_requires(self):
        agent = "---\nname: helper\ndescription: Use for a check.\nreason: fresh context\nskills: [ck-other-thing]\n---\nDo it.\n"
        files = module("module-crew-it", ["module-crew"], {"agents/helper.md": agent, "commands/go.md": "---\ndescription: x\n---\nx\n"},
                       agents=["agents/*.md"], commands=["go"])
        path = self.put(files)
        self.assertIn("not checked here: the skill ck-other-thing of an agent", self.run_ck(0, "module", "check", path))
        self.install(owner(), module("module-same", files={"commands/go.md": "---\ndescription: x\n---\nx\n"}, commands=["go"]))
        self.assertIn("uses skill ck-other-thing, provided by neither", self.run_ck(1, "module", "check", path))
        self.put({**files, "agents/helper.md": agent.replace("ck-other-thing", "ck-harness").encode()})
        self.run_ck(0, "module", "check", path)                              # the same command in a module it does not require
        self.run_ck(1, "module", "add", path)
        self.run_ck(0, "module", "check", self.put(owner()))                 # not with the installed copy of itself

    def test_two_modules_and_an_update_that_drops_a_slot(self):
        self.put(filler())
        self.run_ck(0, "install", "--yes", "--adapter", "claude")
        self.assertIn("requires module module-crew", self.run_ck(1, "module", "add", "./module-crew-it"))
        self.run_ck(0, "module", "add", self.put(owner()))
        self.run_ck(0, "module", "add", "./module-crew-it")
        self.run_ck(1, "module", "add", self.put(filler("module-crew-pr", files={"roles/backend.md": "y"})))
        self.run_ck(0, "module", "add", self.put(filler("module-crew-pl", files={"roles/writer.md": "y"})))
        pin = json.loads((self.root / "adlc.lock.json").read_text("utf-8"))
        self.put(owner({"teams": SLOTS["teams"]}))
        before = self.files()
        for args in (("module", "update", "module-crew"), ("module", "update")):
            self.assertIn("module-crew-it: fills the slot roles of module-crew, which has no such slot", self.run_ck(1, *args))
        # the pin that a colleague committed, taken over with `ck update` or `ck install`
        pin["modules"]["module-crew"]["sha256"] = modules.digest(owner({"teams": SLOTS["teams"]}))
        (self.root / "adlc.lock.json").write_text(json.dumps(pin), encoding="utf-8")
        before["adlc.lock.json"] = (self.root / "adlc.lock.json").read_bytes()
        for args in (("update",), ("install", "--yes")):
            self.assertIn("which has no such slot", self.run_ck(1, *args))
        self.assertEqual(self.files(), before)


class NewTest(RepoBase):
    """Requirement 5: what is connected, and a new module."""

    def setUp(self):
        super().setUp()
        self.assertTrue(hasattr(modules, "new_files"), "ck cannot start a new module")

    def test_list_and_check_show_the_links(self):
        self.install(owner(), filler(), module("module-plain"))
        out = self.run_ck(0, "module", "list")
        self.assertIn("adds to module-crew: roles backend, devops\n", out)
        self.assertIn("slot roles (*.md): knowledge of a role\n", out)
        rows = {r["name"]: r for r in json.loads(self.run_ck(0, "module", "list", "--json"))["modules"]}
        self.assertEqual(rows["module-crew"]["slots"], SLOTS)
        self.assertEqual(rows["module-crew-it"]["fills"], {"module-crew": {"roles": ["backend", "devops"]}})
        self.assertEqual(set(rows["module-plain"]), {"name", "version", "scope", "source", "required", "state", "agents"})
        self.assertTrue(out.endswith("module-plain             0.1.0      project  installed\n                         ./module-plain\n"), out)
        got = json.loads(self.run_ck(0, "module", "check", "./module-crew-it", "--json"))
        self.assertEqual(got["fills"], {"module-crew": {"roles": ["backend", "devops"]}})
        self.assertIn("adds to module-crew: roles backend, devops", self.run_ck(0, "module", "check", "./module-crew-it"))

    def test_new_modules_are_valid_and_added_together(self):
        self.install(owner())
        before = self.files()
        self.assertIn("Would create", self.run_ck(0, "module", "new", "modules/module-legal", "--for", "module-crew", "--dry-run"))
        self.assertEqual(self.files(), before)
        for name in ("module-legal", "module-press"):
            out = self.run_ck(0, "module", "new", f"modules/{name}", "--for", "module-crew")
            self.assertIn(f"  ck module check ./modules/{name}\n  ck module add ./modules/{name}\n", out)
        self.assertEqual((self.root / "modules/module-legal/roles/legal.md").read_text("utf-8"), TEMPLATE.replace("{{name}}", "legal"))
        self.assertIn(b'"name": "press"', (self.root / "modules/module-press/teams/press.json").read_bytes())
        (self.root / "module-solo").mkdir()                                  # an empty directory is fine
        for name in ("module-solo", "module-init"):                          # init is a command of the core
            self.run_ck(0, "module", "new", name)
        self.assertEqual({k: v for k, v in self.files().items() if k in before}, before)          # nothing is enabled
        for path in ("modules/module-legal", "modules/module-press", "module-solo", "module-init"):
            self.assertIn("module valid", self.run_ck(0, "module", "check", path))
            self.run_ck(0, "module", "add", path)
        self.assertIn("adds to module-crew: roles press; teams press", self.run_ck(0, "module", "list"))

    def test_refusals_write_nothing(self):
        self.install(owner(), module("module-plain"))
        (self.root / "module-file").write_text("x", encoding="utf-8")
        before = self.files()
        for args, part in ((("module-crew",), "not an empty directory"), (("module-file",), "not an empty directory"), (("../module-x",), "outside the repo"),
                           ((str(self.base / "module-x"),), "outside the repo"), ((".git/module-x",), "belongs to git"),
                           ((".ck-adlc/modules/module-x",), "belongs to git"), ((".Claude/module-x",), "belongs to git"), ((".husky/module-x",), "belongs to git"),
                           (("sub/.codex/module-x",), "belongs to git"), ((".",), "exists"), (("crew",), "in the form module-<name>"),
                           (("module-X",), "in the form module-<name>"), (("module-x", "--for", "module-none"), "module-none is not installed"),
                           (("module-x", "--for", "module-plain"), "module-plain has no slots")):
            with self.subTest(args=args):
                self.assertIn(part, self.run_ck(1, "module", "new", *args))
        self.run_ck(2, "module", "new")
        self.run_ck(2, "module", "list", "--for", "module-crew")
        self.assertEqual(self.files(), before)
        self.assertFalse((self.base / "module-x").exists() or (self.root / ".git/module-x").exists())


if __name__ == "__main__":
    unittest.main()
