"""`ck init`: facts about the repo (read only) and the project section in AGENTS.md."""

import json
import unittest

from helpers import TempDirMixin, git, leftovers, make_repo, status

from ck import blocks, facts

AWS_KEY = "AKIA" + "Z7Q2LMNO3PQR4STU"          # joined so that the repo's secret scan does not catch it

NODE = {"package.json": json.dumps({"scripts": {"test": "vitest run", "lint": "eslint .", "build": "vite build",
                                                "typecheck": "tsc --noEmit"}, "workspaces": ["packages/*"]}),
        "pnpm-lock.yaml": "lockfileVersion: 9\n", ".github/workflows/ci.yml": "on: push\n",
        "src/app.ts": "export {}\n", "packages/ui/index.ts": "export {}\n", ".editorconfig": "root = true\n"}


class FactsTest(TempDirMixin, unittest.TestCase):
    def test_node_monorepo(self):
        root = make_repo(self.base, "node", NODE)
        f = facts.collect(root)
        self.assertEqual(f["stack"], ["Node"])
        self.assertEqual({k: v["command"] for k, v in f["commands"].items()},
                         {"test": "pnpm test", "lint": "pnpm run lint", "typecheck": "pnpm run typecheck",
                          "build": "pnpm run build"})
        self.assertEqual(f["missingCommands"], [])
        self.assertEqual((f["lockfiles"], f["ci"]), (["pnpm-lock.yaml"], [".github/workflows/ci.yml"]))
        self.assertIn(".editorconfig", f["styleConfigs"])
        self.assertEqual(f["structure"]["workspaces"], ["npm/yarn workspaces"])
        self.assertEqual(set(f["structure"]["topDirs"]), {"src", "packages"})
        self.assertIsNone(f["projectSection"])

    def test_python_without_package_tests_and_placeholder_node_test(self):
        root = make_repo(self.base, "py", {"pyproject.toml": "[project]\nname = 'x'\n", "tests/test_a.py": "",
                                           "package.json": json.dumps({"scripts": {
                                               "test": "echo \"Error: no test specified\" && exit 1"}})})
        f = facts.collect(root)
        self.assertEqual(f["stack"], ["Node", "Python"])
        self.assertEqual(f["commands"]["test"], {"command": "python -m unittest discover -s tests",
                                                 "source": "pyproject.toml"})
        self.assertIn("lint", f["missingCommands"])

    def test_commit_style(self):
        root = make_repo(self.base, "c")
        for i, subject in enumerate(("feat: a", "fix(x): b", "docs: c", "chore!: d")):
            (root / f"f{i}").write_text("x", encoding="utf-8")
            git(root, "add", "-A")
            git(root, "commit", "-qm", subject)
        c = facts.collect(root)["commits"]
        self.assertEqual((c["sampled"], c["conventional"], c["style"]), (5, 4, "Conventional Commits"))
        self.assertEqual(c["examples"][0], "chore!: d")

    def test_collect_writes_nothing(self):
        root = make_repo(self.base, "ro", NODE)
        facts.collect(root)
        self.assertEqual(leftovers(root), "")


class SectionTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "proj", {"AGENTS.md": "# Team rules\n\nOwn text.\n"})
        self.section = self.base / "section.md"

    def write(self, text, *args):
        self.section.write_text(text, encoding="utf-8")
        return self.ck(self.root, "init", "--section", str(self.section), *args)

    def test_dry_run_then_write_then_update_shows_diff(self):
        r = self.write("## Project\n\nApplication.\n", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("+## Project", r.stdout)
        self.assertEqual(status(self.root), "")
        r = self.write("## Project\n\nApplication.\n")
        self.assertIn("commit it with the team", r.stdout)
        text = (self.root / "AGENTS.md").read_text("utf-8")
        self.assertTrue(text.startswith("# Team rules\n\nOwn text.\n"))
        self.assertEqual(blocks.body(text, facts.PROJECT_BEGIN, facts.PROJECT_END), "## Project\n\nApplication.")
        self.assertIn("unchanged", self.write("## Project\n\nApplication.\n").stdout)
        r = self.write("## Project\n\nWeb application.\n", "--json")
        data = json.loads(r.stdout)
        self.assertTrue(data["changed"])
        self.assertIn("-Application.\n+Web application.", data["diff"])
        self.assertEqual(facts.collect(self.root)["projectSection"], "## Project\n\nWeb application.")

    def test_rejects_secret_markers_and_long_section(self):
        for text, msg in ((f"key {AWS_KEY}\n", "secret"), (facts.PROJECT_END + "\n", "markers"),
                          ("x\n" * (facts.SECTION_MAX_LINES + 1), "limit"), ("\n", "empty")):
            with self.subTest(msg=msg):
                r = self.write(text)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(msg, r.stderr)
                self.assertEqual(status(self.root), "")

    def test_section_survives_uninstall_and_coexists_with_harness_block(self):
        self.assertEqual(self.ck(self.root, "install", "--yes", "--shared", "--adapter", "claude").returncode, 0)
        self.write("## Project\n\nApplication.\n")
        text = (self.root / "AGENTS.md").read_text("utf-8")
        self.assertIn(blocks.MD_BEGIN, text)
        self.assertEqual(self.ck(self.root, "info").returncode, 0)
        self.assertEqual(self.ck(self.root, "uninstall").returncode, 0)
        text = (self.root / "AGENTS.md").read_text("utf-8")
        self.assertNotIn(blocks.MD_BEGIN, text)
        self.assertIn(facts.PROJECT_BEGIN, text)

    def test_facts_cli(self):
        r = self.ck(self.root, "init", "--facts")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("project section in AGENTS.md: missing", r.stdout)
        self.assertIn("AGENTS.md", json.loads(self.ck(self.root, "init", "--json").stdout)["instructions"])


if __name__ == "__main__":
    unittest.main()
