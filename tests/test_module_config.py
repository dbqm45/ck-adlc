"""Ustawienia modułów (`provides.config`): schemat modułu, przestrzeń kluczy `<prefiks>.`, te same warstwy i reguły
co klucze rdzenia, odczyt z kopii modułu w repo (bez sieci)."""

import json
import unittest

from helpers import TempDirMixin, git, make_repo, run_ck

from ck import config, modules

SCHEMA = {
    "ticketPrefix": {"type": "string", "default": "ABC", "help": "prefiks numerów zadań"},
    "review.mode": {"type": "string", "choices": ["off", "light", "full"], "default": "light", "tighten": True,
                    "help": "przegląd zmian"},
    "labels": {"type": "list", "default": ["bug", "story"], "narrow": True, "help": "dozwolone typy zadań"},
    "board": {"type": "string", "default": "", "projectOnly": True, "help": "tablica zespołu"},
}


def module_files(schema=None, name="module-workflow", provides=None):
    files = {
        "ck-module.json": json.dumps({"name": name, "version": "0.1.0", "type": "workflow", "core": ">=0.1 <1.0",
                                      "provides": provides if provides is not None
                                      else {"config": {"schema": "config.schema.json"}}}),
        "config.schema.json": json.dumps(SCHEMA if schema is None else schema),
    }
    return {k: v.encode("utf-8") for k, v in files.items()}


class ModuleSchemaTest(unittest.TestCase):
    def test_valid_schema_is_namespaced(self):
        m = modules.validate(module_files())
        self.assertEqual(sorted(m.config), ["workflow.board", "workflow.labels", "workflow.review.mode",
                                            "workflow.ticketPrefix"])
        self.assertEqual(m.config["workflow.ticketPrefix"]["module"], "module-workflow")
        self.assertEqual(m.notes, [])

    def test_bad_schemas_are_rejected(self):
        cases = {
            "fixed": {"x": {"type": "bool", "default": True, "fixed": True, "help": "h"}},
            "type": {"x": {"type": "int", "default": 1, "help": "h"}},
            "default type": {"x": {"type": "list", "default": "a", "help": "h"}},
            "no default": {"x": {"type": "string", "help": "h"}},
            "no help": {"x": {"type": "string", "default": ""}},
            "choices": {"x": {"type": "string", "choices": ["a"], "default": "b", "help": "h"}},
            "tighten without choices": {"x": {"type": "string", "default": "a", "tighten": True, "help": "h"}},
            "narrow on string": {"x": {"type": "string", "default": "a", "narrow": True, "help": "h"}},
            "key name": {"Bad-Key": {"type": "string", "default": "", "help": "h"}},
            "key and group": {"a": {"type": "string", "default": "", "help": "h"},
                              "a.b": {"type": "string", "default": "", "help": "h"}},
            "empty": {},
        }
        for case, schema in cases.items():
            with self.subTest(case=case):
                with self.assertRaisesRegex(modules.ModuleError, "config.schema.json"):
                    modules.validate(module_files(schema))

    def test_bad_manifest_entry_and_core_namespace(self):
        for provides in ({"config": "config.schema.json"}, {"config": {"schema": "brak.json"}},
                         {"config": {"schema": "config.schema.json", "defaults": "d.json"}}):
            with self.subTest(provides=provides):
                with self.assertRaisesRegex(modules.ModuleError, "provides.config"):
                    modules.validate(module_files(provides=provides))
        for name in ("module-safety", "module-modules", "module-extends"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(modules.ModuleError, "należy do rdzenia"):
                    modules.validate(module_files(name=name))
        broken = {**module_files(), "config.schema.json": b"{"}
        with self.assertRaisesRegex(modules.ModuleError, "niepoprawny JSON"):
            modules.validate(broken)


class ModuleSettingsTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")
        src = self.root / "tools" / "module-workflow"
        src.mkdir(parents=True)
        for rel, data in module_files().items():
            (src / rel).write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "moduł")
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--yes").returncode, 0)
        r = self.ck("module", "add", str(src), "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def ck(self, *args):
        return run_ck(*args, cwd=self.root, home=self.home)

    def keys(self, *args):
        r = self.ck("config", *args, "--json")
        return json.loads(r.stdout), r.returncode

    def test_defaults_show_with_module_source(self):
        data, code = self.keys("workflow")
        self.assertEqual(code, 0)
        self.assertEqual(data["keys"]["workflow.ticketPrefix"], {"value": "ABC", "source": "moduł module-workflow",
                                                                 "locked": False, "fixed": False, "enforced": False})
        self.assertEqual(sorted(data["keys"]), ["workflow.board", "workflow.labels", "workflow.review.mode",
                                                "workflow.ticketPrefix"])
        self.assertNotIn("nie są jeszcze czytane", self.ck("module", "list").stdout)

    def test_layers_and_rules_apply_to_module_keys(self):
        r = self.ck("config", "set", "workflow.ticketPrefix", "SHOP", "--project")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.ck("config", "set", "workflow.review.mode", "full", "--project")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data, _ = self.keys("workflow")
        self.assertEqual((data["keys"]["workflow.ticketPrefix"]["value"],
                          data["keys"]["workflow.ticketPrefix"]["source"]), ("SHOP", config.PROJECT))
        # Osoba tylko zaostrza, lista tylko się zwęża, klucz projektu nie jest dla osoby.
        for key, value, why in (("workflow.review.mode", "light", "zaostrzyć"),
                                ("workflow.board", "x", "tylko projekt"),
                                ("workflow.ticketPrefix", "1", None)):
            r = self.ck("config", "set", key, value, "--me")
            if why:
                self.assertNotEqual(r.returncode, 0, key)
                self.assertIn(why, r.stdout + r.stderr)
            else:
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.ck("config", "set", "workflow.labels", "bug", "--me").returncode, 0)
        data, _ = self.keys("workflow.labels")
        self.assertEqual(data["keys"]["workflow.labels"]["value"], ["bug"])
        r = self.ck("config", "set", "workflow.review.mode", "bogus", "--project")
        self.assertIn("niedozwolona wartość", r.stdout + r.stderr)

    def test_project_can_lock_module_key(self):
        cfg = json.loads((self.root / "adlc.config.json").read_text(encoding="utf-8"))
        cfg["locked"] = ["workflow"]
        cfg["workflow"] = {"ticketPrefix": "SHOP"}
        (self.root / "adlc.config.json").write_text(json.dumps(cfg), encoding="utf-8")
        r = self.ck("config", "set", "workflow.ticketPrefix", "X", "--me")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("zablokowany", r.stdout + r.stderr)

    def test_unknown_module_keys_say_what_is_missing(self):
        r = self.ck("config", "set", "workflow.nope", "1", "--project")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("module-workflow nie ma takiego ustawienia", r.stdout + r.stderr)
        cfg = json.loads((self.root / "adlc.config.json").read_text(encoding="utf-8"))
        cfg["modules"]["enabled"].append("module-other")
        cfg["other"] = {"x": 1}
        (self.root / "adlc.config.json").write_text(json.dumps(cfg), encoding="utf-8")
        data, _ = self.keys()
        msgs = [i["message"] for i in data["issues"] if i["key"] == "other.x"]
        self.assertTrue(msgs and "ck update" in msgs[0], data["issues"])

    def test_removed_module_takes_its_keys(self):
        self.assertEqual(self.ck("config", "set", "workflow.ticketPrefix", "SHOP", "--project").returncode, 0)
        r = self.ck("module", "remove", "module-workflow", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data, _ = self.keys()
        self.assertFalse([k for k in data["keys"] if k.startswith("workflow.")])
        self.assertTrue([i for i in data["issues"] if i["key"] == "workflow.ticketPrefix"])

    def test_org_enforces_module_key(self):
        policy = {"name": "acme", "enforced": {"workflow": {"review": {"mode": "full"}}}}
        (self.root / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
        cfg = json.loads((self.root / "adlc.config.json").read_text(encoding="utf-8"))
        cfg["extends"] = "./policy.json"
        (self.root / "adlc.config.json").write_text(json.dumps(cfg), encoding="utf-8")
        data, _ = self.keys("workflow.review.mode")
        e = data["keys"]["workflow.review.mode"]
        self.assertEqual((e["value"], e["enforced"]), ("full", True))
        r = self.ck("config", "set", "workflow.review.mode", "light", "--project")
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
