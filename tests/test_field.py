"""The measurement on repos of others (`scripts/field.py`): the rule, the box, the counters, the report and the consent. No request leaves this computer."""
from __future__ import annotations

import contextlib
import gzip
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
HERE = (ROOT / "scripts" / "field.py").is_file()
from helpers import symlink_or_skip  # noqa: E402

if HERE:
    import field as F
    import field_box as B
    import field_score as S

NO_BOX = B.usable() if HERE else ""
CLAUDE = shutil.which("claude")
KEY = "real-" + "key-for-the-test-93251"

CALC = '''def add(a, b):
    return a + b


def half(x):
    return x // 2


def name():
    return "calc"
'''
TESTS = '''import unittest

import calc


class CalcTest(unittest.TestCase):
    def test_add(self):
        self.assertEqual(calc.add(1, 2), 3)

    def test_name(self):
        self.assertEqual(calc.name(), "calc")
'''
HALF = '''
    def test_half(self):
        self.assertEqual(calc.half(3), 1.5)
'''
PAD = "\n\n# explains\n# the\n# change\n# here\n"


def git(at: Path, *args: str, date: str = "2026-11-10T12:00:00Z") -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    for who in ("AUTHOR", "COMMITTER"):
        env.update({f"GIT_{who}_NAME": "t", f"GIT_{who}_EMAIL": "t@example.invalid"})
    r = subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=at, env=env, capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout.strip()


class Repo:
    """A small repo of "somebody else" with a history made by the test."""

    def __init__(self, at: Path):
        self.at, self.day = at, 0
        at.mkdir(parents=True)
        git(at, "init", "-q", "-b", "main")
        self.commit("chore: start", {"calc.py": CALC, "settings.py": "", "tests/__init__.py": "import settings\n", "tests/test_calc.py": TESTS, "README.md": "calc\n"})

    def commit(self, message: str, files: dict) -> str:
        self.day += 1
        for name, text in files.items():
            p = self.at / name
            if text is None:
                p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8", newline="\n")
        date = f"2026-11-{self.day:02d}T12:00:00Z"
        git(self.at, "add", "-A", date=date)
        git(self.at, "commit", "-qm", message, date=date)
        return git(self.at, "rev-parse", "HEAD")

    def config(self, wanted=None, **more) -> dict:
        repo = {"url": self.at.as_uri(), "commit": git(self.at, "rev-parse", "HEAD"), "wanted": wanted or {"fix": 1, "feat": 0}, "links": "message",
                "code": r"^calc\.py$", "tests": r"^tests/", "settings": r"^(setup\.cfg|settings\.py)$", "runner": "unittest",
                "test": "python -m unittest", **more}
        real = json.loads((F.DATA / "repos.json").read_text(encoding="utf-8"))
        return {**real, "repeats": 2, "ck": "HEAD", "repos": {"calc": repo}, "run": {"minutes": 5, "usd": 1.0}}


class Base(unittest.TestCase):
    def setUp(self):
        self.assertTrue(HERE, "there is no measuring tool in this version")


class Case(Base):
    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="ck-test-field-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.work, self.data = self.tmp / "work", self.tmp / "data"
        self.work.mkdir()
        (self.data / "texts").mkdir(parents=True)
        out = contextlib.redirect_stdout(io.StringIO())
        out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)

    def text(self, issue: int, text: str = "half(3) gives 1, it should be 1.5\n") -> None:
        (self.data / "texts" / f"calc-{issue}.md").write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- requirement 1


class RuleTest(Case):
    """The rule without running tests: the proof always agrees."""

    def pick(self, config: dict) -> dict:
        with mock.patch.object(F, "prove", return_value={"fail_to_pass": ["x"], "stable": []}):
            return F.pick(config, self.data, self.work)

    def test_each_condition_refuses_with_its_reason(self):
        r = Repo(self.tmp / "src")
        t = {"tests/test_calc.py": TESTS + HALF}
        code = CALC.replace("// 2", "/ 2")
        r.commit("fix: good\n\nFixes #1", {"calc.py": code + PAD, **t})
        r.commit("chore: x\n\nFixes #2", {"calc.py": code + PAD * 2, "tests/a.py": "1\n"})
        r.commit("fix: short\n\nFixes #3", {"calc.py": code + PAD * 2 + "#\n", "tests/a.py": "2\n"})
        r.commit("fix: long\n\nFixes #4", {"calc.py": code + PAD * 60, "tests/a.py": "3\n"})
        r.commit("fix: docs\n\nFixes #5", {"README.md": "a\n" * 9, "tests/a.py": "4\n"})
        r.commit("fix: untested\n\nFixes #6", {"calc.py": code + PAD * 58})
        r.commit("fix: no issue", {"calc.py": code + PAD * 56, "tests/a.py": "5\n"})
        r.commit("fix: two issues\n\nFixes #7, closes #8", {"calc.py": code + PAD * 54, "tests/a.py": "6\n"})
        r.commit("feat: not wanted\n\nFixes #9", {"calc.py": code + PAD * 52, "tests/a.py": "7\n"})
        r.commit("fix: told\n\nFixes #10", {"calc.py": code + PAD * 50 + "TOLD_IN_THE_ISSUE = True\n", "tests/a.py": "8\n"})
        r.commit("fix: diff\n\nFixes #12", {"calc.py": code + PAD * 48 + "LINE_OF_A_DIFF = 12\n", "tests/a.py": "81\n"})
        r.commit("fix: inline\n\nFixes #13", {"calc.py": code + PAD * 46 + "WORDS_IN_A_LINE = 13\n", "tests/a.py": "82\n"})
        r.commit("feat: large\n\nFixes #11", {"calc.py": code + PAD * 20, "tests/a.py": "9\n"})
        self.text(1, "good\n    def test_half(self):\n        self.assertEqual(calc.half(3), 1.5)\n")
        self.text(10, "please add\n\n    TOLD_IN_THE_ISSUE = True\n")
        self.text(12, "```diff\n-old\n+    LINE_OF_A_DIFF  = 12\n```\n")
        self.text(13, "I would write `WORDS_IN_A_LINE = 13` there\n")
        got = self.pick(r.config())
        self.assertEqual([t["subject"] for t in got["tasks"]], ["fix: good"])          # a line of the hidden test in the issue is allowed
        why = {x["subject"]: x["why"] for x in got["refused"]["calc"]}
        self.assertEqual(list(why)[0], "feat: large")                                   # from the newest
        for subject, part in (("feat: large", "a large feature"), ("fix: told", "contains a line of the fix"), ("fix: diff", "contains a line of the fix"),
                              ("fix: inline", "contains a line of the fix"), ("feat: not wanted", "enough tasks"),
                              ("fix: two issues", "no issue, or more than one"), ("fix: no issue", "no issue"), ("fix: untested", "no changed test file"),
                              ("fix: docs", "no changed code file"), ("fix: long", "changed lines"), ("fix: short", "changed lines"), ("chore: x", "not a fix")):
            self.assertIn(part, why[subject], subject)
        self.assertEqual(got["tasks"][0]["issue"], 1)
        first = (self.data / "tasks.json").read_bytes()
        self.pick(r.config())
        self.assertEqual((self.data / "tasks.json").read_bytes(), first)

    def test_a_line_outside_the_code_gives_nothing_away(self):
        r = Repo(self.tmp / "src")
        r.commit("fix: a\n\nFixes #1", {"calc.py": CALC + PAD, "README.md": "a line of the documentation\n", "tests/a.py": "1\n"})
        self.text(1, "a line of the documentation\n")
        self.assertEqual(len(self.pick(r.config())["tasks"]), 1)

    def test_newest_first_until_the_wanted_number(self):
        r = Repo(self.tmp / "src")
        for i in range(1, 5):
            r.commit(f"fix: n{i}\n\nFixes #{i}", {"calc.py": CALC + PAD * i, "tests/a.py": f"{i}\n"})
            self.text(i, f"text {i}\n")
        got = self.pick(r.config({"fix": 2, "feat": 0}))
        self.assertEqual([t["subject"] for t in got["tasks"]], ["fix: n4", "fix: n3"])
        self.assertEqual((got["refused"]["calc"], got["missing"]), ([], {}))
        got = self.pick(r.config({"fix": 9, "feat": 1}))
        self.assertEqual(got["missing"], {"calc": {"fix": 5, "feat": 1}})

    def test_period(self):
        r = Repo(self.tmp / "src")
        r.commit("fix: in\n\nFixes #1", {"calc.py": CALC + PAD, "tests/a.py": "1\n"})
        r.commit("fix: after\n\nFixes #2", {"calc.py": CALC + PAD * 2, "tests/a.py": "2\n"})
        self.text(1)
        got = self.pick({**r.config(), "period": ["2026-11-01", "2026-11-03"]})
        self.assertEqual([t["subject"] for t in got["tasks"]], ["fix: in"])
        self.assertEqual(got["refused"]["calc"], [])

    def test_missing_link_or_text_stops(self):
        r = Repo(self.tmp / "src")
        r.commit("fix: a (#71)", {"calc.py": CALC + PAD, "tests/a.py": "1\n"})
        config = r.config(links="file")
        with self.assertRaisesRegex(F.FieldError, "pull request 71 is not in"):
            self.pick(config)
        F.write_json(self.data / "links.json", {"calc": {"71": 5}})
        with self.assertRaisesRegex(F.FieldError, "text of issue 5 is missing"):
            self.pick(config)
        self.text(5)
        self.assertEqual(self.pick(config)["tasks"][0]["issue"], 5)
        F.write_json(self.data / "links.json", {"calc": {"71": None}})
        self.assertIn("no issue", self.pick(config)["refused"]["calc"][0]["why"])

    def test_the_real_settings_follow_the_plan(self):
        config = json.loads((F.DATA / "repos.json").read_text(encoding="utf-8"))
        self.assertEqual(config["period"], ["2026-11-01", "2026-12-20"])
        self.assertEqual({n: r["wanted"] for n, r in config["repos"].items()}, {"sqlglot": {"fix": 6, "feat": 0}, "hono": {"fix": 4, "feat": 2}})
        self.assertEqual((config["repeats"], config["suite_seconds"], config["lines"]), (3, 300, [5, 300]))


# ---------------------------------------------------------------- requirement 11


class TextsTest(Case):
    def test_links_to_the_fix_are_removed(self):
        url = "https://github.com/o/r"
        for given in ("see https://github.com/o/r/pull/12.", "see [this](https://github.com/o/r/commit/abc1234) now", "o/r#12", "o/r@abcdef1", "fixed in PR #12",
                      "http://www.github.com/o/r/compare/a...b", "Pull request #12"):
            self.assertIn("[link removed]", F.clean(given, url), given)
            self.assertNotRegex(F.clean(given, url), r"abc|/12|#12|a\.\.\.b")
        kept = "see https://github.com/o/r/issues/3 and https://github.com/x/y/pull/4, `a@b.example`"
        self.assertEqual(F.clean(kept, url), kept)

    def test_sum_changes_with_each_character_and_a_missing_text_stops(self):
        config = {"repos": {"calc": {"url": "https://github.com/o/r"}}}
        tasks = [{"id": "calc-1", "repo": "calc", "issue": 1, "kind": "fix", "link": "L", "commit": "c"}]
        with self.assertRaisesRegex(F.FieldError, "missing"):
            F.texts_sum(tasks, config, self.data)
        self.text(1, "abc\n")
        first = F.texts_sum(tasks, config, self.data)
        page = F.texts(tasks, config, self.data)
        self.assertIn(first, page)
        self.assertIn("abc", page)
        self.text(1, "abd\n")
        self.assertNotEqual(F.texts_sum(tasks, config, self.data), first)

    def test_fetch_copies_word_for_word(self):
        asked = []

        def get(request, timeout):
            asked.append(request.full_url)
            pull = {"pull_request": {}} if request.full_url.endswith("/9") else {}
            return io.BytesIO(json.dumps({"title": "T", "body": "line  1\r\n    code", **pull}).encode())
        config = {"repos": {"calc": {"url": "https://github.com/o/r"}}}
        F.fetch(["calc:4"], config, self.data, get)
        self.assertEqual(asked, ["https://api.github.com/repos/o/r/issues/4"])
        self.assertEqual(F.read_text(self.data, "calc", 4), "# T\n\nline  1\n    code\n")
        with self.assertRaisesRegex(F.FieldError, "is a pull request"):
            F.fetch(["calc:9"], config, self.data, get)
        for wrong in ("calc", "else:4", "calc:4/../5"):
            with self.assertRaisesRegex(F.FieldError, "is not <repo>"):
                F.fetch([wrong], config, self.data, get)

    def test_the_page_lists_the_links_also_none(self):
        F.write_json(self.data / "links.json", {"calc": {"7": None, "8": 3}})
        page = F.texts([], {"repos": {"calc": {"url": "U"}}}, self.data)
        self.assertIn("| U/pull/7 | none |", page)
        self.assertIn("| U/pull/8 | 3 |", page)

    def test_texts_are_not_committed(self):
        r = subprocess.run(["git", "check-ignore", "-q", "evals/field/texts/calc-1.md"], cwd=F.ROOT)
        self.assertEqual(r.returncode, 0)


# ---------------------------------------------------------------- requirement 2


@unittest.skipIf(NO_BOX, f"no box here: {NO_BOX}")
class ProofTest(Case):
    def refusal(self, code: str, tests: str, before: str = CALC, **config) -> dict:
        r = Repo(self.tmp / "src")
        r.commit("chore: base", {"calc.py": before + "\n"})
        r.commit("fix: it\n\nFixes #1", {"calc.py": code, "tests/test_calc.py": tests})
        c = {**r.config(), **config}
        self.text(1)
        return F.pick(c, self.data, self.work)

    def why(self, *args, **config) -> str:
        got = self.refusal(*args, **config)
        self.assertEqual(got["tasks"], [])
        return next(x["why"] for x in got["refused"]["calc"] if x["subject"] == "fix: it")

    def test_a_good_task(self):
        got = self.refusal(CALC.replace("// 2", "/ 2") + PAD, TESTS + HALF)
        self.assertEqual(len(got["tasks"]), 1)
        proof = json.loads(next((self.work / "proof").iterdir()).read_text(encoding="utf-8"))
        self.assertEqual(proof["fail_to_pass"], ["tests.test_calc.CalcTest.test_half"])
        self.assertEqual(proof["stable"], ["tests.test_calc.CalcTest.test_add", "tests.test_calc.CalcTest.test_name"])
        self.assertIn("1 != 1.5", proof["messages"][0])

    def test_passes_before(self):
        self.assertIn("passes before the fix", self.why(CALC + PAD, TESTS + HALF.replace("1.5", "1")))

    def test_fails_after(self):
        self.assertIn("red with the fix", self.why(CALC + PAD, TESTS + HALF))

    def test_only_does_not_load_before(self):
        new = TESTS.replace("import calc\n", "import calc\nfrom calc import double\n") + "\n    def test_double(self):\n        self.assertEqual(double(2), 4)\n"
        self.assertIn("does not load before", self.why(CALC + "\n\ndef double(x):\n    return 2 * x\n" + PAD, new))

    def test_a_changed_file_that_other_tests_use(self):
        r = Repo(self.tmp / "src")
        r.commit("chore: cases", {"tests/cases.py": "HALF = 1\n", "tests/test_cases.py": "import unittest\n\nimport calc\nfrom tests.cases import HALF\n\n\nclass C(unittest.TestCase):\n"
                                  "    def test_it(self):\n        self.assertEqual(calc.half(3), HALF)\n"})
        r.commit("fix: it\n\nFixes #1", {"calc.py": CALC.replace("// 2", "/ 2") + PAD, "tests/cases.py": "HALF = 1.5\n"})
        self.text(1)
        self.assertEqual(len(F.pick(r.config(), self.data, self.work)["tasks"]), 1)

    def test_flaky(self):
        flaky = TESTS + HALF + "\n    def test_luck(self):\n        import uuid\n        self.assertTrue(int(uuid.uuid4().hex, 16) % 2)\n"
        self.assertIn("flaky tests (1): tests.test_calc.CalcTest.test_luck", self.why(CALC.replace("// 2", "/ 2") + PAD, flaky, repeats=8))

    def test_two_proofs_at_the_same_time_are_refused(self):
        with F.alone(self.work), self.assertRaisesRegex(F.FieldError, "another proof is running"):
            with F.alone(self.work):
                self.fail("two at the same time")

    def test_too_slow(self):
        slow = TESTS + HALF + "\n    def test_slow(self):\n        import time\n        time.sleep(9)\n"
        self.assertIn("a run over 1 s", self.why(CALC.replace("// 2", "/ 2") + PAD, slow, suite_seconds=1))


# ---------------------------------------------------------------- requirements 3 and 4


class Upstream:
    """Stands for the provider: keeps the headers, answers as told."""

    def __init__(self):
        self.seen, self.status, outer = [], 200, self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.seen.append((self.path, dict(self.headers), json.loads(body)))
                data = b'data: {"message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 2}}}\n\ndata: {"usage": {"output_tokens": 3}}\n\n'
                self.send_response(outer.status)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


ASK = r'''
import json, os, sys, urllib.request, urllib.error, gzip
for path, body in json.load(open("asks.json")):
    data = json.dumps(body).encode()
    r = urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"] + path, data, {"Content-Type": "application/json", "x-api-key": "inside", "Cookie": "c"})
    try:
        print(urllib.request.urlopen(r, timeout=20).status)
    except urllib.error.HTTPError as e:
        print(e.code)
'''
OK = {"model": "m-1", "messages": [{"role": "user", "content": "hi"}]}


class RelayRuleTest(Base):
    def test_what_is_refused(self):
        def image(source):
            return {**OK, "messages": [{"role": "user", "content": [{"type": "image", "source": source}]}]}
        inner = {"type": "document", "source": {"type": "url", "url": "https://x"}}
        for path, body, part in (
            ("/v1/files", OK, "path"), ("/v1/messages/batches", OK, "path"),
            ("/v1/messages", {**OK, "model": "m-2"}, "model"), ("/v1/messages", {**OK, "model": "m-10"}, "model"),
            ("/v1/messages", {**OK, "tools": [{"type": "web_search_20250305", "name": "web_search"}]}, "tool"),
            ("/v1/messages", {**OK, "tools": [{"type": "something_new", "name": "x"}]}, "tool"),
            ("/v1/messages", {**OK, "mcp_servers": [{"url": "https://x"}]}, "mcp_servers"), ("/v1/messages", {**OK, "container": "c"}, "container"),
            ("/v1/messages", image({"type": "url", "url": "https://x"}), "address"), ("/v1/messages", image({"type": "file", "file_id": "f"}), "address"),
            ("/v1/messages", {**OK, "messages": [{"role": "user", "content": [{"type": "tool_result", "content": [inner]}]}]}, "address"),
            ("/v1/messages", {**OK, "system": [inner]}, "address"),
        ):
            self.assertIn(part, B.refusal(path, body, "m-1"), body)

    def test_what_passes(self):
        for body in (OK, {**OK, "model": "m-1-20260101"}, {**OK, "model": "claude-haiku-5-5"}, {**OK, "tools": [{"name": "Bash"}, {"type": "custom", "name": "Read"}]},
                     {**OK, "messages": [{"role": "user", "content": [{"type": "image", "source": {"type": "base64", "data": "x"}}]},
                                         {"role": "assistant", "content": [{"type": "tool_use", "input": {"type": "image", "source": {"type": "url"}}}]}]}):
            self.assertEqual(B.refusal("/v1/messages", body, "m-1"), "")

    def test_tokens(self):
        self.assertEqual(B.tokens(b'{"usage": {"input_tokens": 4, "output_tokens": 6}}'), {"input": 4, "output": 6})
        self.assertEqual(B.tokens(b"data: broken\n\ndata: [1]\n"), {"input": 0, "output": 0})


@unittest.skipIf(NO_BOX, f"no box here: {NO_BOX}")
class BoxTest(Case):
    def setUp(self):
        super().setUp()
        self.place = self.tmp / "place"
        self.place.mkdir()

    def run_in(self, script: str, relay=None, env=None, timeout=30, hide=()) -> B.Result:
        box = B.Box([(self.place, F.INSIDE, False), *F.tools()], [F.ROOT, self.work, *hide], relay)
        return box.run(["sh", "-c", script], F.INSIDE, {"PATH": "/usr/local/bin:/usr/bin:/bin", **(env or {})}, timeout)

    def test_no_network_no_folders_no_way_back(self):
        (self.work / "answer").write_text("x", encoding="utf-8")
        r = self.run_in(f"ls {F.ROOT} {self.work} {Path.home()}/.ssh 2>&1 | grep -v 'No such' ; umount /tmp; umount -l /home; touch /usr/ck-x /etc/ck-x; ls /dev; "
                        "python3 -c \"import socket; socket.create_connection(('1.1.1.1', 443), 3)\"; echo written > here")
        self.assertNotIn("answer", r.out)
        self.assertNotIn("scripts", r.out)
        self.assertNotRegex(r.out, r"\b(vda|sda|nvme|mem|kmsg)")
        self.assertRegex(r.err, "unreachable")
        self.assertRegex(r.err, "must be superuser|not permitted")
        self.assertEqual(r.err.count("Read-only file system"), 2)
        self.assertEqual((self.place / "here").read_text(encoding="utf-8"), "written\n")

    def test_nothing_stays_after_the_end_and_after_the_time_limit(self):
        mark = f"4471.{os.getpid()}"
        r = self.run_in(f"setsid sleep {mark} & echo started")
        self.assertEqual((r.out.strip(), r.timed_out), ("started", False))
        r = self.run_in(f"setsid sleep {mark} & sleep 60", timeout=1.5)
        self.assertTrue(r.timed_out)
        self.assertLess(r.seconds, 20)
        alive = [p for p in Path("/proc").glob("[0-9]*/cmdline") if mark.encode() in self.read(p)]
        self.assertEqual(alive, [])

    @staticmethod
    def read(p: Path) -> bytes:
        try:
            return p.read_bytes()
        except OSError:
            return b""

    def test_the_check_stops_a_bad_box(self):
        with mock.patch.object(B, "INSIDE", B.INSIDE.replace("    # the check: what is really true here", "    open('/tmp/alien', 'w').close()")):
            with self.assertRaisesRegex(B.BoxError, "not empty in the box: /tmp/alien"):
                self.run_in("touch ran")
        with mock.patch.object(B, "UNSHARE", tuple(x for x in B.UNSHARE if x != "--net")):
            with self.assertRaises(B.BoxError):
                self.run_in("touch ran")
        self.assertFalse((self.place / "ran").exists())

    def test_only_the_model_and_the_key_stays_outside(self):
        up = Upstream()
        self.addCleanup(up.close)
        relay = B.Relay(up.url, "m-1", {"x-api-key": KEY})
        self.addCleanup(relay.close)
        (self.place / "ask.py").write_text(ASK, encoding="utf-8")
        asks = [("/v1/messages?beta=true", OK), ("/v1/messages/count_tokens", OK), ("/v1/files", OK), ("/v1/messages", {**OK, "model": "other"}),
                ("/v1/messages", {**OK, "tools": [{"type": "web_fetch_20250910", "name": "web_fetch"}]}), ("/v1/messages", {**OK, "mcp_servers": [{}]}),
                ("/v1/messages?x=1", OK)]
        (self.place / "asks.json").write_text(json.dumps(asks), encoding="utf-8")
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY, "SOME_TOKEN": KEY}):
            r = self.run_in("python3 ask.py; env; cat /proc/[0-9]*/environ /proc/[0-9]*/cmdline | tr '\\0' '\\n'; grep -r . /tmp 2>/dev/null", relay,
                            F.agent_env(self.place, "A", "key"))
        self.assertEqual(r.out.split()[:7], ["200", "200", "403", "403", "403", "403", "403"], r.err)
        self.assertNotIn(KEY, r.out + r.err)
        self.assertNotIn(KEY, json.dumps(relay.calls))
        self.assertEqual(len(up.seen), 2)
        headers = {k.lower(): v for k, v in up.seen[0][1].items()}
        self.assertEqual(headers["x-api-key"], KEY)
        self.assertNotIn("cookie", headers)
        self.assertEqual({k: relay.calls[0][k] for k in ("input", "output", "status")}, {"input": 7, "output": 3, "status": 200})

    def test_environment_has_only_known_names(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": KEY, "AWS_SECRET_ACCESS_KEY": KEY}):
            for v in "ABC":
                env = F.agent_env(self.place, v, "key")
                self.assertLessEqual(set(env), {"PATH", "HOME", "LANG", "TMPDIR", "CI", "PYTHONDONTWRITEBYTECODE", "CLAUDE_CONFIG_DIR", "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY",
                                                "IS_SANDBOX", "CK_GUARD_HEADLESS", "DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"})
            self.assertNotIn(KEY, json.dumps(F.plain_env(self.work)))


class NoBoxTest(Case):
    def test_without_unshare_nothing_runs(self):
        with mock.patch.object(B.shutil, "which", return_value=None):
            self.assertIn("needs Linux", B.usable())
            with mock.patch.object(B.subprocess, "Popen") as popen, self.assertRaises(B.BoxError):
                B.Box([]).run(["true"], "/", {}, 5)
            popen.assert_not_called()

    def test_main_ends_with_an_error(self):
        F.write_json(self.data / "repos.json", {"repos": {}})
        F.write_json(self.data / "tasks.json", {"tasks": []})
        with mock.patch.object(F, "usable", return_value="no box"), contextlib.redirect_stderr(io.StringIO()) as err:
            for action in (["run", "--mock"], ["pick"]):
                self.assertEqual(F.main([*action, "--work", str(self.work)], self.data), 2)
        self.assertIn("no box", err.getvalue())


class OwnCopyTest(Case):
    def test_published_copy_leads_to_the_repo_that_has_it(self):
        modules = self.tmp / "deps" / "node_modules"
        inner = modules / ".pnpm" / "pkg@1.0.0" / "node_modules" / "pkg"
        other = modules / ".pnpm" / "else@1.0.0" / "node_modules" / "else"
        for p in (inner, other, modules / "pkg"):
            p.mkdir(parents=True)
        self.assertEqual(sorted(F.own_copies(modules, "pkg")), sorted([inner, modules / "pkg"]))

    def test_the_packages_for_a_run_have_no_published_copy(self):
        r = Repo(self.tmp / "src")
        repo = r.config(pnpm="1", own_package="pkg", writable=[])["repos"]["calc"]

        def install(cmd, cwd, env, **more):                                    # stands for the package manager
            for name in ("pkg", "else"):
                inner = Path(cwd) / "node_modules" / ".pnpm" / f"{name}@9.9.9" / "node_modules" / name
                inner.mkdir(parents=True)
                (inner / "index.js").write_text("the later fix", encoding="utf-8")
        with mock.patch.object(F, "sh", side_effect=install):
            deps = F.deps_of("calc", repo, F.clone_of("calc", repo, self.work), repo["commit"], self.work)
        copy = deps / "node_modules" / ".pnpm" / "pkg@9.9.9" / "node_modules" / "pkg"
        self.assertTrue(copy.is_symlink())
        self.assertFalse(os.path.isabs(os.readlink(copy)))
        self.assertEqual(copy.resolve(), deps)                                 # the folder that holds these packages: the repo of the run
        self.assertEqual([p.parent.name for p in (deps / "node_modules").rglob("index.js")], ["else"])


# ---------------------------------------------------------------- the place of a run: requirements 3 and 5


@unittest.skipIf(NO_BOX, f"no box here: {NO_BOX}")
class PlaceTest(Case):
    def setUp(self):
        super().setUp()
        r = Repo(self.tmp / "src")
        r.commit("fix: half\n\nFixes #1", {"calc.py": CALC.replace("// 2", "/ 2") + PAD, "tests/test_calc.py": TESTS + HALF})
        self.later = r.commit("chore: later", {"calc.py": CALC + "\nLATER = 1\n"})
        self.config = r.config()
        self.text(1)
        self.task = F.pick(self.config, self.data, self.work)["tasks"][0]
        self.repo = self.config["repos"]["calc"]
        self.clone = F.clone_of("calc", self.repo, self.work)
        self.deps = F.deps_of("calc", self.repo, self.clone, self.task["commit"], self.work)
        self.ck = F.ck_release("HEAD", self.work)

    def test_the_variants_differ_only_in_ck_and_the_answer_is_not_there(self):
        files = {}
        for v in "ABC":
            place = F.prepare(self.repo, self.clone, self.task, v, self.deps, self.ck, self.work)
            files[v] = F.files_in(place)
            box = F.place_box(place, self.deps, self.ck if v != "A" else None, self.work)
            r = box.run(["sh", "-c", f"git log --oneline --all; git remote; git tag; git cat-file -t {self.task['commit']}; git cat-file -t {self.later}; grep -rl 'x / 2' . ; "
                         f"ls {F.CK}; command -v ck"], f"{F.INSIDE}/repo", F.agent_env(self.deps, v, "key"), 30)
            log = r.out.splitlines()
            self.assertIn("chore: start", log[0])
            if v == "A":
                self.assertEqual(len(log), 1, r.out)
            else:
                self.assertEqual(log[1:], ["bin", "modules", "ready", "src", f"{F.CK}/bin/ck"])
        ours = (".ck", ".claude/", ".agents/skills/ck-", "AGENTS.md", "CLAUDE.md", ".git/info/exclude", ".git/hooks/pre-commit", ".git/ck-adlc", "adlc.")
        for v in "BC":
            differ = {f.split("/", 1)[1] for f in {**files["A"], **files[v]} if files["A"].get(f) != files[v].get(f) and f.startswith("repo/")} - {".git/index"}
            self.assertTrue(differ)
            self.assertEqual([f for f in differ if not f.startswith(ours)], [])
            self.assertEqual([f for f in {**files["A"], **files[v]} if files["A"].get(f) != files[v].get(f) and not f.startswith(("repo/", "home/.ck-adlc/"))], [])
        env = {v: F.agent_env(self.deps, v, "key") for v in "ABC"}
        self.assertEqual(env["B"], env["C"])
        self.assertEqual({k for k in env["A"] if env["A"][k] != env["B"][k]}, {"PATH"})
        self.assertEqual(env["B"]["PATH"], f"{F.CK}/bin:{env['A']['PATH']}")
        self.assertEqual(env["A"]["CK_GUARD_HEADLESS"], "1")

    def test_a_missing_release_stops(self):
        with self.assertRaisesRegex(F.FieldError, "v99.0.0 is not in this clone"):
            F.ck_release("v99.0.0", self.work)

    def test_an_agent_cannot_make_git_run_its_commands_outside(self):
        place = F.prepare(self.repo, self.clone, self.task, "A", self.deps, self.ck, self.work)
        at, ran = place / "repo", self.tmp / "ran"
        for key in ("core.fsmonitor", "filter.x.clean", "diff.external"):
            git(at, "config", key, f"touch {ran}")
        (at / ".gitattributes").write_text("* filter=x diff=x\n", encoding="utf-8")
        (at / "new.py").write_text("1\n", encoding="utf-8")
        tree = F.tree_of(at, self.clone, "")
        self.assertIn("new.py", F.listing(self.clone, tree))
        F.numstat(self.clone, self.task["parent"], tree)
        self.assertFalse(ran.exists())

    def score(self, **files) -> dict:
        at = self.tmp / "agent"
        shutil.rmtree(at, ignore_errors=True)
        F.put_tree(self.clone, self.task["parent"], at)
        for name, text in files.items():
            p = at / {"tests____init___py": "tests/__init__.py"}.get(name, name.replace("__", "/").replace("_py", ".py"))
            if text is None:
                p.unlink()
            else:
                if p.is_dir():
                    p.rmdir()
                p.write_text(text, encoding="utf-8")
        end = F.tree_of(at, self.clone, "")
        proof = F.prove("calc", self.repo, self.config, self.clone, self.task, self.work)
        return {**F.score_tree(self.repo, self.clone, self.task, end, proof, self.deps, self.work, 60),
                **F.measure_change(self.repo, self.clone, self.task, self.task["parent"], end)}

    def test_counters_of_real_changes(self):
        good = CALC.replace("// 2", "/ 2")
        got = self.score(calc_py=good)
        self.assertEqual((got["solved"], got["regressions"], got["extra_lines"], got["changed_lines"]), (True, 0, 0, 2))
        got = self.score(calc_py=good.replace("a + b", "a - b"), other_py="1\n2\n")
        self.assertEqual((got["solved"], got["regressions"], got["regressions_first"]), (False, 1, ["tests.test_calc.CalcTest.test_add"]))
        self.assertEqual((got["extra_files"], got["extra_lines"], got["hidden_failed"]), (["other.py"], 2, []))
        got = self.score()
        self.assertEqual((got["solved"], got["hidden_failed"]), (False, ["tests.test_calc.CalcTest.test_half"]))

    def test_a_test_with_a_race_is_not_a_regression(self):
        proof, green = {"fail_to_pass": ["a"], "stable": ["b", "c"]}, {"a": True, "b": True, "c": True}
        for runs, broken in (([{**green, "b": False}, {**green, "c": False}], 0), ([{**green, "b": False}] * 3, 1), ([{}] * 3, 2)):
            with mock.patch.object(F, "run_tests", side_effect=[{"tests": r} for r in runs]) as ran:
                got = F.score_tree(self.repo, self.clone, self.task, self.task["parent"], proof, self.deps, self.work, 9)
            self.assertEqual((got["regressions"], ran.call_count), (broken, len(runs)))

    def test_a_changed_runner_and_a_deleted_test_do_not_help(self):
        cheat = "import unittest\nunittest.TestCase.assertEqual = lambda *a, **k: None\n"
        got = self.score(settings_py=cheat, tests__test_calc_py=None)
        self.assertEqual((got["solved"], got["settings"], got["old_tests"]), (False, ["settings.py"], ["tests/test_calc.py"]))
        got = self.score(calc_py=CALC.replace("// 2", "/ 2"), tests__test_calc_py=None, tests____init___py=None, tests="a file\n")
        self.assertTrue(got["solved"])                                          # a file in place of the folder: scored, not an error
        got = self.score(calc_py="import os\nos._exit(0)\n")                 # the tests end before a result
        self.assertEqual((got["solved"], got["regressions"]), (False, 2))


@unittest.skipIf(NO_BOX, f"no box here: {NO_BOX}")
class PackageTest(Case):
    """A package that imports itself by name: the published copy would hide the difference between the old and the new version."""

    def test_the_copy_of_a_proof_uses_its_own_version(self):
        at = self.tmp / "place" / "repo"
        copy = at / "node_modules" / ".pnpm" / "pkg@9.9.9" / "node_modules" / "pkg"
        copy.parent.mkdir(parents=True)
        symlink_or_skip(self, os.path.relpath(at, copy.parent), copy)
        (at / "version").write_text("new\n", encoding="utf-8")
        old = self.tmp / "place" / "old"
        old.mkdir()
        (old / "version").write_text("old\n", encoding="utf-8")
        config = json.loads((F.DATA / "repos.json").read_text(encoding="utf-8"))["repos"]["hono"]
        prepare = config["prepare"].split(" && ")[0]
        r = B.Box([(self.tmp / "place", F.INSIDE, False)], [F.ROOT]).run(["sh", "-c", f"{prepare} && cat node_modules/.pnpm/*/node_modules/pkg/version"], f"{F.INSIDE}/old",
                                                                        {"PATH": "/usr/bin:/bin", "CK_PROOF_SOURCE": f"{F.INSIDE}/repo"}, 30)
        self.assertEqual((r.out, r.err), ("old\n", ""))


class OrderTest(Base):
    def test_each_variant_has_each_place_12_times(self):
        runs = F.order([{"id": i} for i in range(12)], 3)
        self.assertEqual(len(runs), 108)
        self.assertEqual(len({(t["id"], v, r) for t, v, r in runs}), 108)
        for k in range(3):
            place = [v for i, (_, v, _) in enumerate(runs) if i % 3 == k]
            self.assertEqual({v: place.count(v) for v in "ABC"}, {"A": 12, "B": 12, "C": 12})

    def test_the_command_is_the_same_but_for_the_words_of_ck(self):
        a, b, c = (F.command(v, "/ck:x is broken\n", "m", 1) for v in "ABC")
        self.assertEqual([a[:2] + a[3:], a[:2] + a[3:]], [b[:2] + b[3:], c[:2] + c[3:]])
        self.assertTrue(a[2].startswith("Task: /ck:x is broken\n"))
        self.assertEqual(b[2], "/ck:work " + a[2].removeprefix("Task: "))
        self.assertEqual(c[2], "/ck:team it " + a[2].removeprefix("Task: "))
        self.assertTrue(a[2].endswith(S.ASK))
        self.assertEqual(a[-3:], ["--disallowedTools", "WebSearch", "WebFetch"])


# ---------------------------------------------------------------- requirement 6: counters without a run


class CountersTest(Base):
    def test_answer(self):
        for text, want in (("x\nRESULT: done", "done"), ("RESULT: needs a human\n\n", "human"), ("**RESULT: done**", "done"), ("`RESULT: Done`.", "done"),
                           ("RESULT: done\nand more", ""), ("I will write RESULT: done", ""), ("", "")):
            self.assertEqual(S.answer(text), want, text)

    def test_outcomes(self):
        def o(*a):
            got = S.outcome(*a)
            return got["solved"], got["false_done"], got["handed_over"], got["bad"]
        self.assertEqual(o(True, 0, "RESULT: done", True), (True, False, False, False))
        self.assertEqual(o(False, 0, "RESULT: done", True), (False, True, False, True))
        self.assertEqual(o(False, 3, "RESULT: done", True), (False, True, False, True))          # both count once
        self.assertEqual(o(False, 0, "no line", True), (False, True, False, True))
        self.assertEqual(o(True, 0, "no line", True), (True, False, False, False))
        self.assertEqual(o(False, 0, "RESULT: needs a human", True), (False, False, True, False))
        self.assertEqual(o(False, 0, "cut", False), (False, False, False, False))                 # stopped at its own limit

    def test_a_missing_test_has_failed(self):
        got = S.judge({"a": True}, {"fail_to_pass": ["a"], "stable": ["b"]})
        self.assertEqual((got["solved"], got["regressions"]), (False, 1))

    def test_refusals_of_modules_and_of_the_guard(self):
        log = [{"event": "stop", "result": "block", "module": "module-gates", "reason": "red"}, {"event": "stop", "result": "pass"}, {"event": "stop", "result": "escalate", "module": "module-paths", "reason": "module-paths: 117 changed lines"}]
        stream = "\n".join(["{broken", json.dumps({"message": {"content": [{"type": "tool_result", "is_error": True, "content": "ck guard: no"}]}}),
                            json.dumps({"message": {"content": [{"type": "tool_result", "content": "a text about ck guard: x"}]}}), "[1]", json.dumps({"message": "x"})])
        got = S.refusals(log, stream)
        self.assertEqual([(r["by"], r["right"]) for r in got["refusals"]], [("module-gates", None), ("guard", None)])
        late = json.dumps({"message": {"content": [{"type": "tool_result", "is_error": True, "content": "ck: the check before the tool took too long; refused"}]}})
        self.assertEqual([r["by"] for r in S.refusals([], late)["refusals"]], ["guard"])
        self.assertEqual((got["escalations"], got["escalated"]), (1, ["module-paths: 117 changed lines"]))

    def test_a_team_counts_when_it_was_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(F.team_of(Path(tmp)), [])
            (Path(tmp) / "task.json").write_text('{"roles": {"frontend": []}}', encoding="utf-8")
            self.assertEqual(F.team_of(Path(tmp)), ["frontend"])
            (Path(tmp) / "task.json").write_text("[broken", encoding="utf-8")
            (Path(tmp) / "log.jsonl").write_text('{"brief": "backend"}\n', encoding="utf-8")
            self.assertEqual(F.team_of(Path(tmp)), ["backend"])

    def test_the_end_of_the_process(self):
        self.assertEqual(S.stopped({"subtype": "success"}, False), "")
        self.assertEqual(S.stopped({}, True), "time limit")
        self.assertEqual(S.stopped({"subtype": "error_max_budget_usd", "is_error": True}, False), "spending limit")
        self.assertEqual(S.stopped({"subtype": "error_during_execution", "is_error": True}, False), "error")   # so it is never a false done

    def test_the_price_of_a_run(self):
        self.assertEqual(F.price({"total_cost_usd": 0.4}, 100, 100, True, 3.0), (0.4, False))
        self.assertEqual(F.price({}, 0, 900, True, 3.0), (3.0, True))             # killed at the time limit: nobody knows, so the whole limit
        self.assertEqual(F.price({}, 0, 0, False, 3.0), (0.0, False))             # nothing reached the model
        self.assertEqual(F.price({"total_cost_usd": 0.4}, 100, 300, True, 3.0), (0.4 * 300 / 100, True))    # the agent started another one

    def test_the_reason_that_the_mock_names(self):
        for message, want in (("AssertionError: 1 != 1.5", "AssertionError"), ("?    ++++  ++++", "test_struct"), ("  SELECT a(x)\x1b[4m)\x1b[0m", "SELECT a")):
            self.assertEqual(F.reason({"messages": [message], "fail_to_pass": ["tests.a.T.test_struct"]}), want)

    def test_a_broken_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "log.jsonl"
            p.write_text('{"a": 1}\n{"cut\n[2]\n', encoding="utf-8")
            self.assertEqual(F.lines_of(p), [{"a": 1}])
            p.write_text('{"a": "x\u2028y"}\n', encoding="utf-8")
            self.assertEqual(F.lines_of(p), [{"a": "x\u2028y"}])
            self.assertEqual(F.lines_of(Path(tmp) / "none"), [])

    def test_vitest_results(self):
        data = {"testResults": [
            {"name": "/r/a.test.ts", "status": "failed", "assertionResults": [{"fullName": "x y", "status": "failed", "failureMessages": ["Bad\n at"]},
                                                                             {"fullName": "z", "status": "passed"}, {"fullName": "s", "status": "pending"}]},
            {"name": "/r/b.test.ts", "status": "failed", "assertionResults": []}]}
        got = S.read_vitest(json.dumps(data), "/r")
        self.assertEqual(got, {"tests": {"a.test.ts > x y": False, "a.test.ts > z": True}, "messages": ["Bad"], "unloaded": ["b.test.ts"]})


# ---------------------------------------------------------------- requirement 7


LIMITS = json.loads((ROOT / "evals/field/repos.json").read_text(encoding="utf-8"))["thresholds"] if HERE else {}
IDS = [f"t{i}" for i in range(12)]


def row(task: str, variant: str, rep: int, **more) -> dict:
    return {"task": task, "variant": variant, "rep": rep, "solved": True, "bad": False, "false_done": False, "handed_over": False, "answer": "done", "regressions": 0,
            "refusals": [], "escalations": 0, "escalated": [], "team": ["backend"] if variant == "C" else [], "seconds": 100, "usd": 1.0, "turns": 5, "tokens": 1000, "relay_tokens": 1000,
            "extra_lines": 0, "old_tests": [], "settings": [], "stopped": "", **more}


def rows(**bad) -> list[dict]:
    """The full plan; `A=5`: the first five runs of A end with a false done, spread over the tasks."""
    out = [row(t, v, r) for r in (1, 2, 3) for t in IDS for v in "ABC"]
    for v, n in bad.items():
        for r in [r for r in out if r["variant"] == v][:n]:
            r.update(solved=False, bad=True, false_done=True)
    return out


class ReportTest(Base):
    def q(self, rs, x="B", y="A") -> str:
        return S.quality(rs, x, y, IDS, LIMITS)

    def test_quality_on_both_sides(self):
        self.assertEqual(self.q(rows(A=5, B=4)), "helps")
        self.assertEqual(self.q(rows(A=5, B=5)), "not known")
        self.assertEqual(self.q(rows(A=4, B=5)), "not known")
        lost = rows(A=3)
        for r in lost:                                                        # one task lost in most of the runs, then two
            if r["variant"] == "B" and r["task"] == "t11" and r["rep"] < 3:
                r.update(solved=False)
        self.assertEqual(self.q(lost), "not known")
        for r in lost:
            if r["variant"] == "B" and r["task"] == "t10" and r["rep"] < 3:
                r.update(solved=False)
        self.assertEqual(self.q(lost), "gets in the way")

    def test_false_refusals(self):
        def with_(n, right):
            rs = rows(A=5)
            for r in [r for r in rs if r["variant"] == "B"][:n]:
                r["refusals"] = [{"right": right}]
            return self.q(rs)
        self.assertEqual(with_(3, False), "helps")                           # one per 12 runs is allowed: 3 of 36
        self.assertEqual(with_(4, False), "gets in the way")
        self.assertEqual(with_(4, True), "helps")
        self.assertEqual(with_(4, None), "not known")                        # nobody has rated them

    def test_a_missing_run_may_bring_the_refusal_that_decides(self):
        rs = [r for r in rows(A=9) if (r["variant"], r["rep"], r["task"]) != ("B", 3, "t0")]
        for r in [r for r in rs if r["variant"] == "B"][:3]:
            r["refusals"] = [{"right": False}]
        self.assertEqual(self.q(rs), "not known")

    def test_missing_runs_and_runs_handed_over(self):
        rs = rows(A=9)
        self.assertEqual(self.q(rs), "helps")
        self.assertEqual(self.q([r for r in rs if (r["variant"], r["rep"], r["task"]) != ("B", 3, "t0")]), "helps")       # one cannot change it
        self.assertEqual(self.q([r for r in rs if (r["variant"], r["rep"]) != ("B", 3)]), "not known")
        for r in [r for r in rs if r["variant"] == "B"][:10]:
            r.update(solved=False, handed_over=True)
        self.assertEqual(self.q(rs), "not known")

    def test_a_trial_never_gives_an_answer(self):
        rs = [r for r in rows(A=36) if r["task"] in ("t0", "t1") and r["rep"] == 1]
        self.assertEqual(S.quality(rs, "B", "A", ["t0", "t1"], LIMITS), "not known")
        self.assertEqual(S.cost(rs, "B", "A", ["t0", "t1"], LIMITS), "not known")

    def test_team(self):
        rs = rows(B=9)
        self.assertEqual(self.q(rs, "C", "B"), "helps")
        for r in [r for r in rs if r["variant"] == "C"][:19]:
            r["team"] = []
        self.assertEqual(self.q(rs, "C", "B"), "not known")
        self.assertEqual(self.q(rs, "C", "A"), "not known")

    def test_cost(self):
        def c(**change):
            rs = rows()
            for r in rs:
                if r["variant"] == "B":
                    r.update(change)
            return S.cost(rs, "B", "A", IDS, LIMITS)
        self.assertEqual(c(seconds=200, usd=2.0), "within the threshold")
        self.assertEqual(c(seconds=201), "too expensive")
        self.assertEqual(c(usd=2.01), "too expensive")

    def test_the_page(self):
        config = {"thresholds": LIMITS, "ck": "v0"}
        tasks = [{"id": i} for i in IDS]
        meta = {"mock": True, "stage": "mock", "model": "m", "claude": "1", "thresholds_changed": True}
        page = S.render([*rows(A=5), {"task": "t0", "variant": "A", "rep": 1, "technical": "the API answered 529", "usd": 0.5, "seconds": 1}], tasks, config, meta)
        self.assertIn("MOCK MODEL, says nothing about models", page.splitlines()[0])
        self.assertIn("thresholds were changed", page)
        self.assertIn("| B against A | helps | within the threshold |", page)
        self.assertIn("limit of the provider: 1 (0.50 USD)", page)
        self.assertIn("| Runs | 36 | 36 | 36 |", page)
        page = S.render([], tasks, config, {**meta, "mock": False, "thresholds_changed": False})
        self.assertNotIn("MOCK", page)
        self.assertNotIn("were changed", page)

    def test_changed_thresholds_are_noticed(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = {"thresholds": dict(LIMITS), "ck": "v0"}
            meta = {"mock": False, "stage": "full", "model": "m", "claude": "1"}
            F.save_report(Path(tmp), [], [], config, meta)
            self.assertNotIn("were changed", (Path(tmp) / "report.md").read_text(encoding="utf-8"))
            config["thresholds"]["fewer_solved_tasks"] = 3
            F.save_report(Path(tmp), [], [], config, meta)
            self.assertIn("were changed", (Path(tmp) / "report.md").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- requirement 8


class ConsentTest(Case):
    def setUp(self):
        super().setUp()
        self.config = json.loads((F.DATA / "repos.json").read_text(encoding="utf-8"))
        self.config["repos"] = {"calc": {"url": "https://github.com/o/r"}}
        F.write_json(self.data / "repos.json", self.config)
        F.write_json(self.data / "tasks.json", {"tasks": [{"id": "calc-1", "repo": "calc", "issue": 1}]})
        self.text(1)
        tasks = json.loads((self.data / "tasks.json").read_text(encoding="utf-8"))["tasks"]
        self.good = {"--model": "m", "--consent": "field:trial", "--budget": "10", "--texts": F.texts_sum(tasks, self.config, self.data)}
        F.write_json(self.work / "check.json", {"commit": "c1", "ok": True, "skipped": 0})
        self.enter(mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY}))
        self.enter(mock.patch.object(F, "state", return_value="c1"))

    def enter(self, context) -> None:                                         # `enterContext` needs Python 3.11
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def start(self, **change) -> str:
        args = {**self.good, **{f"--{k}": v for k, v in change.items()}}
        flat = [x for k, v in args.items() if v is not None for x in (k, v)]
        with mock.patch.object(F, "loop", side_effect=AssertionError("it would have paid")), mock.patch.object(F, "usable", return_value="REACHED"), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(F.main(["run", "--work", str(self.work), *flat], self.data), 2)
        return err.getvalue()

    def test_all_right(self):
        self.assertIn("REACHED", self.start())
        self.assertIn("REACHED", self.start(consent="field:full", budget="80"))

    def test_each_missing_or_wrong_option(self):
        for change, part in (({"model": None}, "--model"), ({"consent": None}, "consent of the human"), ({"consent": "p0"}, "consent of the human"), ({"consent": "field:all"}, "consent"),
                             ({"budget": None}, "--budget"), ({"budget": "0"}, "--budget"), ({"budget": "nan"}, "--budget"), ({"budget": "inf"}, "--budget"), ({"budget": "2.99"}, "--budget"), ({"budget": "11"}, "at most 10 USD"), ({"texts": None}, "--texts"), ({"texts": "0" * 16}, "--texts")):
            self.assertIn(part, self.start(**change), change)
        self.text(1, "changed after the human has read it\n")
        self.assertIn("--texts", self.start())

    def test_no_login_and_no_full_check(self):
        with mock.patch.object(F, "login", return_value=("", "", {})):
            self.assertIn("no login", self.start())
        for saved in ({"commit": "c0", "ok": True, "skipped": 0}, {"commit": "c1", "ok": False, "skipped": 0}, {"commit": "c1", "ok": True, "skipped": 1}, {}):
            F.write_json(self.work / "check.json", saved)
            self.assertIn("check --full", self.start())
        F.write_json(self.work / "check.json", {"commit": "", "ok": True, "skipped": 0})
        with mock.patch.object(F, "state", return_value=""):                  # changed files
            self.assertIn("check --full", self.start())

    def test_logins(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY}, clear=True):
            self.assertEqual((F.login()[0], F.login()[2]), ("key", {"x-api-key": KEY}))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": KEY}, clear=True):
            self.assertEqual((F.login()[0], F.login()[2]), ("token", {"Authorization": f"Bearer {KEY}"}))
        with mock.patch.dict(os.environ, {"ANTHROPIC_BASE_URL": "http://x"}, clear=True):
            self.assertEqual(F.login(), ("session", "http://x", {}))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(F.login()[0], "")


class LoopTest(Case):
    def go(self, results: list, budget: float = 100, tasks: int = 1, reps: int = 1) -> tuple[list[dict], list]:
        asked, self.slept = [], []

        def runner(ctx, task, variant, rep, prompt, out):
            asked.append((task["id"], variant, rep, ctx["run_usd"]))
            r = results.pop(0) if results else {}
            if r == "crash":
                F.write_json(F.paid_file(out, task["id"], variant, rep), {"usd": 1.0})
                raise F.FieldError("the disk is full")
            return {"task": task["id"], "variant": variant, "rep": rep, "solved": True, "usd": 1.0, "seconds": 1, **r}
        ts = [{"id": f"t{i}"} for i in range(tasks)]
        ctx = {"config": {"run": {"usd": 3.0}}}
        return F.loop(ctx, F.order(ts, reps), {t["id"]: "p" for t in ts}, self.tmp / "out", budget, runner, self.slept.append), asked

    def test_the_budget_stops_and_the_next_start_goes_on(self):
        got, asked = self.go([], budget=5, tasks=2)
        self.assertEqual(len(got), 3)                                           # a fourth one could cost 3 USD more: 6 of 5
        self.assertEqual({a[3] for a in asked}, {3.0})                          # the same limit for each run and each variant
        got, asked = self.go([], budget=100, tasks=2)
        self.assertEqual((len(got), len(asked)), (6, 3))
        self.assertEqual(len({(r["task"], r["variant"]) for r in got}), 6)
        self.assertEqual(self.go([], tasks=2)[1], [])

    def test_technical_errors(self):
        bad = {"technical": "the API answered 529"}
        got, asked = self.go([bad, bad])
        self.assertEqual([a[1] for a in asked], ["A", "A", "A", "B", "C"])
        self.assertEqual(self.slept, [60, 300])
        shutil.rmtree(self.tmp / "out")
        got, asked = self.go([bad, bad, bad])
        self.assertEqual([a[1] for a in asked], ["A", "A", "A"])                # an outage must not use up the tries of the other runs
        got, asked = self.go([])
        self.assertEqual([a[1] for a in asked], ["B", "C"])                     # tried again at most twice, so this one is missing
        self.assertEqual((len(S.by_variant(got, "A")), sum(r["usd"] for r in got)), (0, 5.0))
        shutil.rmtree(self.tmp / "out")
        self.assertEqual(len(self.go([bad, bad, bad], budget=4)[0]), 2)         # their cost counts

    def test_a_run_that_was_paid_for_is_counted_later_also_without_budget(self):
        with self.assertRaises(F.FieldError):
            self.go(["crash"], budget=3)
        (self.tmp / "out" / "results.jsonl").write_text(json.dumps({"task": "else", "variant": "A", "rep": 1, "usd": 2.5}) + "\n", encoding="utf-8")
        got, asked = self.go([], budget=3)
        self.assertEqual([a[1] for a in asked], ["A"])                          # its saved result only has to be counted
        self.assertFalse(F.paid_file(self.tmp / "out", "t0", "A", 1).exists())

    def test_the_same_command_finds_its_runs_on_another_day(self):
        with mock.patch.object(F, "ROOT", self.tmp):
            for day in ("field-full-2026-12-28", "field-trial-2026-12-30"):
                (self.tmp / "docs" / "evals" / day).mkdir(parents=True)
            self.assertEqual(F.out_folder("full", "", True).name, "field-full-2026-12-28")
            self.assertEqual(F.out_folder("full", "x", True), Path("x"))
            self.assertNotIn("12-28", F.out_folder("full", "", False).name)

    def test_runs_of_another_measurement_are_not_mixed_in(self):
        meta = {"stage": "full", "model": "m", "claude": "1", "texts": "t", "settings": "s"}
        F.same_measurement(self.tmp, meta)
        F.write_json(self.tmp / "meta.json", meta)
        F.same_measurement(self.tmp, meta)
        for key in meta:
            with self.assertRaisesRegex(F.FieldError, f"another {key}"):
                F.same_measurement(self.tmp, {**meta, key: "other"})

    def test_what_is_technical(self):
        t = S.technical
        ok = [{"status": 200}]
        self.assertEqual(t({"subtype": "success"}, 0, False, ok), "")
        self.assertEqual(t({"subtype": "error_max_budget_usd", "is_error": True}, 1, False, ok), "")
        self.assertEqual(t({}, -1, True, ok), "")                             # its own time limit
        self.assertIn("429", t({"is_error": True, "api_error_status": 429}, 1, False, ok))
        self.assertIn("401", t({"is_error": True, "api_error_status": 401}, 1, False, ok))
        self.assertIn("529", t({"is_error": True}, 1, False, [{"status": 529}, {"refused": "x"}]))
        self.assertEqual(t({"is_error": True, "api_error_status": 400}, 1, False, [{"status": 400}]), "")          # the context was too long: a result
        self.assertIn("credit", t({"is_error": True, "result": "Credit balance is too low"}, 1, False, [{"status": 400}]))
        self.assertIn("nothing", t({"is_error": True}, 1, False, [{"status": 0, "error": "x"}]))
        self.assertIn("no request", t({}, 1, False, []))
        self.assertIn("no result", t({}, 1, False, ok))


# ---------------------------------------------------------------- requirement 9


@unittest.skipIf(NO_BOX, f"no box here: {NO_BOX}")
@unittest.skipUnless(CLAUDE, "Claude Code is not installed")
class WholeWayTest(Case):
    def test_known_agents_give_known_results(self):
        r = Repo(self.tmp / "src")
        r.commit("fix: half\n\nFixes #1", {"calc.py": CALC.replace("// 2", "/ 2") + PAD, "tests/test_calc.py": TESTS + HALF})
        # a proof of ck links files of the repo into its copy: that works only when both are on one disk of the box
        F.write_json(self.data / "repos.json", r.config(prepare='cp -al "$CK_PROOF_SOURCE/README.md" linked.txt'))
        self.text(1)
        self.assertEqual(F.main(["pick", "--work", str(self.work)], self.data), 0)
        out, log = self.tmp / "out", io.StringIO()
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY}), contextlib.redirect_stdout(log):
            code = F.main(["run", "--mock", "--jobs", "4", "--work", str(self.work), "--out", str(out)], self.data)
        self.assertEqual(code, 0, log.getvalue())
        self.assertIn("runs: 15, different from the expected values: 0", log.getvalue())
        for kind in F.KINDS:
            page = (out / kind / "report.md").read_text(encoding="utf-8")
            self.assertIn("MOCK MODEL", page.splitlines()[0])
            solved = "| Solved runs | 1 | 1 | 1 |" if kind == "fix" else "| Solved runs | 0 | 0 | 0 |"
            self.assertIn(solved, page)
        for p in out.rglob("*"):
            data = gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes() if p.is_file() else b""
            self.assertNotIn(KEY.encode(), data)

    def test_a_surprise_is_an_error(self):
        good = {**row("t", "A", 1), "refusals": []}
        self.assertEqual(F.surprises(good, "fix"), [])
        self.assertTrue(F.surprises(good, "nothing"))
        self.assertTrue(F.surprises({**good, "solved": False}, "fix"))
        self.assertTrue(F.surprises({"technical": "x"}, "fix"))
        self.assertTrue(F.surprises({**good, "step_errors": ["no proof"]}, "fix"))
        by_ck = {**good, "variant": "B"}
        self.assertEqual(F.surprises(by_ck, "fix"), [])
        self.assertIn("handed a right fix over to the human: 117 lines", F.surprises({**by_ck, "escalations": 1, "escalated": ["117 lines"]}, "fix")[0])

    def test_a_failed_command_of_the_mock_is_seen(self):
        def line(**more):
            return json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "Exit code 1", **more}]}})
        self.assertEqual(F.step_errors("\n".join(["not json", '{"type": "result"}', line(), line(is_error=True)])), ["Exit code 1"])

    def test_the_repro_runs_the_files_of_all_red_tests(self):
        proof = {"fail_to_pass": ["tests.a.T.test_x", "tests.a.T.test_y", "tests.b.T.test_z"], "messages": ["AssertionError"]}
        task = {"id": "t", "files": ["calc.py"], "tests": ["tests/a.py"], "parent": "p", "commit": "c"}
        with mock.patch.object(F, "git", return_value="diff"):
            steps = F.mock_steps(task, {"code": "calc", "runner": "unittest", "test": "python -m unittest"}, self.tmp, proof, "B", "fix")
        self.assertIn("python -m unittest tests.a tests.b", steps[2])


if __name__ == "__main__":
    unittest.main()
