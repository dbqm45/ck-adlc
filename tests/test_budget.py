"""Budżet warstwy zawsze ładowanej (plan działania 1.3–1.5): znaki listy skilli per narzędzie, odmowa
`module add`, `invocation: path`, ostrzeżenia o nazwach skilli, linie `AGENTS.md` w `ck info`."""

import json
import unittest

from helpers import TempDirMixin, git, make_repo

from ck import budget, modules

DESC = ("Użyj, gdy chodzi o migracje schematu w module płatności — od rozpoznania stanu, przez kolejne kroki "
        "zmiany, po sprawdzenie wyniku i typowe pułapki.")


def skill_files(names, desc=DESC, invocation=None):
    out = {}
    for n in names:
        inv = f"invocation: {invocation}\n" if invocation else ""
        out[f".agents/skills/{n}/SKILL.md"] = f"---\nname: {n}\ndescription: {desc}\n{inv}---\n\nTreść.\n".encode()
    return out


def big_module(n, invocation=None, name="module-big"):
    files = {"ck-module.json": json.dumps({
        "name": name, "version": "0.1.0", "type": "knowledge", "core": ">=0.0.1 <1.0", "requires": [],
        "provides": {"skills": ["skills/*"]}, "permissions": {"network": False, "env": []}})}
    for i in range(n):
        s = f"ck-big-temat-{i:03d}"
        inv = f"invocation: {invocation}\n" if invocation else ""
        files[f"skills/{s}/SKILL.md"] = f"---\nname: {s}\ndescription: {DESC}\n{inv}---\n\nTreść.\n"
    return files


class BudgetCheckTest(unittest.TestCase):
    def test_claude_overflow_lists_alphabetical_tail(self):
        names = [f"ck-a-{i:02d}" for i in range(60)]
        over = budget.check(["claude", "codex", "gemini"], skill_files(names), {}, budget.settings(None))
        self.assertEqual([o.adapter for o in over], ["claude"])          # Codex: same nazwy; Gemini bez budżetu
        o = over[0]
        self.assertGreater(o.used, 8000)
        self.assertEqual(o.lost, sorted(names)[-len(o.lost):])
        self.assertIn("koniec alfabetu", o.text())

    def test_codex_counts_names(self):
        names = [f"ck-dluga-nazwa-skilla-numer-{i:03d}" for i in range(300)]
        over = budget.check(["codex"], skill_files(names, desc="x"), {}, budget.settings(None))
        self.assertEqual(over[0].adapter, "codex")

    def test_commands_count_only_where_listed(self):
        cmds = {f"ck:komenda-o-dlugiej-nazwie-{i:03d}": DESC for i in range(250)}
        over = budget.check(["claude", "codex"], {}, cmds, budget.settings(None))
        self.assertEqual([o.adapter for o in over], ["codex"])

    def test_settings(self):
        cfg = budget.settings({"skillChars": {"claude": 40000, "codex": None, "gemini": 9000}, "rulesLines": 80})
        self.assertEqual(cfg, {"rulesLines": 80, "skillChars": {"claude": 40000, "gemini": 9000}})
        self.assertEqual(budget.settings("zle"), budget.settings(None))


class PathSkillTest(unittest.TestCase):
    def mod(self, files):
        return modules.validate({k: v.encode() for k, v in files.items()})

    def test_path_skills_stay_in_module_copy(self):
        m = self.mod(big_module(2, invocation="path"))
        self.assertEqual(m.path_skills, {"ck-big-temat-000", "ck-big-temat-001"})
        gen = modules.generated([m], ".ck-adlc")
        self.assertFalse([r for r in gen if r.startswith(".agents/")])
        self.assertIn(".ck-adlc/modules/module-big/skills/ck-big-temat-000/SKILL.md", gen)

    def test_bad_invocation(self):
        with self.assertRaises(modules.ModuleError) as e:
            self.mod(big_module(1, invocation="zawsze"))
        self.assertIn("invocation", str(e.exception))

    def test_agent_cannot_list_path_skill(self):
        files = big_module(1, invocation="path")
        m = json.loads(files["ck-module.json"])
        m["provides"]["agents"] = ["agents/*.md"]
        files["ck-module.json"] = json.dumps(m)
        files["agents/r.md"] = ("---\nname: r\ndescription: Użyj, gdy trzeba sprawdzić.\ntier: fast\n"
                                "skills: [ck-big-temat-000]\ncapabilities: [read]\n---\n\nSprawdź.\n")
        with self.assertRaises(modules.ModuleError) as e:
            self.mod(files)
        self.assertIn("invocation: path", str(e.exception))

    def test_generic_names_get_a_note(self):
        self.assertTrue(modules.name_notes("ck-helper"))
        self.assertTrue(modules.name_notes("ck-pr"))
        self.assertEqual(modules.name_notes("ck-review-security"), [])
        self.assertEqual(modules.name_notes("ck-greeting"), [])


class BudgetLifecycleTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "proj")

    def put(self, files, folder):
        for rel, text in files.items():
            p = self.root / folder / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", folder)

    def ok(self, *args):
        r = self.ck(self.root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def test_module_add_refused_over_budget(self):
        self.put(big_module(80), "module-big")
        self.ok("install", "--yes", "--adapter", "claude,codex")
        r = self.ck(self.root, "module", "add", "./module-big")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("budżet listy skilli", r.stdout + r.stderr)
        self.assertIn("ck-big-temat-047", r.stdout + r.stderr)
        self.assertIn("ck-harness (34 skilli)", r.stdout + r.stderr)   # skill rdzenia też na końcu alfabetu
        self.assertFalse((self.root / ".claude/skills/ck-big-temat-000").exists())

    def test_path_skills_fit(self):
        self.put(big_module(80, invocation="path"), "module-big")
        self.ok("install", "--yes", "--adapter", "claude,codex")
        self.ok("module", "add", "./module-big")
        self.assertFalse((self.root / ".claude/skills/ck-big-temat-000").exists())
        self.assertTrue((self.root / ".ck-adlc/modules/module-big/skills/ck-big-temat-000/SKILL.md").is_file())

    def test_higher_budget_allows_and_info_warns_rules(self):
        self.put(big_module(80), "module-big")
        self.ok("install", "--yes", "--adapter", "claude")
        self.ok("config", "set", "context.budget", json.dumps({"skillChars": {"claude": 100000}, "rulesLines": 5}),
                "--project")
        self.ok("module", "add", "./module-big")
        r = self.ok("info")
        self.assertIn("context.budget.rulesLines", r.stdout)


if __name__ == "__main__":
    unittest.main()
