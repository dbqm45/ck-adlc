"""Warstwy ustawień. Odpowiedniki testów `tf` `core/tests/test_config_layers.py` (CL-1…CL-6) dla trzech warstw
ck-adlc oraz reguł `narrow`, `locked`, `fixed`, `projectOnly`, `personTighten`."""

import json
import unittest

from helpers import TempDirMixin, make_repo

from ck import config


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class MergeTest(unittest.TestCase):
    def test_deep_merge_replaces_lists_and_merges_objects(self):
        out = config.deep_merge({"a": {"x": 1, "y": [1]}, "b": 1}, {"a": {"y": [2]}, "c": 3})
        self.assertEqual(out, {"a": {"x": 1, "y": [2]}, "b": 1, "c": 3})

    def test_narrow_is_intersection_of_patterns(self):
        self.assertEqual(config.narrow(["*"], ["opus"]), (["opus"], []))
        self.assertEqual(config.narrow(["opus"], ["opus", "haiku"]), (["opus"], ["haiku"]))
        self.assertEqual(config.narrow(["git:github.com/org/*"], ["git:github.com/org/a", "git:x/b"]),
                         (["git:github.com/org/a"], ["git:x/b"]))
        self.assertEqual(config.narrow(["opus"], ["*"]), (["opus"], []))

    def test_unset_path_prunes_empty_parents(self):
        d = {"safety": {"guards": {"bash": "deny"}}, "x": 1}
        self.assertTrue(config.unset_path(d, "safety.guards.bash"))
        self.assertEqual(d, {"x": 1})
        self.assertFalse(config.unset_path(d, "safety.guards.bash"))


class LayersTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "repo")

    def test_layers_in_order_and_lowest_wins(self):           # CL-1, CL-1b
        write(self.root / "adlc.config.json", {"language": "en", "adapters": ["codex"]})
        write(self.home / "config.json", {"language": "de"})
        r = config.load(self.root)
        self.assertEqual([lay.name for lay in r.layers], ["rdzeń", "projekt", "osoba", "osoba (repo)"])
        self.assertEqual((r.value("language"), r.entries["language"].source), ("de", "osoba"))
        self.assertEqual((r.value("adapters"), r.entries["adapters"].source), (["codex"], "projekt"))
        self.assertEqual(r.entries["modules.enabled"].source, "rdzeń")
        write(self.root / ".ck-adlc" / "me.json", {"language": "fr"})
        self.assertEqual(config.load(self.root).entries["language"].source, "osoba (repo)")

    def test_person_cannot_loosen_guard(self):                 # CL-2: wyższa warstwa to sufit
        write(self.home / "config.json", {"safety": {"guards": {"bash": "allow"}}})
        r = config.load(self.root)
        self.assertEqual(r.value("safety.guards.bash"), "ask")
        self.assertTrue(any(i.kind == "tighten" for i in r.issues))
        write(self.home / "config.json", {"safety": {"guards": {"bash": "deny"}}})
        self.assertEqual(config.load(self.root).value("safety.guards.bash"), "deny")

    def test_narrow_lists_only_shrink(self):                   # CL-3, CL-3b
        write(self.root / "adlc.config.json", {"models": {"allowed": ["opus", "sonnet"]}})
        write(self.home / "config.json", {"models": {"allowed": ["sonnet", "haiku"]}})
        r = config.load(self.root)
        self.assertEqual(r.value("models.allowed"), ["sonnet"])
        self.assertTrue(any(i.kind == "narrow" and "haiku" in i.message for i in r.issues))

    def test_locked_key_is_refused_for_person(self):
        write(self.root / "adlc.config.json", {"language": "en", "locked": ["language", "safety"]})
        write(self.home / "config.json", {"language": "pl", "safety": {"guards": {"bash": "deny"}}})
        r = config.load(self.root)
        self.assertEqual(r.value("language"), "en")
        self.assertEqual(r.value("safety.guards.bash"), "ask")     # prefiks blokuje całe poddrzewo
        self.assertEqual({i.key for i in r.issues if i.kind == "locked"}, {"language", "safety.guards.bash"})
        self.assertTrue(all(i.problem for i in r.issues if i.kind == "locked"))

    def test_fixed_and_project_only(self):
        write(self.root / "adlc.config.json", {"safety": {"secretScan": False}})
        write(self.home / "config.json", {"modules": {"required": ["x"]}, "locked": []})
        r = config.load(self.root)
        self.assertIs(r.value("safety.secretScan"), True)
        kinds = {(i.key, i.kind) for i in r.issues}
        self.assertIn(("safety.secretScan", "fixed"), kinds)
        self.assertIn(("modules.required", "projectOnly"), kinds)
        self.assertIn(("locked", "projectOnly"), kinds)

    def test_type_errors_and_unknown_keys(self):
        write(self.root / "adlc.config.json", {"adapters": ["vim"], "foo": {"bar": 1}})
        r = config.load(self.root)
        self.assertEqual(r.value("adapters"), ["claude"])
        self.assertIn(("adapters", "type"), {(i.key, i.kind) for i in r.issues})
        self.assertIn(("foo.bar", "unknown"), {(i.key, i.kind) for i in r.issues})

    def test_models_tiers_object_merges(self):
        write(self.root / "adlc.config.json", {"models": {"tiers": {"claude": {"fast": "haiku"}}}})
        write(self.home / "config.json", {"models": {"tiers": {"claude": {"deep": "opus"}}}})
        self.assertEqual(config.load(self.root).value("models.tiers"), {"claude": {"fast": "haiku", "deep": "opus"}})

    def test_set_and_unset(self):
        path = config.set_value(self.root, "language", "en", config.PERSON)
        self.assertEqual(path, self.home / "config.json")
        self.assertEqual(config.load(self.root).value("language"), "en")
        config.set_value(self.root, "adapters", "claude,codex", config.PROJECT)
        self.assertEqual(json.loads((self.root / "adlc.config.json").read_text("utf-8"))["adapters"],
                         ["claude", "codex"])
        config.set_value(self.root, "models.allowed", '["opus"]', config.PROJECT)
        config.set_value(self.root, "language", "fr", config.PERSON_REPO)
        self.assertEqual(config.load(self.root).entries["language"].source, "osoba (repo)")
        self.assertEqual(config.unset_value(self.root, "language", config.PERSON_REPO)[1], True)
        self.assertEqual(config.load(self.root).value("language"), "en")

    def test_set_refusals_explain_why(self):
        write(self.root / "adlc.config.json", {"locked": ["language"], "models": {"allowed": ["opus"]}})
        cases = [
            ("language", "en", config.PERSON, "zablokowany"),
            ("safety.secretScan", "false", config.PROJECT, "stały"),
            ("modules.required", "x", config.PERSON, "tylko projekt"),
            ("safety.guards.bash", "allow", config.PERSON, "zaostrzyć"),
            ("models.allowed", "haiku", config.PERSON, "zwężać"),
            ("adapters", "vim", config.PERSON, "niedozwolone"),
            ("nope", "1", config.PERSON, "nieznany"),
        ]
        for key, raw, layer, word in cases:
            with self.subTest(key=key):
                with self.assertRaises(config.ConfigError) as cm:
                    config.set_value(self.root, key, raw, layer)
                self.assertIn(word, str(cm.exception))
        self.assertFalse((self.home / "config.json").exists())

    def test_cli_config_names_sources(self):                   # CL-5
        write(self.root / "adlc.config.json", {"adapters": ["gemini"]})
        r = self.ck(self.root, "config", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        keys = json.loads(r.stdout)["keys"]
        self.assertEqual(keys["adapters"]["source"], "projekt")
        self.assertEqual(keys["language"]["source"], "rdzeń")
        self.assertTrue(keys["safety.secretScan"]["fixed"])
        r = self.ck(self.root, "config", "safety")
        self.assertIn("safety.guards.bash", r.stdout)
        self.assertNotIn("language", r.stdout)
        r = self.ck(self.root, "config", "set", "safety.secretScan", "false")
        self.assertEqual(r.returncode, 1)
        self.assertIn("stały", r.stderr)
        self.assertEqual(self.ck(self.root, "config", "set", "language").returncode, 2)


if __name__ == "__main__":
    unittest.main()
