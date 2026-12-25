"""The state of the sandbox of each tool: `ck info` and `ck install` only read it. Everything of this
computer is replaced: the home directory, the variables, the files of the administrator, the system and the
programs in PATH."""

import contextlib
import io
import json
import os
import re
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import SRC, TempDirMixin, git, make_repo

from ck import cli, info, repo, system

try:
    from ck import sandbox
except ImportError:             # the version before this feature: a clear message instead of an import error
    sandbox = None

ALL = ["claude", "codex", "gemini", "copilot"]
LOCAL, SHARED = ".claude/settings.local.json", ".claude/settings.json"
SECRET = "-".join(("sk", "NOT", "A", "REAL", "KEY"))     # from parts, or the secret scan stops the commit
WHICH = shutil.which


def sysinfo(name: str = "linux", wsl: bool = False) -> system.SystemInfo:
    return system.SystemInfo(os=name, wsl=wsl, python="3.10", machine="x86_64")


class Base(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(TempDirMixin.tearDown, self)
        self.assertIsNotNone(sandbox, "ck does not know the state of the sandbox")
        self.user, self.etc = self.base / "user", self.base / "etc"
        self.root = repo.git_root(make_repo(self.base, "repo"))
        table = {s: {a: str(self.etc / a / Path(p).name) for a, p in files.items()}
                 for s, files in sandbox.MANAGED.items()}
        self.start(mock.patch.dict(os.environ, {"CK_TOOLS_HOME": str(self.user), "CK_NO_UPDATE_CHECK": "1"}))
        self.start(mock.patch.object(sandbox, "MANAGED", table))
        self.programs = {"bwrap", "socat"}
        self.start(mock.patch("shutil.which", side_effect=lambda name, *a, **k:
                              (f"/bin/{name}" if name in self.programs else None) if name in ("bwrap", "socat")
                              else WHICH(name, *a, **k)))

    def tearDown(self):
        pass                    # the cleanup from setUp does it, also when setUp fails

    def start(self, patch):
        patch.start()
        self.addCleanup(patch.stop)

    def clean(self):
        for folder in (self.user, self.etc, *(self.root / f".{t}" for t in ("claude", "codex", "gemini", "copilot"))):
            shutil.rmtree(folder, ignore_errors=True)

    @staticmethod
    def put(path: Path, content) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")

    def trust(self, trusted: bool = True) -> None:
        self.put(self.user / ".claude.json", {"projects": {str(self.root): {"hasTrustDialogAccepted": trusted}}})
        self.put(self.user / ".gemini/trustedFolders.json",
                 {str(self.root): "TRUST_FOLDER" if trusted else "DO_NOT_TRUST"})

    def codex(self, text: str = "", trusted: bool = True) -> None:
        """The user's config.toml, which also holds the trust."""
        level = "trusted" if trusted else "untrusted"
        self.put(self.user / ".codex/config.toml",
                 f"{text}\n[projects.'{self.root.as_posix()}']\ntrust_level = \"{level}\"\n")

    def state(self, adapter: str, name: str = "linux", wsl: bool = False):
        return sandbox.states(self.root, [adapter], sysinfo(name, wsl))[0]

    def check(self, adapter: str, state: str, source: str, name: str = "linux"):
        got = self.state(adapter, name)
        self.assertEqual((got.state, got.source.replace("\\", "/")), (state, source.replace("\\", "/")), got)
        self.assertTrue(got.reason)
        return got

    def run_ck(self, *args) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch("ck.repo.git_root", return_value=self.root), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            code = cli.main(list(args))
        return code, out.getvalue()


class StateTest(Base):
    """Requirement 1."""

    def json_places(self, adapter: str) -> dict:
        """source -> path, in the order of the tool."""
        if adapter == "claude":
            managed = self.etc / "claude/managed-settings.json"
            return {str(managed): managed, LOCAL: self.root / LOCAL, SHARED: self.root / SHARED,
                    "~/.claude/settings.json": self.user / ".claude/settings.json"}
        if adapter == "gemini":
            managed = self.etc / "gemini/settings.json"
            return {str(managed): managed, ".gemini/settings.json": self.root / ".gemini/settings.json",
                    "~/.gemini/settings.json": self.user / ".gemini/settings.json"}
        return {"~/.copilot/settings.json": self.user / ".copilot/settings.json"}

    def test_each_value_in_each_place(self):
        # pairs, because 1 and True would be the same key of a dict
        values = {"claude": [(True, "on"), (False, "off"), ("true", "unknown"), (1, "unknown"), (None, "unknown")],
                  "copilot": [(True, "on"), (False, "off"), ("on", "unknown"), (1, "unknown")],
                  "gemini": [(True, "on"), (False, "off"), *((v, "on") for v in ("docker", "podman", "sandbox-exec",
                             "runsc", "lxc")), ("true", "unknown"), ("my-box", "unknown"), (1, "unknown")]}
        for adapter, words in values.items():
            section, key = ("tools", "sandbox") if adapter == "gemini" else ("sandbox", "enabled")
            for source, path in self.json_places(adapter).items():
                for value, want in words:
                    with self.subTest(adapter=adapter, source=source, value=value):
                        self.clean()
                        self.trust()
                        self.put(path, {section: {key: value}})
                        self.check(adapter, want, source)
                for bad in ("{", "[]", '{"%s": []}' % section, '{"%s": true}' % section, "[" * 100_000):
                    with self.subTest(adapter=adapter, source=source, bad=bad[:20]):
                        self.clean()
                        self.trust()
                        self.put(path, bad)
                        self.check(adapter, "unknown", source)

    def test_the_first_place_decides(self):
        for adapter in ("claude", "gemini"):
            places = list(self.json_places(adapter).items())
            section, key = ("tools", "sandbox") if adapter == "gemini" else ("sandbox", "enabled")
            for (source, first), (_, second) in zip(places, places[1:]):
                for value, want in ((True, "on"), (False, "off")):
                    with self.subTest(adapter=adapter, source=source, value=value):
                        self.clean()
                        self.trust()
                        self.put(first, {section: {key: value}})
                        self.put(second, {section: {key: not value}})
                        self.check(adapter, want, source)
                        self.put(second, "{")
                        self.check(adapter, want, source)
                        self.put(first, {section: {"other": 1}})
                        self.put(second, {section: {key: value}})
                        self.assertEqual(self.state(adapter).state, want)

    def test_nothing_is_set(self):
        for name in ("linux", "macos", "windows"):
            for adapter in ("claude", "gemini", "copilot"):
                self.check(adapter, "off", "default", name)
            self.check("codex", "unknown", "default", name)
        self.codex()
        self.check("codex", "on", "default", "linux")
        self.assertEqual(self.state("codex", wsl=True).state, "on")
        self.check("codex", "unknown", "default", "macos")
        self.check("codex", "unknown", "default", "windows")
        self.codex(trusted=False)
        self.check("codex", "unknown", "default", "linux")

    def test_a_file_that_cannot_be_read(self):
        (self.user / ".claude/settings.json").mkdir(parents=True)
        self.check("claude", "unknown", "~/.claude/settings.json")

    def test_a_project_file_needs_the_trust_of_the_tool(self):
        files = {"claude": [(LOCAL, '{"sandbox": {"enabled": %s}}'), (SHARED, '{"sandbox": {"enabled": %s}}')],
                 "gemini": [(".gemini/settings.json", '{"tools": {"sandbox": %s}}')]}
        for adapter, places in files.items():
            for rel, text in places:
                for value in ("true", "false"):
                    with self.subTest(rel=rel, value=value):
                        self.clean()
                        self.put(self.root / rel, text % value)
                        self.assertIn("does not know whether the repo is trusted",
                                      self.check(adapter, "unknown", rel).reason)
                        self.trust(False)
                        self.assertIn("the repo is not trusted", self.check(adapter, "unknown", rel).reason)
                        self.trust()
                        self.check(adapter, "on" if value == "true" else "off", rel)
        rel = ".codex/config.toml"
        self.put(self.root / rel, 'sandbox_mode = "read-only"\n')
        self.assertIn("does not know whether", self.check("codex", "unknown", rel).reason)
        self.codex(trusted=False)
        self.assertIn("the repo is not trusted", self.check("codex", "unknown", rel).reason)
        self.codex()
        self.check("codex", "on", rel)

    def test_a_project_file_of_copilot_does_not_count(self):
        self.put(self.root / ".copilot/settings.json", {"sandbox": {"enabled": True}})
        self.put(self.root / ".github/copilot/settings.json", {"sandbox": {"enabled": True}})
        self.check("copilot", "off", "default")

    def test_the_managed_folder_of_claude(self):
        base, folder = self.etc / "claude/managed-settings.json", self.etc / "claude/managed-settings.d"
        self.put(self.user / ".claude/settings.json", {"sandbox": {"enabled": False}})
        self.put(base, {"sandbox": {"enabled": False}})
        self.put(folder / "10-a.json", {"sandbox": {"enabled": True}})
        self.put(folder / "20-b.json", {"model": "x"})
        self.put(folder / "30-c.txt", "{")
        self.put(folder / ".40-d.json", "{")
        self.check("claude", "on", str(folder / "10-a.json"))
        self.put(folder / "20-b.json", {"sandbox": {"enabled": False}})
        self.check("claude", "off", str(folder / "20-b.json"))
        base.unlink()
        self.check("claude", "off", str(folder / "20-b.json"))
        self.put(folder / "05.json", "{")
        self.check("claude", "unknown", str(folder / "05.json"))

    def test_the_variable_of_gemini(self):
        self.put(self.etc / "gemini/settings.json", {"tools": {"sandbox": False}})
        for value, want in {"true": "on", "false": "off", "docker": "on", "podman": "on", "sandbox-exec": "on",
                            "runsc": "on", "lxc": "on", "1": "unknown", "my-box": "unknown"}.items():
            with self.subTest(value=value), mock.patch.dict(os.environ, {"GEMINI_SANDBOX": value}):
                self.check("gemini", want, "GEMINI_SANDBOX")
        with mock.patch.dict(os.environ, {"GEMINI_SANDBOX": ""}):
            self.check("gemini", "off", str(self.etc / "gemini/settings.json"))

    def test_codex(self):
        rel, user, admin = ".codex/config.toml", "~/.codex/config.toml", self.etc / "codex/config.toml"
        for mode, want in {'"read-only"': "on", '"workspace-write"': "on", '"danger-full-access"': "off",
                           '"new-mode"': "unknown", "true": "unknown", "1": "unknown"}.items():
            text = f"sandbox_mode = {mode}\n"
            with self.subTest(mode=mode):
                self.clean()
                self.codex()
                self.put(admin, text)
                self.check("codex", want, str(admin))
                self.codex(text)
                self.put(admin, 'sandbox_mode = "read-only"\n')
                self.check("codex", want, user)
                self.codex('sandbox_mode = "read-only"')
                self.put(self.root / rel, text)
                self.check("codex", want, rel)
        self.put(self.root / rel, "sandbox_mode = ")
        self.check("codex", "unknown", rel)

    def test_the_trust_of_codex_in_a_folder_above(self):
        """Only the entry of the repo itself counts, for the project file and for the default."""
        above = f"[projects.'{self.root.parent.as_posix()}']\ntrust_level = \"trusted\"\n"
        here = f"[projects.'{self.root.as_posix()}']\ntrust_level = \"untrusted\"\n"
        for own in ("", here):
            with self.subTest(own=own):
                self.clean()
                self.put(self.user / ".codex/config.toml", above + own)
                self.check("codex", "unknown", "default")
                self.put(self.root / ".codex/config.toml", 'sandbox_mode = "read-only"')
                self.check("codex", "unknown", ".codex/config.toml")

    def test_a_trust_file_of_another_shape(self):
        for text in ("projects = 'x'", "projects = ['x']", "[projects]\nx = 1", "x = " + "[" * 5000):
            with self.subTest(text=text[:20]):
                self.clean()
                self.put(self.user / ".codex/config.toml", text)
                self.assertEqual(self.state("codex").state, "unknown")
        for text in ('{"projects": ["x"]}', '{"projects": "x"}', '{"projects": ' + "[" * 100000):
            with self.subTest(text=text[:20]):
                self.clean()
                self.put(self.user / ".claude.json", text)
                self.put(self.root / SHARED, {"sandbox": {"enabled": True}})
                self.check("claude", "unknown", SHARED)

    def test_a_profile_of_codex_can_change_the_mode(self):
        rel, admin = ".codex/config.toml", self.etc / "codex/config.toml"
        mode = 'sandbox_mode = "workspace-write"\n'
        for extra in ('profile = "x"\n', 'default_permissions = "x"\n'):
            for place in (rel, "~/.codex/config.toml", str(admin)):
                with self.subTest(extra=extra, place=place):
                    self.clean()
                    self.codex(mode + (extra if place.startswith("~") else ""))
                    self.put(self.root / rel, mode + (extra if place == rel else ""))
                    self.put(admin, mode + (extra if place == str(admin) else ""))
                    self.check("codex", "unknown", place)
        self.clean()
        self.codex(mode)
        self.check("codex", "on", "~/.codex/config.toml")
        self.put(admin, "[")            # a profile could be in it
        self.check("codex", "unknown", str(admin))

    def test_variables_move_the_settings(self):
        moved = self.base / "moved"
        on = {"sandbox": {"enabled": True}}
        for adapter in ("claude", "copilot"):
            self.put(self.user / f".{adapter}/settings.json", {"sandbox": {"enabled": False}})
            self.put(moved / adapter / "settings.json", on)
        self.put(self.user / ".gemini/settings.json", {"tools": {"sandbox": False}})
        self.put(moved / "gemini/.gemini/settings.json", {"tools": {"sandbox": True}})
        self.codex('sandbox_mode = "danger-full-access"')
        self.put(moved / "codex/config.toml", 'sandbox_mode = "read-only"\n')
        for adapter, variable, name in (("claude", "CLAUDE_CONFIG_DIR", "settings.json"),
                                        ("codex", "CODEX_HOME", "config.toml"),
                                        ("gemini", "GEMINI_CLI_HOME", ".gemini/settings.json"),
                                        ("copilot", "COPILOT_HOME", "settings.json")):
            with self.subTest(variable=variable):
                self.assertEqual(self.state(adapter).state, "off")
                with mock.patch.dict(os.environ, {variable: str(moved / adapter)}):
                    self.check(adapter, "on", str(moved / adapter / name))
                with mock.patch.dict(os.environ, {variable: ""}):
                    self.assertEqual(self.state(adapter).state, "off")

    def test_the_trust_of_gemini_is_not_known_with_a_moved_home(self):
        self.trust()
        self.put(self.root / ".gemini/settings.json", {"tools": {"sandbox": True}})
        self.check("gemini", "on", ".gemini/settings.json")
        with mock.patch.dict(os.environ, {"GEMINI_CLI_HOME": str(self.user)}):
            self.assertIn("does not know whether", self.check("gemini", "unknown", ".gemini/settings.json").reason)


class ManagedPathsTest(unittest.TestCase):
    """Requirement 1: the real table, without reading any of its files."""

    def test_paths(self):
        self.assertIsNotNone(sandbox, "ck does not know the state of the sandbox")
        self.assertEqual(sandbox.MANAGED, {
            "linux": {"claude": "/etc/claude-code/managed-settings.json", "gemini": "/etc/gemini-cli/settings.json",
                      "codex": "/etc/codex/config.toml"},
            "macos": {"claude": "/Library/Application Support/ClaudeCode/managed-settings.json",
                      "gemini": "/Library/Application Support/GeminiCli/settings.json",
                      "codex": "/etc/codex/config.toml"},
            "windows": {"claude": "C:/Program Files/ClaudeCode/managed-settings.json",
                        "gemini": "C:/ProgramData/gemini-cli/settings.json"}})


class StartTest(Base):
    """Requirement 2."""

    def setUp(self):
        super().setUp()
        self.put(self.user / ".claude/settings.json", {"sandbox": {"enabled": True}})

    def warning(self, name: str = "linux", wsl: bool = False) -> str:
        """The warning of `ck info`, which does not change the exit code."""
        with mock.patch("ck.lifecycle.read_manifest", return_value={"adapters": ALL, "os": name}):
            data = info.diagnose(self.root, sysinfo(name, wsl))
        text = data["sandbox"][0]["warning"]
        self.assertEqual([w for w in data["warnings"] if "sandbox is on" in w], [text] if text else [])
        self.assertFalse([p for p in data["problems"] if "sandbox" in p])
        self.assertEqual([s["warning"] for s in data["sandbox"][1:]], ["", "", ""])
        return text

    def test_programs_on_linux_and_wsl(self):
        for wsl in (False, True):
            for there, lacking in (((), "bwrap and socat are"), (("bwrap",), "socat is"), (("socat",), "bwrap is")):
                self.programs = set(there)
                text = self.warning(wsl=wsl)
                self.assertIn(f"but {lacking} not in PATH", text, "no warning about the missing program")
                self.assertIn("runs commands without a sandbox", text)
                self.assertNotIn("does not start", text)
            self.programs = {"bwrap", "socat"}
            self.assertEqual(self.warning(wsl=wsl), "")

    def test_windows_and_macos(self):
        self.assertIn("does not work on Windows outside WSL2", self.warning("windows"))
        self.programs = set()
        self.assertEqual(self.warning("macos"), "")

    def test_fail_if_unavailable(self):
        self.programs = set()
        self.trust()
        fail = {"sandbox": {"failIfUnavailable": True}}
        for path in (self.root / LOCAL, self.root / SHARED, self.etc / "claude/managed-settings.json"):
            self.put(path, fail)            # another file than `enabled`
            text = self.warning()
            self.assertIn("Claude Code then does not start;", text)
            self.assertNotIn("without a sandbox", text)
            path.unlink()
        self.put(self.user / ".claude/settings.json", {"sandbox": {"enabled": True, "failIfUnavailable": True}})
        self.assertIn("then does not start;", self.warning())
        self.put(self.root / LOCAL, {"sandbox": {"failIfUnavailable": False}})
        self.assertIn("then runs commands without a sandbox;", self.warning())

    def assert_both(self):
        self.assertIn("runs commands without a sandbox or does not start", self.warning())

    def test_fail_if_unavailable_in_a_damaged_file(self):
        self.programs = set()
        self.put(self.etc / "claude/managed-settings.json", {"sandbox": {"enabled": True}})
        self.put(self.root / LOCAL, "{")
        self.assert_both()
        self.put(self.root / LOCAL, "{}")
        self.put(self.user / ".claude/settings.json", {"sandbox": {"failIfUnavailable": "yes"}})
        self.assert_both()

    def test_fail_if_unavailable_in_a_repo_that_is_not_trusted(self):
        self.programs = set()
        for rel in (LOCAL, SHARED):
            for value in (True, False):
                self.put(self.root / rel, {"sandbox": {"failIfUnavailable": value}})
                for trusted in (None, False):
                    (self.user / ".claude.json").unlink(missing_ok=True)
                    if trusted is not None:
                        self.trust(trusted)
                    self.assert_both()
            (self.root / rel).unlink()

    def test_no_warning_for_off_and_unknown(self):
        self.programs = set()
        for text in ('{"sandbox": {"enabled": false}}', "{}", "{"):
            self.put(self.user / ".claude/settings.json", text)
            for name in ("linux", "windows"):
                self.assertEqual(self.warning(name), "")


class InfoTest(Base):
    """Requirement 3."""

    def install(self, adapters: str = ",".join(ALL)) -> None:
        self.assertEqual(self.run_ck("install", "--private", "--yes", "--adapter", adapters)[0], 0)

    def lines(self) -> list[str]:
        return [x for x in self.run_ck("info", "--offline")[1].splitlines() if x.startswith("sandbox:")]

    def test_the_line_and_json(self):
        self.install()
        self.put(self.user / ".claude/settings.json", {"sandbox": {"enabled": True}})
        self.put(self.root / ".codex/config.toml", 'sandbox_mode = "read-only"\n')
        self.codex(trusted=False)
        want = ("sandbox:  claude on in the settings (~/.claude/settings.json), "
                "codex unknown (the repo is not trusted), gemini off in the settings (default), "
                "copilot off in the settings (default)"
                "; ck does not see whether it started")
        self.assertEqual(self.lines(), [want], "no line about the sandbox in ck info")
        data = json.loads(self.run_ck("info", "--offline", "--json")[1])
        self.assertEqual([r["adapter"] for r in data["sandbox"]], ALL)
        self.assertEqual([r["state"] for r in data["sandbox"]], ["on", "unknown", "off", "off"])
        for row in data["sandbox"]:
            self.assertEqual(set(row), {"adapter", "state", "source", "reason", "warning"})

    def test_off_and_unknown_are_no_warnings(self):
        self.install("claude,copilot")
        before = self.run_ck("info", "--offline", "--json")
        self.assertEqual(self.lines(), ["sandbox:  claude off in the settings (default), "
                                        "copilot off in the settings (default)"])
        self.put(self.user / ".claude/settings.json", "{")
        after = self.run_ck("info", "--offline", "--json")
        self.assertEqual(self.lines(), ["sandbox:  claude unknown (~/.claude/settings.json cannot be read or parsed), "
                                        "copilot off in the settings (default)"])
        self.assertEqual((before[0], after[0]), (0, 0))
        old, new = json.loads(before[1]), json.loads(after[1])
        self.assertEqual((old["problems"], old["warnings"]), (new["problems"], new["warnings"]))
        self.assertFalse([w for w in new["warnings"] if "sandbox" in w])

    def test_a_warning_keeps_the_exit_code(self):
        self.install("claude")
        self.put(self.user / ".claude/settings.json", {"sandbox": {"enabled": True}})
        self.programs = set()
        with mock.patch("ck.system.detect", return_value=sysinfo()):
            code, text = self.run_ck("info", "--offline")
        self.assertEqual(code, 0, text)
        self.assertIn("⚠ claude: the sandbox is on in the settings, but bwrap and socat are not in PATH", text)

    def test_without_ck_in_the_repo(self):
        self.assertEqual(self.lines(), [])
        self.assertNotIn("sandbox", json.loads(self.run_ck("info", "--offline", "--json")[1]))

    def test_no_other_value_is_printed(self):
        self.install()
        good = {"sandbox": {"enabled": SECRET, "key": SECRET}, "tools": {"sandbox": SECRET}, "env": {"TOKEN": SECRET}}
        for content in (good, '{"sandbox": {"enabled": "%s", ' % SECRET):
            for tool in ("claude", "gemini", "copilot"):
                self.put(self.user / f".{tool}/settings.json", content)
            for text in (f'sandbox_mode = "{SECRET}"\nkey = "{SECRET}"', f'sandbox_mode = {SECRET}'):
                self.codex(text)
                for args in (("info", "--offline"), ("info", "--offline", "--json"), ("install",),
                             ("install", "--json")):
                    out = self.run_ck(*args)[1]
                    self.assertIn("cannot be read or parsed" if content is not good else "does not know", out)
                    self.assertNotIn(SECRET, out)
        with mock.patch.dict(os.environ, {"GEMINI_SANDBOX": SECRET}):
            self.assertNotIn(SECRET, self.run_ck("info", "--offline", "--json")[1])


class InstallTest(Base):
    """Requirement 4."""

    def install(self, adapters: str = ",".join(ALL), *args) -> list[str]:
        code, self.text = self.run_ck("install", "--private", "--yes", "--adapter", adapters, *args)
        self.assertEqual(code, 0, self.text)
        return [x for x in self.text.splitlines() if x.startswith(("Sandbox of", "What the sandbox"))]

    def files(self) -> dict:
        return {p.relative_to(self.user).as_posix(): p.read_bytes() for p in self.user.rglob("*") if p.is_file()}

    def test_off_by_default(self):
        lines = self.install()
        self.assertEqual(len(lines), 5, "ck install does not say how to turn the sandbox on")
        claude, codex, gemini, copilot, link = lines
        self.assertIn("/sandbox in Claude Code (Linux and WSL2 need bubblewrap and socat, on Windows only in WSL2)",
                      claude)
        self.assertIn('nothing is set', codex)
        self.assertIn('sandbox_mode = "workspace-write" in ~/.codex/config.toml', codex)
        self.assertIn('"tools": {"sandbox": true} in ~/.gemini/settings.json', gemini)
        self.assertIn("/sandbox enable", copilot)
        self.assertIn(sandbox.DOCS, link)

    def test_off_in_a_file_and_in_a_variable(self):
        self.put(self.user / ".claude/settings.json", {"sandbox": {"enabled": False}})
        self.codex('sandbox_mode = "danger-full-access"')
        with mock.patch.dict(os.environ, {"GEMINI_SANDBOX": "false"}):
            lines = self.install("claude,codex,gemini")
        for line, source in zip(lines, ("~/.claude/settings.json", "~/.codex/config.toml", "GEMINI_SANDBOX")):
            self.assertIn(f"off: {source} turns it off and has to change first", line)

    def test_unknown(self):
        self.put(self.user / ".claude/settings.json", "{")
        self.codex('profile = "x"')
        lines = self.install("claude,codex")
        self.assertIn("unknown (~/.claude/settings.json cannot be read or parsed)", lines[0])
        self.assertIn("unknown (a profile or default_permissions in ~/.codex/config.toml", lines[1])
        self.assertNotIn("workspace-write", lines[1])

    def test_a_damaged_trust_file_does_not_stop_the_install(self):
        self.put(self.user / ".codex/config.toml", "projects = 'x'")
        self.assertEqual(len(self.install("codex")), 2)
        self.assertEqual(self.run_ck("info", "--offline")[0], 0)

    def test_all_on(self):
        self.put(self.user / ".claude/settings.json", {"sandbox": {"enabled": True}})
        self.codex('sandbox_mode = "workspace-write"')
        self.assertEqual(self.install("claude,codex"), [])
        self.assertNotIn(sandbox.DOCS, self.text)
        self.assertEqual(len(self.install("claude,copilot")), 2)

    def test_json_and_dry_run(self):
        self.assertEqual(self.install("claude", "--dry-run"), [])
        self.install("claude", "--dry-run", "--json")
        self.assertNotIn("sandbox", json.loads(self.text))
        self.install("claude,copilot", "--json")
        data = json.loads(self.text)
        self.assertEqual([(r["adapter"], r["state"]) for r in data["sandbox"]], [("claude", "off"), ("copilot", "off")])

    def test_also_with_files_left_unchanged(self):
        self.put(self.root / ".claude/commands/ck.md", "mine\n")
        code, text = self.run_ck("install", "--private", "--yes", "--adapter", "claude")
        self.assertEqual(code, 1, text)
        self.assertIn("Sandbox of claude: off by default", text)

    def test_not_in_update(self):
        self.install("claude")
        code, text = self.run_ck("update")
        self.assertEqual(code, 0, text)
        self.assertNotIn("andbox", text)

    def test_no_setting_changes(self):
        self.trust()
        self.codex()
        self.put(self.user / ".claude/settings.json", {"model": "x"})
        self.put(self.user / ".copilot/settings.json", {})
        before = self.files()
        self.install()
        self.assertEqual(self.files(), before)
        for folder in (".claude", ".codex", ".gemini", ".github"):
            for path in (self.root / folder).rglob("*.json"):
                self.assertNotIn('"sandbox"', path.read_text(encoding="utf-8"), path)
        self.assertFalse((self.root / ".codex/config.toml").exists())
        self.assertEqual(git(self.root, "status", "--porcelain").stdout, "")

    def test_the_link_leads_to_a_table_with_every_tool(self):
        self.assertTrue(sandbox.DOCS.startswith("https://github.com/"))
        page, _, anchor = sandbox.DOCS.partition("#")
        text = (SRC.parent / page.partition("/blob/main/")[2]).read_text(encoding="utf-8")
        slugs = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-"): h for h in re.findall(r"(?m)^#+ (.+)$", text)}
        self.assertIn(anchor, slugs)
        section = re.split(r"(?m)^## ", text.partition(f" {slugs[anchor]}\n")[2])[0]
        for tool in ("Claude Code", "Codex", "Gemini CLI", "Copilot CLI"):
            self.assertRegex(section, rf"(?m)^\| {tool} \|")


if __name__ == "__main__":
    unittest.main()
