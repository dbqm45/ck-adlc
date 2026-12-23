"""Organization layer (ADR-0006, step 1): `extends` in adlc.config.json points to a policy file in the repo
with the sections `defaults` (recommendations) and `enforced` (limits for the project and the person)."""

import json
import unittest

from helpers import TempDirMixin, make_repo

from ck import config

POLICY = {
    "name": "Circle K",
    "defaults": {"language": "fr", "models": {"allowed": ["claude-*", "gpt-*"]}},
    "enforced": {
        "models": {"allowed": ["claude-*", "gemini-*"], "tiers": {"claude": {"deep": "opus"}}},
        "modules": {"sources": ["git:github.com/circlek-global/*"], "required": ["module-security"]},
        "safety": {"guards": {"bash": "ask"}},
        "skills": {"nameOnlyPrefixes": ["ck-internal-"]},
    },
}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class OrgLayerTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")
        write(self.root / "policy" / "org.json", POLICY)

    def project(self, **data):
        write(self.root / "adlc.config.json", {"extends": "./policy/org.json", **data})

    def kinds(self, r):
        return {(i.key, i.layer, i.kind) for i in r.issues}

    def test_order_sources_and_defaults(self):
        self.project()
        r = config.load(self.root)
        self.assertEqual([lay.name for lay in r.layers],
                         ["core", "organization", "organization (enforced)", "project", "person", "person (repo)"])
        self.assertEqual(r.org, {"extends": "./policy/org.json", "path": "policy/org.json", "name": "Circle K",
                                 "source": "repo"})
        self.assertEqual((r.value("language"), r.entries["language"].source), ("fr", "organization"))
        self.assertFalse(r.entries["language"].enforced)
        self.assertTrue(r.entries["models.allowed"].enforced)
        self.assertEqual(r.issues, [])

    def test_defaults_can_be_changed_by_project_and_person(self):
        self.project(language="pl")
        write(self.home / "config.json", {"language": "de"})
        r = config.load(self.root)
        self.assertEqual((r.value("language"), r.entries["language"].source), ("de", "person"))
        self.assertEqual(r.issues, [])

    def test_enforced_lists_only_narrow_and_violation_is_a_problem(self):
        self.project(models={"allowed": ["claude-*", "gpt-4o"]})
        r = config.load(self.root)
        self.assertEqual(r.value("models.allowed"), ["claude-*"])
        issue = next(i for i in r.issues if i.key == "models.allowed")
        self.assertEqual((issue.layer, issue.kind, issue.problem), ("project", "enforced", True))

    def test_guard_minimum_applies_to_project_too(self):
        self.project(safety={"guards": {"bash": "allow"}})
        r = config.load(self.root)
        self.assertEqual(r.value("safety.guards.bash"), "ask")
        self.assertIn(("safety.guards.bash", "project", "enforced"), self.kinds(r))
        self.project(safety={"guards": {"bash": "deny"}})
        self.assertEqual(config.load(self.root).value("safety.guards.bash"), "deny")

    def test_required_modules_grow_only(self):
        self.project(modules={"required": ["module-review"]})
        r = config.load(self.root)
        self.assertEqual(r.value("modules.required"), ["module-security", "module-review"])

    def test_plain_and_object_keys_are_locked(self):
        self.project(skills={"nameOnlyPrefixes": []},
                     models={"tiers": {"claude": {"deep": "sonnet", "fast": "haiku"}}})
        write(self.home / "config.json", {"skills": {"nameOnlyPrefixes": ["x-"]}})
        r = config.load(self.root)
        self.assertEqual(r.value("skills.nameOnlyPrefixes"), ["ck-internal-"])
        self.assertEqual(r.value("models.tiers"), {"claude": {"deep": "opus", "fast": "haiku"}})
        k = self.kinds(r)
        self.assertIn(("skills.nameOnlyPrefixes", "project", "enforced"), k)
        self.assertIn(("skills.nameOnlyPrefixes", "person", "enforced"), k)
        self.assertIn(("models.tiers.claude.deep", "project", "enforced"), k)

    def test_org_cannot_touch_fixed_or_use_locked(self):
        write(self.root / "policy" / "org.json", {"enforced": {"safety": {"secretScan": False}, "locked": ["x"]},
                                                 "extra": 1})
        self.project()
        k = self.kinds(config.load(self.root))
        self.assertIn(("safety.secretScan", "organization (enforced)", "fixed"), k)
        self.assertIn(("locked", "organization (enforced)", "org"), k)
        self.assertIn(("extra", "organization", "unknown"), k)

    def test_bad_extends_is_a_problem(self):
        for ref, word in (("./missing.json", "no organization policy file"),
                          ("../outside.json", "outside the repository"),
                          ("github:org/repo/org.json@v1", "ck update"), ("github:org/repo", "invalid"),
                          ("https://x/org.json", "not supported"), (5, "expected a path")):
            with self.subTest(ref=ref):
                write(self.root / "adlc.config.json", {"extends": ref})
                r = config.load(self.root)
                issue = next(i for i in r.issues if i.key == "extends")
                self.assertTrue(issue.problem)
                self.assertIn(word, issue.message)

    def test_extends_only_in_project(self):
        write(self.home / "config.json", {"extends": "./policy/org.json"})
        self.assertIn(("extends", "person", "unknown"), self.kinds(config.load(self.root)))

    def test_set_explains_org_refusals(self):
        self.project()
        cases = [
            ("models.allowed", "gpt-4o", config.PROJECT, "narrowed"),
            ("safety.guards.bash", "allow", config.PROJECT, "organization minimum"),
            ("skills.nameOnlyPrefixes", "a-", config.PROJECT, "by the organization"),
            ("models.tiers", '{"claude": {"deep": "haiku"}}', config.PERSON, "by the organization"),
        ]
        for key, raw, layer, word in cases:
            with self.subTest(key=key):
                with self.assertRaises(config.ConfigError) as cm:
                    config.set_value(self.root, key, raw, layer)
                self.assertIn(word, str(cm.exception))
        config.set_value(self.root, "models.allowed", "claude-opus", config.PROJECT)
        config.set_value(self.root, "language", "pl", config.PROJECT)

    def test_info_and_config_show_org(self):
        self.project(models={"allowed": ["gpt-4o"]})
        r = self.ck(self.root, "info", "--json")
        data = json.loads(r.stdout)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(data["config"]["org"]["name"], "Circle K")
        self.assertIn("models.allowed", data["config"]["enforced"])
        self.assertTrue(any("organization" in p for p in data["problems"]))
        r = self.ck(self.root, "config")
        self.assertIn("# organization: ./policy/org.json (Circle K)", r.stdout)
        self.assertIn("[enforced", r.stdout)
        keys = json.loads(self.ck(self.root, "config", "--json").stdout)["keys"]
        self.assertTrue(keys["models.allowed"]["enforced"])
        self.assertEqual(keys["language"]["source"], "organization")


if __name__ == "__main__":
    unittest.main()
