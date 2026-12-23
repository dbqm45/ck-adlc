"""Organization policy from another repo (ADR-0006, step 2): `extends: github:…@version`, fetched only
in install/update, local copy, pin in adlc.lock.json, differences in update. The "GitHub" repo is a local git
repo (`CK_GIT_BASE=file://…`), so the test needs no network."""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirMixin, git, leftovers, make_repo, status

from ck import config, orgsource

V1 = {"name": "Org", "enforced": {"models": {"allowed": ["claude-*"]}}}
V2 = {"name": "Org", "enforced": {"models": {"allowed": ["claude-*", "gemini-*"]}}}


class OrgSourceTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.hub = self.base / "hub"
        policy = make_repo(self.hub / "acme", "policy.git",
                           {"org/policy.json": json.dumps(V1)})
        git(policy, "branch", "-M", "main")
        git(policy, "tag", "v1")
        self.policy_repo = policy
        git(policy, "config", "uploadpack.allowAnySHA1InWant", "true")
        self._env = mock.patch.dict(os.environ, {"CK_GIT_BASE": self.hub.as_uri() + "/"})
        self._env.start()
        self.root = make_repo(self.base, "proj")

    def tearDown(self):
        self._env.stop()
        super().tearDown()

    def ck(self, root, *args):          # the child process gets CK_GIT_BASE from os.environ
        return super().ck(root, *args)

    def ok(self, *args):
        r = self.ck(self.root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def extends(self, ref):
        (self.root / "adlc.config.json").write_text(json.dumps({"extends": ref}), encoding="utf-8")

    def lock(self):
        return json.loads((self.root / "adlc.lock.json").read_text("utf-8"))

    def release_v2(self, tag="v2"):
        p = self.policy_repo / "org" / "policy.json"
        p.write_text(json.dumps(V2), encoding="utf-8")
        git(self.policy_repo, "commit", "-qam", "v2")
        if tag:
            git(self.policy_repo, "tag", tag)

    def test_parse(self):
        r = orgsource.parse("github:acme/policy/org/policy.json@v1")
        self.assertEqual((r.owner, r.repo, r.path, r.ref, r.floating), ("acme", "policy", "org/policy.json", "v1", False))
        self.assertTrue(orgsource.parse("github:acme/policy/p.json").floating)
        self.assertTrue(orgsource.parse("github:acme/policy/p.json@main").floating)
        for bad in ("github:acme/policy", "github:acme//p.json@v1", "github:a/b/p.json@", "github:a/b/../p.json"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                orgsource.parse(bad)

    def test_install_pins_and_reads_offline(self):
        self.extends("github:acme/policy/org/policy.json@v1")
        r = self.ok("install", "--yes")
        self.assertIn("pinned", r.stdout)
        pin = self.lock()["org"]
        self.assertEqual(pin["extends"], "github:acme/policy/org/policy.json@v1")
        self.assertEqual(pin["commit"], git(self.policy_repo, "rev-parse", "v1").stdout.strip())
        self.assertEqual(status(self.root), "")              # private mode: the lock is outside git too
        with mock.patch.dict(os.environ, {"CK_GIT_BASE": "file:///not/there/"}):   # "offline"
            r = config.load(self.root)
            self.assertEqual(r.value("models.allowed"), ["claude-*"])
            self.assertEqual((r.org["commit"], r.org["source"]), (pin["commit"], "github"))
            self.assertEqual([i for i in r.issues if i.problem], [])
            self.assertEqual(self.ck(self.root, "info").returncode, 0)

    def test_update_shows_diff_and_rollback_restores_pin(self):
        self.extends("github:acme/policy/org/policy.json@v1")
        self.ok("install", "--yes")
        first = self.lock()["org"]
        self.extends("github:acme/policy/org/policy.json@v2")
        self.assertEqual(self.ck(self.root, "info").returncode, 1)   # reference changed, not fetched
        self.release_v2()
        r = self.ok("update", "--dry-run")
        self.assertIn('"gemini-*"', r.stdout)
        self.assertEqual(self.lock()["org"], first)                    # --dry-run does not change the lock
        r = self.ok("update")
        self.assertIn('+        "gemini-*"', r.stdout)
        self.assertEqual(config.load(self.root).value("models.allowed"), ["claude-*", "gemini-*"])
        self.ok("update", "--rollback")
        self.assertEqual(self.lock()["org"], first)

    def test_install_honours_pin_even_if_ref_moved(self):
        self.extends("github:acme/policy/org/policy.json@main")
        r = self.ok("install", "--yes")
        self.assertIn("not pinned", r.stdout)
        pinned = self.lock()["org"]
        self.release_v2(tag=None)                                      # main moved on
        cache = orgsource.cache_path(pinned["sha256"])
        cache.unlink()                                                 # a fresh machine (e.g. CI)
        self.ok("install", "--yes")
        self.assertEqual(self.lock()["org"], pinned)
        self.assertEqual(config.load(self.root).value("models.allowed"), ["claude-*"])
        info = json.loads(self.ck(self.root, "info", "--json").stdout)
        self.assertTrue(any("not pinned" in w for w in info["warnings"]))
        self.ok("update")
        self.assertNotEqual(self.lock()["org"]["sha256"], pinned["sha256"])

    def test_fetch_failure_does_not_break_install(self):
        self.extends("github:acme/not-there/org.json@v1")
        r = self.ck(self.root, "install", "--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("could not fetch", r.stdout)
        r = self.ck(self.root, "info")
        self.assertEqual(r.returncode, 1)
        self.assertIn("has not been fetched yet", r.stdout)
        self.extends("github:acme/policy/missing.json@v1")
        self.assertIn("has no file missing.json", self.ck(self.root, "install", "--yes").stdout)

    def test_tampered_cache_is_not_used(self):
        self.extends("github:acme/policy/org/policy.json@v1")
        self.ok("install", "--yes")
        orgsource.cache_path(self.lock()["org"]["sha256"]).write_text('{"enforced": {}}', encoding="utf-8")
        r = config.load(self.root)
        self.assertTrue(any(i.key == "extends" and "no local copy" in i.message for i in r.issues))
        self.ok("install", "--yes")                                    # fetches the pinned version again
        self.assertEqual(config.load(self.root).value("models.allowed"), ["claude-*"])

    def test_shared_mode_lock_is_for_commit_and_back_to_local(self):
        self.extends("github:acme/policy/org/policy.json@v1")
        self.ok("install", "--shared")
        self.assertIn("adlc.lock.json", status(self.root))
        self.extends("./local.json")
        (self.root / "local.json").write_text(json.dumps(V2), encoding="utf-8")
        self.ok("update", "--detach-org")                               # only explicitly
        self.assertNotIn("org", self.lock())                            # the remote pin is removed

    # ---- a policy from the organization repo is one-way (it cannot be changed locally)

    def pinned(self):
        self.extends("github:acme/policy/org/policy.json@v1")
        self.ok("install", "--shared")

    def test_local_replacement_is_refused_and_pinned_policy_still_applies(self):
        self.pinned()
        for ref in ("./local.json", "github:evil/policy/org/policy.json@v1", None):
            with self.subTest(ref=ref):
                if ref is None:
                    (self.root / "adlc.config.json").write_text("{}", encoding="utf-8")
                else:
                    self.extends(ref)
                (self.root / "local.json").write_text(json.dumps({"enforced": {}}), encoding="utf-8")
                r = config.load(self.root)
                self.assertEqual(r.value("models.allowed"), ["claude-*"])      # still the policy with the lock
                self.assertIn("org-detached", [i.kind for i in r.issues if i.problem])
                self.assertEqual(self.ck(self.root, "info").returncode, 1)
                for cmd in (("update",), ("install", "--yes")):
                    res = self.ck(self.root, *cmd)
                    self.assertEqual(res.returncode, 1, cmd)
                    self.assertIn("--detach-org", res.stdout + res.stderr)
                self.assertIn("org", self.lock())

    def test_path_and_version_change_in_same_repo_is_allowed(self):
        self.pinned()
        self.release_v2()
        self.extends("github:acme/policy/org/policy.json@v2")
        self.assertNotIn("org-detached", [i.kind for i in config.load(self.root).issues])
        self.ok("update")
        self.assertEqual(config.load(self.root).value("models.allowed"), ["claude-*", "gemini-*"])

    def test_local_file_policy_stays_editable(self):
        (self.root / "org.json").write_text(json.dumps(V1), encoding="utf-8")
        self.extends("./org.json")
        self.ok("install", "--shared")
        (self.root / "org.json").write_text(json.dumps(V2), encoding="utf-8")
        self.assertEqual(config.load(self.root).value("models.allowed"), ["claude-*", "gemini-*"])
        self.assertIn("editable", self.ok("info").stdout)
        self.extends("./other.json")                                     # a local one can also be detached
        self.assertNotIn("org-detached", [i.kind for i in config.load(self.root).issues])

    # ---- check in CI: ck info --verify-org / --require-org (network)

    def test_verify_org_passes_for_honest_pin(self):
        self.pinned()
        self.ok("info", "--verify-org")
        self.ok("info", "--require-org", "github:acme/policy/org/policy.json")
        self.ok("info", "--require-org", "github:acme/policy/org/policy.json@v1")

    def test_verify_org_detects_hand_edited_lock(self):
        self.pinned()
        lock = self.lock()
        # copy and checksum in the lock replaced: consistent locally, but not with the organization repo
        fake = json.dumps({"enforced": {}}).encode()
        lock["org"]["sha256"] = orgsource.store(fake)
        (self.root / "adlc.lock.json").write_text(json.dumps(lock), encoding="utf-8")
        self.assertEqual(config.load(self.root).value("models.allowed"), ["*"])   # locally it can be fooled…
        r = self.ck(self.root, "info", "--verify-org")
        self.assertEqual(r.returncode, 1)                                          # …but CI detects it
        self.assertIn("checksum in adlc.lock.json", r.stdout)

    def test_verify_org_detects_commit_outside_version(self):
        self.pinned()
        self.release_v2(tag=None)                       # a commit in the organization repo, but not version v1
        lock = self.lock()
        lock["org"]["commit"] = git(self.policy_repo, "rev-parse", "HEAD").stdout.strip()
        (self.root / "adlc.lock.json").write_text(json.dumps(lock), encoding="utf-8")
        r = self.ck(self.root, "info", "--verify-org")
        self.assertEqual(r.returncode, 1)
        self.assertIn("does not come from this version", r.stdout)

    def test_verify_org_floating_ref_older_commit_is_warning(self):
        self.extends("github:acme/policy/org/policy.json@main")
        self.ok("install", "--shared")
        self.release_v2(tag=None)
        r = self.ok("info", "--verify-org")
        self.assertIn("newer version of policy", r.stdout)

    def test_verify_org_moved_major_tag_is_warning(self):
        self.pinned()                                   # @v1
        self.release_v2(tag=None)
        git(self.policy_repo, "tag", "-f", "v1")        # release v1.1: the moving v1 goes on
        r = self.ok("info", "--verify-org")
        self.assertIn("newer version of policy", r.stdout)
        self.ok("update")
        self.assertNotIn("newer", self.ok("info", "--verify-org").stdout)
        self.assertEqual(config.load(self.root).value("models.allowed"), ["claude-*", "gemini-*"])

    def test_require_org_fails_without_or_with_other_policy(self):
        r = self.ck(self.root, "info", "--require-org", "github:acme/policy/org/policy.json")
        self.assertEqual(r.returncode, 1)
        self.assertIn("must inherit", r.stdout)
        (self.root / "org.json").write_text(json.dumps(V1), encoding="utf-8")
        self.extends("./org.json")
        self.assertEqual(self.ck(self.root, "info", "--require-org", "github:acme/policy/org/policy.json").returncode, 1)
        self.pinned()
        r = self.ck(self.root, "info", "--require-org", "github:acme/policy/org/policy.json@v2")
        self.assertEqual(r.returncode, 1)
        self.assertIn("required version v2", r.stdout)

    def test_uninstall_removes_lock_created_for_pin(self):
        self.extends("github:acme/policy/org/policy.json@v1")
        self.ok("install", "--yes")
        self.ok("uninstall")
        self.assertFalse((self.root / "adlc.lock.json").exists())
        self.assertEqual(leftovers(self.root), "?? adlc.config.json\n")   # written by our test, not by ck


if __name__ == "__main__":
    unittest.main()
