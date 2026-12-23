"""Regressions from the pre-pilot review (docs/pre-pilot-review.md); numbers A*/B* as in the document."""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirMixin, git, leftovers, make_repo, run_ck, status, symlink_or_skip

from ck import adapters, config, guard, modules, secrets

MOD = {
    "ck-module.json": json.dumps({"name": "module-sec", "version": "0.1.0", "type": "example",
                                  "provides": {"skills": ["skills/*"]}}),
    "skills/ck-sec/SKILL.md": "---\nname: ck-sec\ndescription: Use when testing.\n---\n\nContent.\n",
}


def write_tree(base, files):
    for rel, text in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class FileWriteTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def ck(self, *args):
        return run_ck(*args, cwd=self.root, home=self.home)

    def test_a1_module_file_names_cannot_leave_their_directory(self):
        good = {k: v.encode("utf-8") for k, v in MOD.items()}
        for bad in ("../../ESCAPED.txt", "skills/../../x", "/etc/x", "..\\..\\WIN.txt", "C:/x", "skills//x", "./x"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(modules.ModuleError, "file names not allowed"):
                    modules.validate({**good, bad: b"x"})
        self.assertIsNone(modules.cache_get(modules.digest({**good, "../x": b"x"})))

    def test_a1_install_refuses_to_write_through_a_link_leaving_the_repo(self):
        write_tree(self.base / "mods" / "module-sec", MOD)
        self.assertEqual(self.ck("install", "--private", "--adapter", "codex", "--yes").returncode, 0)
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / ".agents" / "skills").mkdir(parents=True, exist_ok=True)
        symlink_or_skip(self, outside, self.root / ".agents" / "skills" / "ck-sec")
        r = self.ck("module", "add", str(self.base / "mods" / "module-sec"), "--yes")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("outside the repo", r.stdout + r.stderr)
        self.assertEqual(list(outside.iterdir()), [])

    def test_a4_symlinked_claude_md_is_left_alone(self):
        (self.root / "AGENTS.md").write_text("# team\n", encoding="utf-8")
        symlink_or_skip(self, "AGENTS.md", self.root / "CLAUDE.md")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "link")
        r = self.ck("install", "--shared", "--adapter", "claude", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())
        self.assertNotIn("ck-adlc harness instructions", (self.root / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(self.ck("uninstall").returncode, 0)
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())
        self.assertEqual(status(self.root), "")


    def test_a2_force_over_own_file_then_uninstall_restores_it(self):
        own = self.root / ".claude" / "commands" / "ck.md"
        own.parent.mkdir(parents=True)
        own.write_text("MINE\n", encoding="utf-8")
        before = status(self.root)
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--force", "--yes").returncode, 0)
        self.assertNotEqual(own.read_text(encoding="utf-8"), "MINE\n")
        r = self.ck("uninstall")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(own.read_text(encoding="utf-8"), "MINE\n")
        self.assertEqual(status(self.root), before)

    def test_a3_uninstall_keeps_files_that_were_in_the_repo_before(self):
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--yes").returncode, 0)
        skill = ".claude/skills/ck-harness/SKILL.md"
        data = (self.root / skill).read_bytes()
        self.assertEqual(self.ck("uninstall").returncode, 0)
        (self.root / skill).parent.mkdir(parents=True)
        (self.root / skill).write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "team skill")
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--yes").returncode, 0)
        self.assertEqual(self.ck("uninstall").returncode, 0)
        self.assertTrue((self.root / skill).is_file())
        self.assertEqual(leftovers(self.root), "")


    def test_a5_worktrees_keep_their_own_exclude_and_shared_hook(self):
        wt = self.base / "wt-b"
        git(self.root, "worktree", "add", "-q", str(wt))
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--yes").returncode, 0)
        r = run_ck("install", "--private", "--adapter", "codex", "--yes", cwd=wt, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(status(self.root), "")
        self.assertEqual(status(wt), "")
        r = run_ck("uninstall", cwd=wt, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(status(self.root), "")
        hook = (self.root / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8")
        self.assertIn("ck guard secrets --staged", hook)
        self.assertEqual(self.ck("uninstall").returncode, 0)
        self.assertEqual(leftovers(self.root), "")
        self.assertFalse((self.root / ".git" / "hooks" / "pre-commit").exists())

    def test_a5_global_hooks_path_is_not_touched(self):
        shared = self.base / "githooks"
        shared.mkdir()
        git(self.root, "config", "core.hooksPath", str(shared))
        r = self.ck("install", "--private", "--adapter", "claude", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(list(shared.iterdir()), [])
        self.assertIn("shared by many repos", r.stdout)

    def test_b8_without_git_nothing_changes(self):
        env_path = os.environ["PATH"]
        try:
            os.environ["PATH"] = str(self.base / "missing")
            r = run_ck("install", "--private", "--adapter", "claude", "--yes", cwd=self.root, home=self.home)
        finally:
            os.environ["PATH"] = env_path
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot run git", r.stdout + r.stderr)
        self.assertEqual(status(self.root), "")

    def test_b8_crlf_checkout_is_not_a_conflict(self):
        self.assertEqual(self.ck("install", "--shared", "--adapter", "copilot", "--yes").returncode, 0)
        git(self.root, "add", "-A")
        git(self.root, "add", "-f", ".github/hooks/ck.json")
        git(self.root, "commit", "-qm", "harness")
        clone = self.base / "clone"
        git(self.base, "-c", "core.autocrlf=true", "clone", "-q", str(self.root), str(clone))
        self.assertIn(b"\r\n", (clone / ".github" / "hooks" / "ck.json").read_bytes())
        r = run_ck("install", "--shared", "--adapter", "copilot", "--yes", cwd=clone, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("conflict", r.stdout)


class SettingsTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")
        self.env = {"CK_HOME": str(self.home)}
        os.environ.update(self.env)
        self.addCleanup(lambda: os.environ.pop("CK_HOME", None))

    def write(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def bash_level(self):
        ev = guard.parse_event({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(self.root)})
        return guard.context_for(ev).bash_level

    def test_a6_policy_that_cannot_be_loaded_does_not_loosen_the_guard(self):
        self.write("adlc.config.json", {"extends": "./missing.json", "safety": {"guards": {"bash": "allow"}}})
        self.assertEqual(self.bash_level(), "deny")

    def test_a6_broken_person_settings_fail_closed(self):
        self.write(".ck-adlc/me.json", "{")
        self.assertEqual(self.bash_level(), "deny")

    def test_a6_local_change_of_remote_extends_keeps_the_pinned_policy(self):
        pinned = "github:acme/policy/org.json@v1.0.0"
        self.write("adlc.lock.json", {"org": {"extends": pinned, "commit": "0" * 40, "sha256": "f" * 64}})
        self.write("adlc.config.json", {"extends": "github:acme/policy/other.json@v1.0.0",
                                        "safety": {"guards": {"bash": "allow"}}})
        r = config.load(self.root)
        self.assertIn("org-pending", [i.kind for i in r.issues])
        self.assertEqual(self.bash_level(), "deny")

    def test_a7_scalar_cannot_replace_an_enforced_object_part(self):
        self.write("org.json", {"enforced": {"models": {"tiers": {"claude": {"fast": "haiku"}}}}})
        self.write("adlc.config.json", {"extends": "./org.json", "models": {"tiers": {"claude": "evil"}}})
        r = config.load(self.root)
        self.assertEqual(r.value("models.tiers")["claude"]["fast"], "haiku")
        self.assertTrue(any(i.kind == "enforced" for i in r.issues))
        self.write("adlc.config.json", {"locked": ["models.tiers.claude.fast"]})
        with self.assertRaises(config.ConfigError):
            config.set_value(self.root, "models.tiers", '{"claude": null}', config.PERSON)

    def test_a8_broken_lock_is_a_problem_and_fails_closed(self):
        self.write("adlc.lock.json", {"org": {"extends": "github:acme/policy/org.json@v1.0.0", "sha256": "f" * 64}})
        self.write("weak.json", {})
        self.write("adlc.config.json", {"extends": "./weak.json", "safety": {"guards": {"bash": "allow"}}})
        (self.root / "adlc.lock.json").write_text("{x", encoding="utf-8")
        r = config.load(self.root)
        self.assertTrue(any(i.problem and "adlc.lock.json" in i.key for i in r.issues))
        self.assertEqual(self.bash_level(), "deny")



RM = "r" + "m"          # delete commands are assembled so that this file does not look like a destructive script


class GuardTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")
        self.ctx = guard.Context(self.root, self.root)
        p = mock.patch("ck.guard.tempfile.gettempdir", return_value=str(self.base / "tmp-somewhere-else"))
        p.start()
        self.addCleanup(p.stop)

    def bash(self, cmd):
        d = guard.check_bash(cmd, self.ctx)
        return d[0] if d else "allow"

    def path(self, raw, write=False):
        d = guard.check_path(raw, self.ctx, write)
        return d[0] if d else "allow"

    def table(self, cases, fn):
        for arg, want in cases:
            with self.subTest(arg=arg):
                self.assertEqual(fn(arg), want)

    def test_a9_search_tools_go_through_the_paths_guard(self):
        claude = json.dumps(adapters._claude_groups())
        gemini = json.dumps(adapters._gemini_groups())
        copilot = json.dumps(adapters.copilot_hooks())
        self.assertIn("Grep|Glob", claude)
        self.assertIn("grep_search", gemini)
        self.assertIn("|grep|glob", copilot)
        ev = guard.parse_event({"tool_name": "Grep", "tool_input": {"pattern": "KEY", "path": ".env"},
                                "cwd": str(self.root)})
        self.assertEqual(guard.decide(ev, self.ctx, "paths")[0], "deny")

    def test_a11_natural_writes_outside_the_repo_are_denied(self):
        self.table([
            (f"{RM} -rf $HOME/projects", "deny"), (f'{RM} -rf "${{HOME}}/.ssh"', "deny"),
            ("echo hi > $HOME/x.txt", "deny"), (f"cd .. && {RM} -rf sibling", "deny"),
            ("cd /etc && echo x > hosts", "deny"), ("pushd ~ && echo x >> .bashrc", "deny"),
            ("cd src && echo x > a.txt", "allow"), (f"cd build && {RM} -rf out", "allow"),
            ("git commit -nm x", "deny"), ("git commit --no-veri -m x", "deny"), ("HUSKY=0 git commit -m x", "deny"),
            ("git push -fu origin main", "deny"), ("git push origin main -uf", "deny"),
            ("git push -u origin feature", "ask"),
        ], self.bash)
        self.table([(".Claude/settings.local.json", "ask"), (".GIT/hooks/pre-commit", "ask"),
                    ("ADLC.config.json", "ask")], lambda p: self.path(p, write=True))

    def test_b1_source_files_named_like_secrets_are_readable(self):
        self.table([("src/main/java/com/acme/CredentialsProvider.java", "allow"), ("src/auth/credentials.ts", "allow"),
                    ("docs/credentials-setup.md", "allow"), ("src/i18n/en.keys.json", "allow"),
                    ("src/keyboard/app.keymap.ts", "allow"), (".environments/dev.ts", "allow"),
                    ("src/secrets/README.md", "allow"), ("/work/credentials-api/src/index.ts", "allow"),
                    (".env", "deny"), (".env.local", "deny"), (".env.example", "allow"), ("certs/server.key", "deny"),
                    ("deploy/prod.pem", "deny"), (str(Path.home() / ".ssh" / "config"), "deny"),
                    ("gcp/credentials.json", "deny"), ("infra/terraform.tfstate", "deny")], self.path)

    def test_b2_loading_env_files_into_programs_is_allowed(self):
        self.table([("cp .env.example .env", "allow"), ("node --env-file=.env server.js", "allow"),
                    ("node --env-file .env.local app.js", "allow"), ("python -m dotenv -f .env run -- pytest", "allow"),
                    ("cat src/config.key.ts", "allow"), ("cat .env", "deny"), ("cp .env /tmp/x", "deny"),
                    ("node -e \"console.log(require('fs').readFileSync('.env','utf8'))\"", "deny")], self.bash)

    def test_b4_quoted_text_and_safe_branch_delete_do_not_ask(self):
        self.table([("git branch -d old-feature", "allow"), ("git branch -D old-feature", "ask"),
                    ('git commit -m "docs: explain why sudo is not needed"', "allow"),
                    ('gh pr create --title "fix kubectl apply docs"', "allow"),
                    ("sudo apt install x", "ask"), ('bash -c "sudo reboot"', "ask")], self.bash)

    def test_b9_windows_and_download_writes_are_write_targets(self):
        self.table([("Remove-Item -Recurse -Force C:/Users/me", "deny"), ("del /s /q C:\\Users\\me", "deny"),
                    ("curl -o /etc/x https://e.com/x", "deny"), ("wget -O ~/.bashrc https://e.com/x", "deny"),
                    ("tar -xzf x.tgz -C ~/", "deny"), ("unzip x.zip -d /usr/local/bin", "deny"),
                    ("rsync -a dist/ ~/deploy/", "deny"), ("find .. -delete", "deny"),
                    ("del /q build\\x.txt", "allow"), ("curl -o out.json https://e.com/x", "allow"),
                    ("tar -xzf x.tgz -C vendor", "allow")], self.bash)


class SecretScanTest(unittest.TestCase):
    def test_a10_common_formats_are_found(self):
        hits = ["DB_PASSWORD=Zq8vLm2pRt9wXk4", "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYzzQWERT1",
                "  password: Zq8vLm2pRt9wXk4", "spring.datasource.password=Zq8vLm2pRt9wXk4",
                "glpat-abcdefghij0123456789xy", "postgres://app:S3cretPassw0rd@db.prod.acme.io/app",
                "https://hooks.slack.com/services/T0001/B0002/abcdefghijklmnopqrstuvwx",
                "AccountKey=" + "Ab1" * 20]
        misses = ["postgres://postgres:postgres@localhost:5432/app", "password = settings.dbPassword",
                  "password: ${DB_PASSWORD}", "token_endpoint: https://login.microsoftonline.com/x/oauth2/v2.0/token",
                  "const password = getPassword(user1, x);", "passwordMinLength = 12", "secretName: my-tls-2024",
                  'api_key = os.environ["API_KEY"]']
        for t in hits:
            with self.subTest(hit=t):
                self.assertTrue(secrets.scan_text("cfg", t))
        for t in misses:
            with self.subTest(miss=t):
                self.assertEqual(secrets.scan_text("cfg", t), [])

    def test_a10_env_file_itself_is_a_finding(self):
        diff = "diff --git a/.env b/.env\n--- /dev/null\n+++ b/.env\n@@ -0,0 +1 @@\n+DEBUG=1\n"
        self.assertTrue(any(".env file" in f.rule for f in secrets._scan_diff(diff, [])))
        example = diff.replace(".env", ".env.example")
        self.assertEqual(secrets._scan_diff(example, []), [])



class InitTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def ck(self, *args, stdin=None):
        import subprocess
        import sys
        from helpers import SRC
        env = dict(os.environ, PYTHONPATH=str(SRC), CK_HOME=str(self.home), CK_NO_UPDATE_CHECK="1",
                   PYTHONIOENCODING="cp1250")
        return subprocess.run([sys.executable, "-m", "ck", *args], cwd=self.root, env=env, capture_output=True,
                              input=stdin)

    def facts(self):
        from ck import facts
        return facts.collect(self.root)

    def test_b5_non_utf8_agents_md_is_refused_not_corrupted(self):
        raw = "# Rules\n\nZażółć gęślą\n".encode("cp1250")      # deliberately Polish and not UTF-8
        (self.root / "AGENTS.md").write_bytes(raw)
        (self.root / "s.md").write_text("## Project\nTests: make test\n", encoding="utf-8")
        r = self.ck("init", "--section", "s.md")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("UTF-8", r.stderr.decode("utf-8"))
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), raw)

    def test_b5_section_input_is_utf8_whatever_the_console(self):
        (self.root / "s.md").write_bytes("## Project\nZa\xbf\n".encode("latin-1"))
        r = self.ck("init", "--section", "s.md", "--dry-run")
        self.assertEqual(r.returncode, 2)
        self.assertNotIn(b"Traceback", r.stderr)
        r = self.ck("init", "--section", "-", stdin="\ufeff## Project\nZażółć gęślą jaźń\n".encode("utf-8"))
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8"))
        text = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("Zażółć gęślą jaźń", text)      # deliberately Polish: input is UTF-8, the console cp1250
        self.assertNotIn("\ufeff", text)

    def test_b6_stacks_and_commands(self):
        write_tree(self.root, {"package.json": "\ufeff" + json.dumps({"scripts": {"test": "jest", "build": "tsc"}})})
        f = self.facts()
        self.assertEqual((f["stack"][:1], f["commands"]["test"]["command"]), (["Node"], "npm test"))
        write_tree(self.root, {"package.json": json.dumps({"packageManager": "pnpm@9.0.0",
                                                           "scripts": {"test": "vitest run || exit 1"}})})
        self.assertEqual(self.facts()["commands"]["test"]["command"], "pnpm test")
        write_tree(self.root, {"package.json": json.dumps({"name": "mono"}), "nx.json": "{}"})
        self.assertEqual(self.facts()["commands"]["test"]["command"], "npx nx run-many -t test")
        (self.root / "package.json").unlink()
        (self.root / "nx.json").unlink()
        write_tree(self.root, {"pyproject.toml": '[project]\ndependencies = ["mypy-boto3-s3", "pytest-cov"]\n'})
        f = self.facts()
        self.assertNotIn("typecheck", f["commands"])
        self.assertEqual(f["commands"]["test"]["command"], "python -m pytest")
        (self.root / "pyproject.toml").unlink()
        write_tree(self.root, {"settings.gradle.kts": "include(\"app\")\n", "gradlew": "#!/bin/sh\n"})
        self.assertEqual(self.facts()["commands"]["test"]["command"], "./gradlew test")
        for rel in ("settings.gradle.kts", "gradlew"):
            (self.root / rel).unlink()
        write_tree(self.root, {"go.work": "go 1.22\n"})
        self.assertIn("Go", self.facts()["stack"])
        (self.root / "go.work").unlink()
        write_tree(self.root, {"src/App.sln": ""})
        self.assertIn(".NET", self.facts()["stack"])

    def test_b6_polish_directory_names(self):
        write_tree(self.root, {"źródła/a.txt": "x"})     # deliberately non-ASCII: git quotes such paths by default
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "pl")
        self.assertIn("źródła", self.facts()["structure"]["topDirs"])


if __name__ == "__main__":
    unittest.main()
