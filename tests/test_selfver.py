"""Latest ck-adlc release (selfver): tags from the package repo, cache for a day, a warning in `ck info`."""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import SRC, TempDirMixin, git, make_repo

from ck import __version__, selfver


class SelfverTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.pkg = make_repo(self.base, "pkg")
        for tag in ("v0.1.0", "v0.10.0", "v0.9.3", "v1.0.0-rc.1", "module-x/v5.0.0", "v2"):
            git(self.pkg, "tag", tag)
        self.home = self.base / "home"
        self.env = mock.patch.dict(os.environ, {"CK_SELF_REPO": str(self.pkg), "CK_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_newest_is_numeric_max_of_release_tags(self):
        self.assertEqual(selfver.fetch(), "0.10.0")
        self.assertEqual(selfver.source("0.10.0"), f"git+{self.pkg}@v0.10.0")

    def test_newer(self):
        self.assertTrue(selfver.newer("0.10.0", "0.9.9"))
        self.assertFalse(selfver.newer("0.1.0", "0.1.0"))
        self.assertFalse(selfver.newer(None, "0.1.0"))

    def test_cached_for_a_day_per_repo(self):
        self.assertEqual(selfver.latest(), "0.10.0")
        git(self.pkg, "tag", "v0.11.0")
        self.assertEqual(selfver.latest(), "0.10.0")                 # from the cache
        self.assertEqual(selfver.latest(refresh=True), "0.11.0")
        cache = self.home / "latest.json"
        data = json.loads(cache.read_text(encoding="utf-8"))
        data["checked"] = time.time() - selfver.TTL - 1
        git(self.pkg, "tag", "v0.12.0")
        cache.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(selfver.latest(), "0.12.0")                 # expired

    def test_unreachable_repo_is_remembered_for_a_day(self):
        with mock.patch.dict(os.environ, {"CK_SELF_REPO": str(self.base / "missing")}):
            self.assertIsNone(selfver.latest())
            with mock.patch("ck.selfver.fetch", return_value=None) as fetch:   # the second one does not wait
                self.assertIsNone(selfver.latest())
                fetch.assert_not_called()
                selfver.latest(refresh=True)                   # ck update --self always asks
                fetch.assert_called_once()

    def info(self, *extra, **env):
        e = {k: v for k, v in os.environ.items() if k not in ("CI", "CK_NO_UPDATE_CHECK")}
        e.update(PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_TOOLS_HOME=str(self.home / "user"), **env)
        r = subprocess.run([sys.executable, "-m", "ck", "info", "--json", *extra], cwd=self.base, env=e,
                           capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL)
        return json.loads(r.stdout)

    def test_info_warns_about_newer_release(self):
        git(self.pkg, "tag", "v99.0.0")
        data = self.info()
        self.assertEqual(data["latest"], "99.0.0")
        self.assertIn("a newer ck-adlc release is available: 99.0.0 (ck update --self)", data["warnings"])

    def test_info_offline_ci_and_opt_out_skip_network(self):
        for extra, env in ((("--offline",), {}), ((), {"CI": "true"}), ((), {"CK_NO_UPDATE_CHECK": "1"})):
            self.assertIsNone(self.info(*extra, **env)["latest"])
        self.assertFalse((self.home / "latest.json").exists())

    def test_current_version_has_no_warning(self):
        pkg = make_repo(self.base, "cur")
        git(pkg, "tag", f"v{__version__}")
        data = self.info(CK_SELF_REPO=str(pkg))
        self.assertFalse([w for w in data["warnings"] if "newer ck-adlc release" in w])


if __name__ == "__main__":
    unittest.main()
