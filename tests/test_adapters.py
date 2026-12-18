"""Adaptery narzędzi (Faza 3): kształt plików komend, scalanie ustawień narzędzi tylko z naszymi wpisami,
wskaźniki do AGENTS.md i odinstalowanie, po którym pliki człowieka zostają co do bajtu."""

import json
import unittest

from helpers import TempDirMixin, git, leftovers, make_repo, status

from ck import adapters, formats, lifecycle

ALL = "claude,codex,gemini,copilot"
USER_SETTINGS = {"permissions": {"allow": ["Bash(npm test)"]},
                 "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "./mine.sh"}]}]}}


class AdapterFilesTest(unittest.TestCase):
    def test_command_files_parse_for_every_adapter(self):
        for name in adapters.ADAPTERS:
            with self.subTest(adapter=name):
                files = adapters.command_files(name)
                self.assertEqual(len(files), 2)
                for rel, data in files.items():
                    text = data.decode("utf-8")
                    self.assertNotIn("{{commands}}", text)
                    if rel.endswith(".toml"):
                        doc = formats.load_toml(text)
                        self.assertTrue(doc["description"].startswith("ck-adlc"))
                        self.assertIn("{{args}}", doc["prompt"])
                    else:
                        front, body = formats.split_frontmatter(text)
                        self.assertTrue(front["description"].startswith("ck-adlc"))
                        self.assertTrue(body.strip())
                    if name in ("claude", "copilot"):
                        self.assertIn("$ARGUMENTS", text)

    def test_invocation_names_follow_each_tool(self):
        self.assertEqual(adapters.invocation("claude", "help"), "/ck:help")
        self.assertEqual(adapters.invocation("gemini", "help"), "/ck:help")
        self.assertEqual(adapters.invocation("codex", "help"), "$ck:help")
        self.assertEqual(adapters.invocation("copilot", "help"), "/ck-help")
        self.assertEqual(adapters.invocation("codex", "ck"), "$ck")

    def test_hook_merge_keeps_foreign_entries_and_is_idempotent(self):
        data = json.loads(json.dumps(USER_SETTINGS))
        once = adapters.add_hooks(data, "PreToolUse", adapters._claude_groups())
        twice = adapters.add_hooks(json.loads(json.dumps(once)), "PreToolUse", adapters._claude_groups())
        self.assertEqual(once, twice)
        self.assertEqual(adapters.strip_hooks(twice, "PreToolUse"), USER_SETTINGS)

    def test_gemini_context_restores_original_shape(self):
        m = adapters.gemini_merge()
        for original in ({}, {"context": {"fileName": "NOTES.md"}}, {"context": {"fileName": ["A.md", "AGENTS.md"]}}):
            with self.subTest(original=original):
                st: dict = {}
                merged = m.apply(json.loads(json.dumps(original)), st)
                self.assertIn("AGENTS.md", merged["context"]["fileName"])
                self.assertEqual(m.strip(merged, st), original)

    def test_copilot_hooks_only_for_team_or_without_claude(self):
        skills = {}
        self.assertIn(adapters.COPILOT_HOOKS, adapters.files(["copilot"], skills, "private"))
        self.assertNotIn(adapters.COPILOT_HOOKS, adapters.files(["claude", "copilot"], skills, "private"))
        self.assertIn(adapters.COPILOT_HOOKS, adapters.files(["claude", "copilot"], skills, "shared"))
        self.assertEqual(adapters.shared_files(["copilot"], "shared"), {adapters.COPILOT_HOOKS})
        self.assertEqual(adapters.shared_files(["copilot"], "private"), set())


class AdapterLifecycleTest(TempDirMixin, unittest.TestCase):
    def ok(self, root, *args):
        r = self.ck(root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def snapshot(self, root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and ".git" not in p.relative_to(root).parts}

    def test_private_install_of_all_adapters_is_invisible_and_reversible(self):
        root = make_repo(self.base, "r", {"README.md": "# r\n"})
        before = self.snapshot(root)
        self.ok(root, "install", "--yes", "--adapter", ALL)
        self.assertEqual(status(root), "")
        for rel in (".claude/commands/ck.md", ".claude/commands/ck/help.md", ".claude/settings.local.json",
                    ".codex/skills/ck/SKILL.md", ".codex/hooks.json", ".gemini/commands/ck.toml",
                    ".gemini/settings.json", ".github/skills/ck-help/SKILL.md", "CLAUDE.md"):
            self.assertTrue((root / rel).is_file(), rel)
        self.assertFalse((root / adapters.COPILOT_HOOKS).exists())        # claude jest włączony, tryb prywatny
        settings = json.loads((root / ".claude/settings.local.json").read_text("utf-8"))
        commands = [h["command"] for g in settings["hooks"]["PreToolUse"] for h in g["hooks"]]
        self.assertTrue(all(c.startswith("ck guard") for c in commands))
        self.ok(root, "update")
        self.assertEqual(status(root), "")
        self.ok(root, "uninstall")
        self.assertEqual(leftovers(root), "")
        self.assertEqual(self.snapshot(root), before)

    def test_existing_user_settings_survive_install_and_uninstall_byte_exact(self):
        root = make_repo(self.base, "r", {"README.md": "# r\n"})
        raw = json.dumps(USER_SETTINGS, indent=4).encode("utf-8") + b"\n"
        (root / ".claude").mkdir()
        (root / ".claude/settings.local.json").write_bytes(raw)
        self.ok(root, "install", "--yes", "--adapter", "claude")
        data = json.loads((root / ".claude/settings.local.json").read_text("utf-8"))
        self.assertEqual(data["permissions"], USER_SETTINGS["permissions"])
        commands = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
        self.assertIn("./mine.sh", commands)
        self.assertTrue(any(c.startswith("ck guard bash") for c in commands))
        self.ok(root, "uninstall")
        self.assertEqual((root / ".claude/settings.local.json").read_bytes(), raw)

    def test_tracked_tool_settings_are_merged_only_in_shared_mode(self):
        raw = b'{"theme": "dark"}\n'
        root = make_repo(self.base, "r", {"README.md": "# r\n", ".gemini/settings.json": raw})
        r = self.ok(root, "install", "--yes", "--adapter", "gemini")
        self.assertEqual((root / ".gemini/settings.json").read_bytes(), raw)
        self.assertIn(".gemini/settings.json", r.stdout)                  # notatka: plik w repo, tryb prywatny
        self.assertEqual(status(root), "")
        r = self.ok(root, "install", "--yes", "--shared", "--adapter", "gemini,copilot")
        data = json.loads((root / ".gemini/settings.json").read_text("utf-8"))
        self.assertEqual(data["theme"], "dark")
        self.assertIn("AGENTS.md", data["context"]["fileName"])
        self.assertIn(".gemini/settings.json", r.stdout.split("dodaj do commita", 1)[1])
        self.assertIn(adapters.COPILOT_HOOKS, r.stdout.split("dodaj do commita", 1)[1])
        self.assertIn(" M .gemini/settings.json", status(root))
        self.assertIn("?? .github/hooks/ck.json", status(root))
        self.ok(root, "uninstall")
        self.assertEqual((root / ".gemini/settings.json").read_bytes(), raw)
        self.assertEqual(leftovers(root), "")

    def test_pointer_respects_existing_and_tracked_claude_md(self):
        root = make_repo(self.base, "r", {"README.md": "# r\n", "CLAUDE.md": "# Zespół\n"})
        self.ok(root, "install", "--yes", "--adapter", "claude")
        self.assertEqual((root / "CLAUDE.md").read_text("utf-8"), "# Zespół\n")
        self.assertIn("@AGENTS.md", (root / "CLAUDE.local.md").read_text("utf-8"))
        self.assertEqual(status(root), "")
        self.ok(root, "uninstall")
        self.assertEqual(leftovers(root), "")

        other = make_repo(self.base, "o", {"README.md": "# o\n", "CLAUDE.md": "Patrz @AGENTS.md\n"})
        self.ok(other, "install", "--yes", "--shared", "--adapter", "claude")
        self.assertEqual((other / "CLAUDE.md").read_text("utf-8"), "Patrz @AGENTS.md\n")
        self.assertFalse((other / "CLAUDE.local.md").exists())

    def test_dropping_an_adapter_removes_its_files(self):
        root = make_repo(self.base, "r", {"README.md": "# r\n"})
        self.ok(root, "install", "--yes", "--adapter", "claude,gemini")
        self.assertTrue((root / ".gemini/commands/ck.toml").is_file())
        self.ok(root, "install", "--yes", "--adapter", "claude")
        self.assertFalse((root / ".gemini").exists())
        self.assertTrue((root / ".claude/commands/ck.md").is_file())
        self.assertEqual(status(root), "")
        self.ok(root, "uninstall")
        self.assertEqual(leftovers(root), "")

    def test_info_reports_tool_trust(self):
        root = make_repo(self.base, "r", {"README.md": "# r\n"})
        self.ok(root, "install", "--yes", "--adapter", ALL)
        info = json.loads(self.ck(root, "info", "--json").stdout)
        self.assertEqual(set(info["trust"].values()), {"unknown"})
        user = self.home / "user"
        (user / ".codex").mkdir(parents=True)
        (user / ".gemini").mkdir()
        (user / ".claude.json").write_text(json.dumps({"projects": {str(root): {"hasTrustDialogAccepted": True}}}),
                                           encoding="utf-8")
        (user / ".codex/config.toml").write_text(f'[projects."{root.as_posix()}"]\ntrust_level = "untrusted"\n',
                                                 encoding="utf-8")
        (user / ".gemini/trustedFolders.json").write_text(json.dumps({str(self.base): "TRUST_FOLDER"}),
                                                          encoding="utf-8")
        r = self.ck(root, "info", "--json")
        info = json.loads(r.stdout)
        self.assertEqual(info["trust"], {"claude": "trusted", "codex": "untrusted", "gemini": "trusted",
                                         "copilot": "unknown"})
        self.assertTrue(any(w.startswith("codex nie ufa") for w in info["warnings"]))
        self.assertIn("codex (BEZ zaufania)", self.ck(root, "info").stdout)

    def test_manifest_records_merges_and_pointers(self):
        root = make_repo(self.base, "r", {"README.md": "# r\n"})
        self.ok(root, "install", "--yes", "--adapter", "claude,codex")
        m = json.loads((root / lifecycle.MANIFEST).read_text("utf-8"))
        self.assertIn(".claude/settings.local.json", m["merges"])
        self.assertIn(".codex/hooks.json", m["merges"])
        self.assertIn("CLAUDE.md", m["pointers"])
        git(root, "status")


if __name__ == "__main__":
    unittest.main()
