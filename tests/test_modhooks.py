"""Module hooks (ADR-0011): `provides.hooks`, `ck hook stop|pre-tool`, round limit, script checksums, entries
in the settings of four tools. The test module is in the repo and is added by path (as in conformance)."""

import json
import os
import shutil
import subprocess
import sys
import unittest

from helpers import SRC, TempDirMixin, git, leftovers, make_repo

from ck import adapters, modhooks, modules

STOP = """import json, sys
from pathlib import Path
data = json.load(sys.stdin)
root = Path(data["root"])
with open(root / ".git" / "gate-input.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(data) + "\\n")
if (root / "RED").exists():
    print(json.dumps({"block": True, "reason": "tests are red (file RED)"}))
elif (root / "ESCALATE").exists():
    print(json.dumps({"escalate": True, "reason": "a human decision is needed"}))
elif (root / "CRASH").exists():
    raise SystemExit("hook crash")
elif (root / "SUBJECTS").exists():
    print(json.dumps({"block": True, "kind": "demo", "reason": "r",
                      "subjects": json.loads((root / "SUBJECTS").read_text(encoding="utf-8"))}))
"""
SCOPE = """import json, sys
data = json.load(sys.stdin)
if any("forbidden" in p for p in data.get("paths") or []) or "forbidden" in data.get("command", ""):
    print(json.dumps({"block": True, "reason": "outside the task scope"}))
"""
MANIFEST = {"name": "module-gate", "version": "0.1.0", "type": "workflow", "core": ">=0.0.1 <1.0",
            "requires": [], "permissions": {"network": False, "env": []},
            "provides": {"hooks": [{"event": "stop", "run": "hooks/stop.py", "timeoutSec": 20},
                                   {"event": "pre-tool", "tools": ["write", "shell"], "run": "hooks/scope.py",
                                    "timeoutSec": 10}]}}
ALL = "claude,codex,gemini,copilot"


def module_files(manifest=None) -> dict[str, bytes]:
    return {"ck-module.json": json.dumps(manifest or MANIFEST).encode(), "hooks/stop.py": STOP.encode(),
            "hooks/scope.py": SCOPE.encode()}


class HookFormatTest(unittest.TestCase):
    def validate(self, hooks):
        m = dict(MANIFEST, provides={"hooks": hooks})
        return modules.validate(module_files(m))

    def test_valid_hooks_are_normalized(self):
        mod = modules.validate(module_files())
        self.assertEqual(mod.hooks, [
            {"event": "stop", "tools": [], "run": "hooks/stop.py", "timeoutSec": 20},
            {"event": "pre-tool", "tools": ["shell", "write"], "run": "hooks/scope.py", "timeoutSec": 10}])

    def test_bad_hooks_are_rejected(self):
        cases = {
            "event 'finish'": [{"event": "finish", "run": "hooks/stop.py"}],
            "run 'hooks/missing.py'": [{"event": "stop", "run": "hooks/missing.py"}],
            "run 'stop.sh'": [{"event": "stop", "run": "stop.sh"}],
            "tools: a non-empty": [{"event": "pre-tool", "run": "hooks/scope.py"}],
            "tools only for pre-tool": [{"event": "stop", "run": "hooks/stop.py", "tools": ["shell"]}],
            "timeoutSec": [{"event": "stop", "run": "hooks/stop.py", "timeoutSec": 0}],
            "unknown fields": [{"event": "stop", "run": "hooks/stop.py", "shell": "bash"}],
            "tools: (agent later)": [{"event": "pre-tool", "run": "hooks/scope.py", "tools": ["agent"]}],
        }
        for needle, hooks in cases.items():
            with self.subTest(needle):
                with self.assertRaises(modules.ModuleError) as e:
                    self.validate(hooks)
                self.assertIn(needle.split()[0], str(e.exception))


class AdapterEventsTest(unittest.TestCase):
    EVENTS = adapters.hook_events([{"event": "stop", "timeoutSec": 20},
                                   {"event": "pre-tool", "tools": ["write"], "timeoutSec": 10}])

    def test_events_sum_timeouts(self):
        self.assertEqual(self.EVENTS["stop"]["timeout"], 25)
        self.assertEqual(self.EVENTS["pre-tool"], {"kinds": {"write"}, "timeout": 15})

    def test_gemini_uses_milliseconds_and_after_agent(self):
        g = adapters.module_groups("gemini", self.EVENTS)
        self.assertEqual(g["AfterAgent"][0]["hooks"][0]["timeout"], 25000)
        self.assertEqual(g["BeforeTool"][0]["matcher"], "^(write_file|replace)$")

    def test_codex_has_no_read_matcher(self):
        self.assertEqual(modhooks.missing_kinds("codex", {"read", "write"}), ["read"])
        self.assertEqual(modhooks.matcher("codex", {"read"}), None)

    def test_copilot_agent_stop(self):
        h = adapters.copilot_hooks(self.EVENTS)["hooks"]
        self.assertEqual(h["agentStop"][0]["command"], "ck hook stop --host copilot")
        self.assertEqual(len(h["preToolUse"]), 3)
        self.assertEqual(adapters.copilot_hooks()["hooks"].keys(), {"preToolUse"})


class HookLifecycleTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "proj")
        mdir = self.root / "module-gate"
        for rel, data in module_files().items():
            (mdir / rel).parent.mkdir(parents=True, exist_ok=True)
            (mdir / rel).write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "module")

    def ok(self, *args):
        r = self.ck(self.root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def hook(self, event, data, host="claude"):
        env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=str(self.home))
        payload = {"cwd": str(self.root), "session_id": "s1", **data}
        return subprocess.run([sys.executable, "-m", "ck", "hook", event, "--host", host], cwd=self.root, env=env,
                              input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")

    def stop(self, active=False, host="claude"):
        r = self.hook("stop", {"stop_hook_active": active, "last_assistant_message": "done"}, host)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def installed(self):
        self.ok("install", "--yes", "--adapter", ALL)
        r = self.ok("module", "add", "./module-gate")
        return r

    def test_entries_in_every_tool_and_clean_removal(self):
        r = self.installed()
        self.assertIn("/hooks", r.stdout)                         # Codex: consent to the hooks again
        claude = json.loads((self.root / ".claude/settings.local.json").read_text("utf-8"))["hooks"]
        self.assertEqual(claude["Stop"][0]["hooks"][0]["command"], "ck hook stop --host claude")
        self.assertIn("ck guard bash", json.dumps(claude["PreToolUse"]))
        self.assertIn("ck hook pre-tool --host claude", json.dumps(claude["PreToolUse"]))
        codex = json.loads((self.root / ".codex/hooks.json").read_text("utf-8"))["hooks"]
        self.assertEqual(codex["Stop"][0]["hooks"][0]["timeout"], 25)
        gemini = json.loads((self.root / ".gemini/settings.json").read_text("utf-8"))["hooks"]
        self.assertEqual(gemini["AfterAgent"][0]["hooks"][0]["timeout"], 25000)
        # Copilot in private mode next to Claude reads .claude/settings.local.json (Stop in the VS Code format),
        # so .github/hooks/ck.json is not created (adapters.files).
        self.assertFalse((self.root / ".github/hooks/ck.json").exists())
        manifest = json.loads((self.root / ".ck-adlc/manifest.json").read_text("utf-8"))
        self.assertEqual([h["event"] for h in manifest["hooks"]], ["stop", "pre-tool"])

        self.ok("module", "remove", "module-gate")
        claude = json.loads((self.root / ".claude/settings.local.json").read_text("utf-8"))["hooks"]
        self.assertNotIn("Stop", claude)
        self.assertNotIn("ck hook", json.dumps(claude))
        self.assertIn("ck guard bash", json.dumps(claude))
        gemini = json.loads((self.root / ".gemini/settings.json").read_text("utf-8"))["hooks"]
        self.assertNotIn("AfterAgent", gemini)
        self.ok("uninstall")
        self.assertEqual(leftovers(self.root), "")

    def test_human_entries_survive(self):
        p = self.root / ".claude/settings.local.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "my-script"}]}]}}),
                     encoding="utf-8")
        self.installed()
        stop = json.loads(p.read_text("utf-8"))["hooks"]["Stop"]
        self.assertEqual([h["hooks"][0]["command"] for h in stop], ["my-script", "ck hook stop --host claude"])
        self.ok("module", "remove", "module-gate")
        stop = json.loads(p.read_text("utf-8"))["hooks"]["Stop"]
        self.assertEqual([h["hooks"][0]["command"] for h in stop], ["my-script"])

    def test_missing_installation_blocks_the_end_of_turn(self):
        self.ok("install", "--yes", "--shared", "--adapter", "claude")
        self.ok("module", "add", "./module-gate")
        gone = self.base / "gone"
        shutil.move(self.root / ".ck-adlc", gone)
        reply = self.stop()
        self.assertIsNotNone(reply, "turn ended without gates")
        self.assertIn("module-gate", reply["reason"])
        self.assertIn("ck install", reply["reason"])
        self.assertIsNone(self.stop(active=True))                 # a repeated attempt passes: no loop
        shutil.move(gone, self.root / ".ck-adlc")
        self.assertIsNone(self.stop())
        self.ok("config", "set", "modules.required", '["module-gate", "module-new"]', "--project")
        self.assertIn("module-new", self.stop()["reason"])        # required, e.g. after git pull, not installed yet

    def test_required_modules_check_for_ci(self):
        self.ok("install", "--yes", "--shared", "--adapter", "claude")
        self.ok("module", "add", "./module-gate")
        check = ("info", "--offline", "--require-modules", "module-gate")
        self.assertIn("not in modules.required", self.ck(self.root, *check).stdout)
        self.ok("config", "set", "modules.required", '["module-gate"]', "--project")
        self.ok(*check)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "harness")
        clone = self.base / "clone"                               # CI: a checkout without an installation
        git(self.base, "clone", "-q", str(self.root), str(clone))
        self.assertEqual(self.ck(clone, *check).returncode, 0)
        script = clone / "module-gate/hooks/stop.py"
        script.write_text(script.read_text("utf-8") + "# changed\n", encoding="utf-8")
        r = self.ck(clone, *check)
        self.assertEqual(r.returncode, 1)
        self.assertIn("differs from the pin", r.stdout)
        (clone / "adlc.lock.json").write_text('{"lockVersion": 1, "modules": {}}', encoding="utf-8")
        self.assertIn("no pin", self.ck(clone, *check).stdout)

    def test_no_modules_and_no_installation_passes(self):
        self.assertIsNone(self.stop())
        self.ok("install", "--yes", "--shared", "--adapter", "claude")
        shutil.rmtree(self.root / ".ck-adlc")
        self.assertIsNone(self.stop())

    def test_green_passes_and_gets_neutral_input(self):
        self.installed()
        self.assertIsNone(self.stop())
        seen = json.loads((self.root / ".git/gate-input.jsonl").read_text("utf-8").splitlines()[-1])
        self.assertEqual((seen["event"], seen["attempt"], seen["max_attempts"]), ("stop", 1, 2))
        self.assertEqual(seen["last_message"], "done")

    def test_rounds_then_escalation_then_pass(self):
        self.installed()
        (self.root / "RED").write_text("x", encoding="utf-8")
        out = [self.stop(active=i > 0) for i in range(4)]
        self.assertEqual(out[0]["decision"], "block")
        self.assertIn("round 1 of 2", out[0]["reason"])
        self.assertIn("round 2 of 2", out[1]["reason"])
        self.assertIn("Round limit reached", out[2]["reason"])
        self.assertIsNone(out[3])
        self.assertIn("round 1 of 2", self.stop(active=False)["reason"])   # a new turn: counting starts over
        log = (self.root / ".git/ck-adlc/hooks/log.jsonl").read_text("utf-8")
        self.assertIn('"escalate"', log)

    def test_max_attempts_setting(self):
        self.installed()
        self.ok("config", "set", "hooks.maxAttempts", "1", "--project")
        (self.root / "RED").write_text("x", encoding="utf-8")
        self.assertIn("round 1 of 1", self.stop()["reason"])
        self.assertIn("Round limit reached", self.stop(active=True)["reason"])

    def test_module_escalates_early(self):
        self.installed()
        (self.root / "ESCALATE").write_text("x", encoding="utf-8")
        self.assertIn("human decision", self.stop()["reason"])
        self.assertIsNone(self.stop(active=True))

    def test_crash_blocks_once_then_passes(self):
        self.installed()
        (self.root / "CRASH").write_text("x", encoding="utf-8")
        self.assertIn("ended with an error", self.stop()["reason"])
        self.assertIsNone(self.stop(active=True))

    def test_tampered_script_blocks(self):
        self.installed()
        script = self.root / ".ck-adlc/modules/module-gate/hooks/stop.py"
        script.write_text("print('{}')\n", encoding="utf-8")
        self.assertIn("changed after installation", self.stop()["reason"])
        r = self.ck(self.root, "info")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("hook of module module-gate (stop)", r.stdout)

    def test_info_lists_hooks(self):
        self.installed()
        r = self.ok("info")
        self.assertIn("hooks:    stop (module-gate), pre-tool [shell,write] (module-gate)", r.stdout)
        self.assertIn("codex: module hooks (gates)", r.stdout)

    def test_codex_and_gemini_payloads(self):
        self.installed()
        (self.root / "RED").write_text("x", encoding="utf-8")
        for host in ("codex", "gemini", "copilot"):
            with self.subTest(host):
                r = self.hook("stop", {"stop_hook_active": False, "session_id": host, "prompt_response": "ok"}, host)
                self.assertEqual(json.loads(r.stdout)["decision"], "block")

    def test_pre_tool_blocks_out_of_scope(self):
        self.installed()
        bad = self.hook("pre-tool", {"tool_name": "Write", "tool_input": {"file_path": "forbidden/a.txt",
                                                                          "content": "x"}})
        self.assertEqual(bad.returncode, 2)
        self.assertIn("outside the task scope", bad.stderr)
        ok = self.hook("pre-tool", {"tool_name": "Write", "tool_input": {"file_path": "src/a.txt", "content": "x"}})
        self.assertEqual((ok.returncode, ok.stderr), (0, ""))
        read = self.hook("pre-tool", {"tool_name": "Read", "tool_input": {"file_path": "forbidden/a.txt"}})
        self.assertEqual(read.returncode, 0)                       # the module did not register reads
        shell = self.hook("pre-tool", {"tool_name": "run_shell_command", "tool_input": {"command": "rm forbidden"}},
                          "gemini")
        self.assertEqual(shell.returncode, 2)

    def log(self):
        return [json.loads(ln) for ln in (self.root / ".git/ck-adlc/hooks/log.jsonl").read_text("utf-8").splitlines()]

    def test_subjects_are_cleaned_and_logged(self):
        self.installed()
        given = ["src/a\n`rm -rf`.py", "x" * 200, 7, "", *[f"f{i}" for i in range(20)]]
        (self.root / "SUBJECTS").write_text(json.dumps(given), encoding="utf-8")
        self.stop()
        self.stop(active=True)
        self.stop(active=True)
        records = self.log()
        self.assertEqual([r["result"] for r in records], ["block", "block", "escalate"])
        for r in records:
            self.assertEqual(r["subjects"], ["src/a__rm_-rf_.py", "x" * 120, *[f"f{i}" for i in range(6)]])

    def test_reply_without_subjects_logs_as_before(self):
        self.installed()
        (self.root / "RED").write_text("x", encoding="utf-8")
        self.stop()
        r = self.hook("pre-tool", {"tool_name": "Bash", "tool_input": {"command": "echo forbidden"}})
        self.assertEqual(r.returncode, 2)
        stop, pre = self.log()
        self.assertEqual(set(stop), {"t", "event", "session", "host", "attempt", "ms", "modules", "labels", "kind",
                                     "result", "module", "version", "reason"})
        self.assertEqual(set(pre), {"t", "event", "session", "host", "result", "module", "version", "kind", "labels", "tool",
                                    "reason"})

    def test_version_of_the_module_is_logged(self):
        """Sending lessons, requirement 8: a repeat after an update is told from an older one."""
        self.installed()
        (self.root / "RED").write_text("x", encoding="utf-8")
        for active in (False, True, True):
            self.stop(active=active)
        self.hook("pre-tool", {"tool_name": "Bash", "tool_input": {"command": "echo forbidden"}})
        self.assertEqual([(r["result"], r["version"]) for r in self.log()],
                         [("block", "0.1.0"), ("block", "0.1.0"), ("escalate", "0.1.0"), ("block", "0.1.0")])
        path = self.root / modhooks.MANIFEST
        data = json.loads(path.read_text("utf-8"))
        for modules_ in (None, [], {"module-gate": "0.1.0"}, {"module-gate": {"version": 7}}):
            with self.subTest(modules_):                                 # a manifest without it changes only the log
                path.write_text(json.dumps({**data, "modules": modules_}), encoding="utf-8")
                self.assertEqual(self.hook("pre-tool", {"tool_name": "Bash",
                                                        "tool_input": {"command": "echo forbidden"}}).returncode, 2)
                self.assertNotIn("version", self.log()[-1])

    def test_bad_subjects_do_not_break_the_hook(self):
        self.installed()
        (self.root / "SUBJECTS").write_text('{"a": 1}', encoding="utf-8")
        self.assertIn("round 1 of 2", self.stop()["reason"])
        self.assertNotIn("subjects", self.log()[0])

    def test_no_modules_no_entries(self):
        self.ok("install", "--yes", "--adapter", ALL)
        claude = json.loads((self.root / ".claude/settings.local.json").read_text("utf-8"))["hooks"]
        self.assertEqual(set(claude), {"PreToolUse"})
        self.assertIsNone(self.stop())

    def test_bad_input_blocks_pre_tool(self):
        env = dict(os.environ, PYTHONPATH=str(SRC))
        r = subprocess.run([sys.executable, "-m", "ck", "hook", "pre-tool", "--host", "claude"], cwd=self.root,
                           env=env, input="not json", capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run([sys.executable, "-m", "ck", "hook", "stop", "--host", "claude"], cwd=self.root,
                           env=env, input="not json", capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["decision"], "block")


if __name__ == "__main__":
    unittest.main()
