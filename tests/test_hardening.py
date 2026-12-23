"""Regressions from the Phase 1 review and hardening: lock, write check, --json, --self, file encoding."""

import codecs
import json
import os
import time
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

from helpers import TempDirMixin, git, leftovers, make_repo, status

from ck import blocks, cli, config, lifecycle, migrations, repo, system

SKILL = ".agents/skills/ck-harness/SKILL.md"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class LifecycleRegressionTest(TempDirMixin, unittest.TestCase):
    def ok(self, root, *args):
        r = self.ck(root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def test_keep_config_then_reinstall_stays_private(self):
        root = make_repo(self.base, "r")
        self.ok(root, "install", "--yes")
        self.ok(root, "uninstall", "--keep-config")
        self.ok(root, "install", "--private")
        self.assertEqual(status(root), "")
        self.ok(root, "uninstall")
        self.assertEqual(status(root), "?? adlc.config.json\n")    # left by choice, not ours: visible

    def test_uninstall_keeps_edited_project_config(self):
        root = make_repo(self.base, "r")
        self.ok(root, "install", "--yes")
        self.ok(root, "config", "set", "language", "de", "--project")
        r = self.ok(root, "uninstall")
        self.assertIn("changed since the install", r.stdout)
        self.assertEqual(json.loads((root / "adlc.config.json").read_text("utf-8"))["language"], "de")

    def test_agents_md_with_bom_and_mixed_eol_is_restored_byte_for_byte(self):
        content = codecs.BOM_UTF8 + b"# Rules\n\nfirst\r\nsecond\n"
        root = make_repo(self.base, "r", {"AGENTS.md": content})
        self.ok(root, "install", "--shared")
        raw = (root / "AGENTS.md").read_bytes()
        self.assertTrue(raw.startswith(content))
        self.assertNotIn(b"\r\n" + blocks.MD_BEGIN.encode(), raw)     # our lines in LF like the first line
        self.ok(root, "uninstall")
        self.assertEqual((root / "AGENTS.md").read_bytes(), content)
        self.assertEqual(leftovers(root), "")

    def test_crlf_file_gets_crlf_block(self):
        root = make_repo(self.base, "r", {"AGENTS.md": b"# a\r\nb\r\n"})
        self.ok(root, "install", "--shared")
        raw = (root / "AGENTS.md").read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))

    def test_non_utf8_agents_md_is_a_clear_error(self):
        root = make_repo(self.base, "r", {"AGENTS.md": "zażółć\n".encode("cp1250")})  # deliberately not UTF-8
        r = self.ck(root, "install", "--shared")
        self.assertEqual(r.returncode, 1)
        self.assertIn("UTF-8", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((root / ".ck-adlc").exists())

    def test_update_with_conflict_fails(self):
        root = make_repo(self.base, "r")
        self.ok(root, "install", "--yes")
        m = json.loads((root / lifecycle.MANIFEST).read_text("utf-8"))
        del m["files"][SKILL]                          # as if a new version added a file the human already has
        (root / lifecycle.MANIFEST).write_text(json.dumps(m), encoding="utf-8")
        (root / SKILL).write_text("mine\n", encoding="utf-8")
        r = self.ck(root, "update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("conflict", r.stdout)
        self.assertEqual((root / SKILL).read_text("utf-8"), "mine\n")

    def test_abbreviated_flags_are_rejected(self):
        root = make_repo(self.base, "r")
        self.assertEqual(self.ck(root, "update", "--s").returncode, 2)
        self.assertEqual(self.ck(root, "install", "--sh").returncode, 2)

    def test_json_output(self):
        root = make_repo(self.base, "r")
        r = self.ok(root, "install", "--json", "--dry-run")
        data = json.loads(r.stdout)
        self.assertEqual((data["command"], data["mode"], data["applied"], data["ok"]), ("install", "private", False, True))
        self.assertIn(SKILL, [s["path"] for s in data["steps"]])
        data = json.loads(self.ok(root, "install", "--json").stdout)
        self.assertTrue(data["applied"])
        (root / SKILL).write_text("x\n", encoding="utf-8")
        data = json.loads(self.ok(root, "update", "--json", "--force").stdout)
        self.assertTrue(data["backup"].startswith(".ck-adlc/backup/"))
        self.assertEqual(data["steps"][0]["op"], "force")
        data = json.loads(self.ok(root, "uninstall", "--json").stdout)
        self.assertEqual(data["command"], "uninstall")
        r = self.ck(root, "uninstall", "--json")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(json.loads(r.stdout)["ok"])


class InProcessTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")
        self.sysinfo = system.detect()

    def install(self, **kw):
        return lifecycle.run_install(self.root, mode="private", adapters=["claude"], detected=[],
                                     sysinfo=self.sysinfo, force=False, dry=False, **kw)

    def test_second_command_waits_for_lock_and_stale_lock_is_cleared(self):
        lock = repo.git_path(self.root, lifecycle.LOCK_NAME)
        with lifecycle.exclusive(self.root):
            self.assertTrue(lock.is_file())
            with self.assertRaises(lifecycle.LifecycleError) as cm:
                self.install()
            self.assertIn("another ck command", str(cm.exception))
        self.assertFalse(lock.exists())
        self.assertFalse((self.root / ".ck-adlc").exists())
        lock.write_text("1 0\n", encoding="utf-8")
        old = time.time() - lifecycle.LOCK_STALE_S - 5
        os.utime(lock, (old, old))
        self.assertTrue(self.install().done)
        self.assertFalse(lock.exists())
        self.assertNotIn("ck-adlc.lock", status(self.root))

    def test_preflight_stops_before_any_change(self):
        with mock.patch("ck.lifecycle.tempfile.mkstemp", side_effect=PermissionError("sandbox")):
            with self.assertRaises(lifecycle.LifecycleError) as cm:
                self.install(command="ck install --yes")
        self.assertIn("nothing was changed", str(cm.exception))
        self.assertIn("ck install --yes", str(cm.exception))
        self.assertFalse((self.root / ".ck-adlc").exists())
        self.assertNotIn("ck-adlc", repo.exclude_path(self.root).read_text("utf-8"))

    def test_migrations_run_after_backup_and_roll_back(self):
        self.install()
        m = json.loads((self.root / lifecycle.MANIFEST).read_text("utf-8"))
        m["version"] = "0.0.0"
        (self.root / lifecycle.MANIFEST).write_text(json.dumps(m), encoding="utf-8")
        agents = self.root / "AGENTS.md"
        before = agents.read_bytes()

        def migrate(root, dry):
            p = root / "AGENTS.md"
            p.write_text(p.read_text("utf-8") + "migration note\n", encoding="utf-8")
            return ["appended"]
        reg = [("0.0.1", "test", migrate)]
        with mock.patch.object(migrations, "MIGRATIONS", reg):
            r = lifecycle.run_update(self.root, force=False, dry=True, sysinfo=self.sysinfo, detected=[])
            self.assertIn("not run", r.notes[0])
            self.assertEqual(agents.read_bytes(), before)
            r = lifecycle.run_update(self.root, force=False, dry=False, sysinfo=self.sysinfo, detected=[])
        self.assertIn("migration 0.0.1: test", r.notes)
        self.assertIn("migration note", agents.read_text("utf-8"))
        lifecycle.run_rollback(self.root)
        self.assertEqual(agents.read_bytes(), before)
        self.assertEqual(json.loads((self.root / lifecycle.MANIFEST).read_text("utf-8"))["version"], "0.0.0")

    def test_broken_repo_stops_update_before_migrations(self):
        self.install()
        m = json.loads((self.root / lifecycle.MANIFEST).read_text("utf-8"))
        m["version"] = "0.0.0"
        (self.root / lifecycle.MANIFEST).write_text(json.dumps(m), encoding="utf-8")
        (self.root / "AGENTS.md").write_text(f"{blocks.MD_BEGIN}\nno end\n", encoding="utf-8")
        ran = []
        with mock.patch.object(migrations, "MIGRATIONS", [("0.0.1", "t", lambda r, d: ran.append(1) or [])]):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.run_update(self.root, force=False, dry=False, sysinfo=self.sysinfo, detected=[])
        self.assertEqual(ran, [])
        self.assertEqual(lifecycle.backups(self.root), [])

    def test_update_without_changes_leaves_no_backup(self):
        self.install()
        r = lifecycle.run_update(self.root, force=False, dry=False, sysinfo=self.sysinfo, detected=[])
        self.assertIsNone(r.backup)
        self.assertEqual(lifecycle.backups(self.root), [])


class SelfUpdateTest(unittest.TestCase):
    def args(self, **kw):
        base = dict(self_update=True, rollback=False, force=False, dry_run=False, json=True)
        return Namespace(**{**base, **kw})

    def run_update(self, which, results, latest="9.9.9", env=None, **kw):
        calls = []

        def fake_run(cmd, **_k):
            calls.append(cmd)
            return mock.Mock(returncode=results.get(cmd[0], 0))
        with mock.patch("ck.cli.shutil.which", side_effect=which), \
                mock.patch("ck.cli.subprocess.run", side_effect=fake_run), \
                mock.patch("ck.cli.selfver.latest", return_value=latest), \
                mock.patch("ck.cli.repo.git_root", return_value=None), \
                mock.patch.dict(os.environ, env or {}, clear=False), \
                mock.patch("sys.stdout"):
            os.environ.pop(cli.SELF_GUARD, None)
            if not env:
                os.environ.pop("CK_SOURCE", None)
            code = cli.cmd_update(self.args(**kw))
        return code, calls

    def test_dry_run_upgrades_nothing(self):
        code, calls = self.run_update(lambda n: f"/bin/{n}", {}, dry_run=True)
        self.assertEqual(calls, [])

    def test_installs_newest_release_falls_back_to_pipx_and_reruns_once_with_guard(self):
        code, calls = self.run_update(lambda n: f"/bin/{n}", {"uv": 1})
        src = "git+https://github.com/dbqm45/ck-adlc@v9.9.9"
        self.assertEqual(calls[0], ["uv", "tool", "install", "--force", "--python", ">=3.10", src])
        self.assertEqual(calls[1], ["pipx", "install", "--force", src])
        self.assertEqual(calls[-1], ["/bin/ck", "update", "--json"])

    def test_up_to_date_skips_package_and_child(self):
        code, calls = self.run_update(lambda n: f"/bin/{n}", {}, latest=cli.__version__)
        self.assertEqual(calls, [])

    def test_unknown_latest_falls_back_to_upgrade(self):
        code, calls = self.run_update(lambda n: f"/bin/{n}", {}, latest=None)
        self.assertEqual(calls[0], ["uv", "tool", "upgrade", "ck-adlc"])

    def test_ck_source_wins(self):
        code, calls = self.run_update(lambda n: f"/bin/{n}", {}, env={"CK_SOURCE": "/src/ck"})
        self.assertEqual(calls[0][-1], "/src/ck")

    def test_tool_that_installed_ck_goes_first(self):
        with mock.patch("ck.cli.sys.prefix", "/home/a/.local/pipx/venvs/ck-adlc"), \
                mock.patch("ck.cli.shutil.which", side_effect=lambda n: f"/bin/{n}"):
            self.assertEqual([c[0] for c in cli._self_commands("x")], ["pipx", "uv"])

    def test_guard_skips_second_upgrade(self):
        with mock.patch.dict(os.environ, {cli.SELF_GUARD: "1"}), \
                mock.patch("ck.cli.subprocess.run") as run, \
                mock.patch("ck.cli.repo.git_root", return_value=None), mock.patch("sys.stdout"):
            cli.cmd_update(self.args())
        run.assert_not_called()

    def test_no_tool(self):
        code, calls = self.run_update(lambda n: None, {})
        self.assertEqual((code, calls), (1, []))


class ConfigRegressionTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def test_project_sets_its_own_module_sources_person_narrows(self):
        config.set_value(self.root, "modules.sources", '["path:../modules", "git:github.com/org/*"]', config.PROJECT)
        r = config.load(self.root)
        self.assertEqual(r.value("modules.sources"), ["path:../modules", "git:github.com/org/*"])
        with self.assertRaises(config.ConfigError):
            config.set_value(self.root, "modules.sources", '["path:/tmp/x"]', config.PERSON)
        config.set_value(self.root, "modules.sources", '["git:github.com/org/a"]', config.PERSON)
        self.assertEqual(config.load(self.root).value("modules.sources"), ["git:github.com/org/a"])

    def test_person_without_project_cannot_widen_core_default(self):
        write(self.home / "config.json", {"modules": {"sources": ["path:/tmp/x"]}})
        self.assertEqual(config.load(self.root).value("modules.sources"), [])

    def test_glob_in_lower_layer_cannot_widen(self):
        self.assertEqual(config.narrow(["claude-sonnet-4-?"], ["claude-sonnet-4-*"]), ([], ["claude-sonnet-4-*"]))
        self.assertEqual(config.narrow(["claude-*"], ["claude-*", "claude-opus"]), (["claude-*", "claude-opus"], []))

    def test_lock_on_part_of_object_key(self):
        write(self.root / "adlc.config.json", {"locked": ["models.tiers.claude"],
                                               "models": {"tiers": {"claude": {"fast": "haiku"}}}})
        write(self.home / "config.json", {"models": {"tiers": {"claude": {"fast": "opus"}, "codex": {"fast": "x"}}}})
        r = config.load(self.root)
        self.assertEqual(r.value("models.tiers"), {"claude": {"fast": "haiku"}, "codex": {"fast": "x"}})
        self.assertIn(("models.tiers.claude", "locked"), {(i.key, i.kind) for i in r.issues})
        with self.assertRaises(config.ConfigError) as cm:
            config.set_value(self.root, "models.tiers", '{"claude": {"fast": "opus"}}', config.PERSON_REPO)
        self.assertIn("models.tiers.claude", str(cm.exception))
        config.set_value(self.root, "models.tiers", '{"gemini": {"fast": "flash"}}', config.PERSON_REPO)

    def test_versions_with_pep440_suffixes(self):
        self.assertEqual(migrations.vtuple("0.2.0rc1"), (0, 2, 0))
        self.assertEqual(migrations.vtuple("0.2.0.dev1"), (0, 2, 0))
        self.assertEqual(migrations.vtuple("v1.2.3-rc.1+b"), (1, 2, 3))
        self.assertEqual(migrations.vtuple("x"), (0,))
        reg = [("0.2.0", "a", lambda r, d: [])]
        self.assertEqual(len(migrations.pending("0.1.0", "0.2.0rc1", reg)), 1)

    def test_invalid_utf8_config_is_clear_error(self):
        # deliberately a Polish letter outside UTF-8
        (self.root / "adlc.config.json").write_bytes("{\"language\": \"ż\"}".encode("cp1250"))
        r = self.ck(self.root, "config")
        self.assertEqual(r.returncode, 1)
        self.assertIn("UTF-8", r.stderr)


if __name__ == "__main__":
    unittest.main()
