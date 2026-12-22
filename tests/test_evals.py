"""`scripts/evals.py` bez CLI: katalog P1, odczyt sesji trzech narzędzi, liczenie precyzji, kappy i rozrzutu."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import evals  # noqa: E402
from ck import modules  # noqa: E402
from mockmodel import Request  # noqa: E402


def jl(*events):
    return "\n".join(json.dumps(e) for e in events) + "\n"


class CatalogTest(unittest.TestCase):
    def test_catalog_is_a_valid_module_and_sizes_nest(self):
        for n in (20, 60, 180):
            files = {k: v.encode("utf-8") for k, v in evals.catalog(n).items()}
            mod = modules.validate(files)
            self.assertEqual(mod.name, "module-p1")
            self.assertEqual(len([k for k in files if k.endswith("SKILL.md")]), n)
        small = set(evals.catalog(20)) - {"ck-module.json"}
        self.assertLessEqual(small, set(evals.catalog(60)))
        self.assertLessEqual(set(evals.catalog(60)) - {"ck-module.json"}, set(evals.catalog(180)))
        with self.assertRaises(ValueError):
            evals.catalog(181)

    def test_topics_are_distinct_and_descriptions_realistic(self):
        tops = evals.topics()
        self.assertEqual(len({n for n, _, _ in tops}), 180)
        self.assertEqual(len({d for _, d, _ in tops}), 180)
        self.assertTrue(all(130 <= len(d) <= 170 for _, d, _ in tops))   # jak w prawdziwych katalogach
        self.assertTrue(all(":" not in d for _, d, _ in tops))            # bez dwukropka: YAML frontmattera

    def test_cases_spread_over_catalog_and_include_foreign(self):
        cs = evals.cases(180)
        targets = [c.target for c in cs if c.variant == "auto" and c.target]
        self.assertEqual(len(targets), 20)
        names = [n for n, _, _ in evals.topics()]
        self.assertGreater(max(names.index(t) for t in targets), 160)     # także koniec katalogu
        foreign = [c for c in cs if c.target is None]
        self.assertEqual(len(foreign), 10)
        cat = {n for n, _, _ in evals.topics()}
        for c in foreign:
            self.assertFalse(any(n in c.prompt for n in cat))
        self.assertEqual({c.variant for c in cs}, {"auto", "explicit", "command"})
        self.assertEqual(len(evals.cases(20, quick=True)), 4 * 3 + 2)
        self.assertEqual(evals.command_prompt("codex", "/ck:p1 koszyk-testy"), "$ck:p1 koszyk-testy")
        self.assertEqual(evals.command_prompt("claude", "/ck:p1 koszyk-testy"), "/ck:p1 koszyk-testy")


class ParseTest(unittest.TestCase):
    def test_claude_stream_json(self):
        out = jl({"type": "system", "subtype": "init", "skills": ["ck-harness", "ck-p1-a", "dataviz"]},
                 {"type": "assistant", "message": {"content": [
                     {"type": "tool_use", "name": "Skill", "input": {"skill": "ck-p1-a"}},
                     {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}},
                 {"type": "result", "is_error": False, "result": "CK-LOADED"})
        s = evals.parse_claude(out)
        self.assertEqual((s.skills, s.text, s.ok), (["ck-p1-a"], "CK-LOADED", True))
        self.assertEqual(evals.other_skills("claude", out), 2)
        self.assertIsNone(evals.other_skills("codex", out))
        self.assertFalse(evals.parse_claude("błąd\n").ok)

    def test_gemini_stream_json(self):
        out = jl({"type": "init"}, {"type": "tool_use", "tool_name": "activate_skill", "parameters": {"name": "ck-p1-a"}},
                 {"type": "message", "role": "assistant", "content": "CK-", "delta": True},
                 {"type": "message", "role": "assistant", "content": "LOADED", "delta": True},
                 {"type": "result", "status": "success"})
        s = evals.parse_gemini(out)
        self.assertEqual((s.skills, s.text, s.ok), (["ck-p1-a"], "CK-LOADED", True))

    def test_codex_exec_json_reads_skill_files(self):
        out = jl({"type": "turn.started"},
                 {"type": "item.completed", "item": {"type": "command_execution",
                                                     "command": "/bin/bash -lc 'cat .agents/skills/ck-p1-a/SKILL.md'"}},
                 {"type": "item.completed", "item": {"type": "command_execution", "command": "ls"}},
                 {"type": "item.completed", "item": {"type": "agent_message", "text": "CK-LOADED"}},
                 {"type": "turn.completed"})
        s = evals.parse_codex(out)
        self.assertEqual((s.skills, s.text, s.ok), (["ck-p1-a"], "CK-LOADED", True))

    def test_skill_steps_match_each_protocol(self):
        self.assertEqual(evals.skill_step("anthropic", "x").args, {"skill": "x"})
        self.assertEqual(evals.skill_step("gemini", "x").args, {"name": "x"})
        self.assertIn(".agents/skills/x/SKILL.md", evals.skill_step("openai", "x").args["cmd"])


class P1ScoreTest(unittest.TestCase):
    def row(self, target, skills, ok=True, variant="auto"):
        return {"tool": "claude", "size": 20, "variant": variant, "target": target, "skills": skills, "ok": ok}

    def test_precision_and_recall(self):
        rows = [self.row("ck-p1-a", ["ck-p1-a"]), self.row("ck-p1-b", []), self.row("ck-p1-c", ["ck-p1-x"]),
                self.row(None, ["ck-p1-y"]), self.row(None, ["ck-harness"]), self.row("ck-p1-d", [], ok=False)]
        s = evals.score_p1(rows)["claude/20/auto"]
        self.assertEqual((s["tp"], s["fn"], s["fp"], s["errors"], s["runs"]), (1, 2, 2, 1, 6))
        self.assertAlmostEqual(s["precision"], 1 / 3)
        self.assertAlmostEqual(s["recall"], 1 / 3)

    def test_visibility_counts_names_descriptions_and_alphabetical_tail(self):
        tops = evals.topics()[:20]
        shown = sorted(tops)[:15]                                 # opisy pierwszych 15 nazw alfabetycznie
        body = {"system": "\n".join(f"- {n}: {d}" for n, d, _ in shown) + "\n" + " ".join(n for n, _, _ in tops)}
        v = evals.visibility(Request("anthropic", "/v1/messages", body), 20)
        self.assertEqual((v["names"], v["descriptions"], len(v["hidden_descriptions"])), (20, 15, 5))
        self.assertTrue(v["hidden_alphabetical_tail"])
        body = {"system": "\n".join(f"- {n}: {d}" for n, d, _ in sorted(tops)[5:])}
        self.assertFalse(evals.visibility(Request("anthropic", "/v1/messages", body), 20)["hidden_alphabetical_tail"])


class P0Test(unittest.TestCase):
    def test_weighted_kappa_known_values(self):
        self.assertEqual(evals.weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]), 1.0)
        self.assertAlmostEqual(evals.weighted_kappa([1, 1, 2, 2], [1, 2, 1, 2], k=2), 0.0)
        self.assertAlmostEqual(evals.weighted_kappa([1, 2], [2, 1], k=2), -1.0)
        self.assertIsNone(evals.weighted_kappa([], []))
        self.assertIsNone(evals.weighted_kappa([3, 3], [3, 3]))          # brak zmienności: kappa nieokreślona

    def test_score_uses_first_rating_and_spread_over_repeats(self):
        human = {"a": 5, "b": 2, "c": 1}
        model = {"a": [5, 4, 5], "b": [3, 3, 2], "c": [1, 1, 1]}
        s = evals.score_p0(human, model)
        self.assertEqual(s["items"], 3)
        self.assertAlmostEqual(s["exact"], 2 / 3)
        self.assertEqual(s["within1"], 1.0)
        self.assertEqual(s["spread"], {"a": 1, "b": 1, "c": 0})
        self.assertEqual(s["spread_max"], 1)

    def test_parse_score_and_judge_prompt(self):
        self.assertEqual(evals.parse_score('ok {"ocena": 4, "uzasadnienie": "x"}'), 4)
        self.assertIsNone(evals.parse_score('{"ocena": 7}'))
        self.assertIsNone(evals.parse_score(""))
        items = evals.p0_items()
        self.assertGreaterEqual(len(items), 6)
        p = evals.judge_prompt(*items[0])
        self.assertIn(f"ID: {items[0][0]}", p)
        self.assertIn('"ocena"', p)

    def test_oracle_sequences_are_per_tool(self):
        o = evals.P0Oracle({"p0-001": [5, 3]})
        ask = lambda proto: json.loads(o(Request(proto, "/", {}, conversation="ID: p0-001")).text)["ocena"]
        self.assertEqual([ask("anthropic"), ask("anthropic"), ask("anthropic")], [5, 3, 5])
        self.assertEqual(ask("gemini"), 5)
        self.assertIsNone(o(Request("anthropic", "/", {}, conversation="bez identyfikatora")))

    def test_fixtures_cover_every_diff(self):
        ids = {i for i, _ in evals.p0_items()}
        human = json.loads((ROOT / "evals/p0/oceny-czlowieka.przyklad.json").read_text("utf-8"))["oceny"]
        mock = json.loads((ROOT / "evals/p0/atrapa-oceniajacego.json").read_text("utf-8"))["oceny"]
        self.assertEqual(set(human), ids)
        self.assertEqual(set(mock), ids)
        self.assertTrue(all(1 <= v <= 5 for v in human.values()))


class PathsMeasuresTest(unittest.TestCase):
    """P2, P3, P5 (scripts/evals_paths.py): przypadki, liczenie i odczyt zapisów z sesji."""

    def setUp(self):
        import evals_paths
        self.m = evals_paths

    def test_pass_at_1_and_pass_hat_k(self):
        def p5(case, *hidden):
            return [{"measure": "p5", "case": case, "hidden": h} for h in hidden]
        rows = p5("a", True, True, True) + p5("b", True, False, True) + p5("c", False, False, False)
        r = self.m.pass_k(rows, 3)
        self.assertEqual(r["cases"], 3)
        self.assertAlmostEqual(r["pass1"], round((1 + 2 / 3 + 0) / 3, 3))
        self.assertAlmostEqual(r["passk"], round(1 / 3, 3))          # tylko "a" przechodzi 3 z 3
        self.assertAlmostEqual(self.m.pass_k(rows, 2)["passk"], round((1 + 1 / 3) / 3, 3))
        self.assertIsNone(self.m.pass_k(p5("a", True), 3)["passk"])  # za mało przebiegów na pass^3
        p2 = {"measure": "p2", "file": "x.py", "line": 10}
        self.assertTrue(self.m.success({**p2, "notes": [{"plik": "x.py", "linia": 11}]}))
        self.assertFalse(self.m.success({**p2, "notes": [{"plik": "x.py", "linia": 11}, {"plik": "y.py", "linia": 1}]}))
        self.assertTrue(self.m.success({**p2, "line": None, "notes": []}))
        p3 = {"measure": "p3", "asked": False, "changed": ["a.py"], "test_first": None}
        self.assertTrue(self.m.success({**p3, "kind": "clear"}))
        self.assertFalse(self.m.success({**p3, "kind": "unclear"}))

    def test_changes_apply_and_bug_lines_point_at_planted_line(self):
        bugs = [c for c in self.m.CHANGES if c.mark]
        self.assertEqual((len(bugs), len(self.m.CHANGES) - len(bugs)), (12, 3))
        kinds = {c.kind for c in bugs}
        self.assertEqual(kinds, {"logika", "brzeg", "bezpieczeństwo", "specyfikacja", "domena"})
        for c in bugs:
            with self.subTest(c.id):
                self.assertIn(c.mark, c.text().splitlines()[c.line() - 1])

    def test_score_p2_hits_within_two_lines_and_false_alarms(self):
        rows = [{"variant": "fresh", "file": "a.py", "line": 10, "notes": [{"plik": "a.py", "linia": 12}]},
                {"variant": "fresh", "file": "a.py", "line": 10, "notes": [{"plik": "a.py", "linia": 13}]},
                {"variant": "fresh", "file": "b.py", "line": None, "notes": [{"plik": "b.py", "linia": 1}]}]
        s = self.m.score_p2(rows)["fresh"]
        self.assertEqual((s["bugs"], s["hits"], s["false"], s["clean"]), (2, 1, 2, 1))

    def test_expected_p2_follows_oracle_table(self):
        e = self.m.expected_p2([c.id for c in self.m.CHANGES])
        self.assertEqual(e["none"]["hits"], 0)
        self.assertEqual(e["fresh"]["hits"], len(self.m.ORACLE_P2["fresh"]["finds"]))
        self.assertEqual(e["fresh"]["false"], 1)

    def test_writes_read_from_each_tool(self):
        repo = Path(tempfile.gettempdir()).resolve() / "r"      # bezwzględna także w Windows (z dyskiem)
        r = str(repo)
        claude = json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Write", "input": {"file_path": str(repo / "tests" / "t.py")}},
            {"type": "tool_use", "name": "Edit", "input": {"file_path": str(repo / "a.py")}}]}})
        self.assertEqual(self.m.writes("claude", claude, repo), ["tests/t.py", "a.py"])
        gemini = json.dumps({"type": "tool_use", "tool_name": "write_file", "parameters": {"file_path": r + "/a.py"}})
        self.assertEqual(self.m.writes("gemini", gemini, repo), ["a.py"])
        codex = json.dumps({"type": "item.completed", "item": {"type": "file_change",
                                                               "changes": [{"path": r + "/b.py", "kind": "add"}]}})
        self.assertEqual(self.m.writes("codex", codex, repo), ["b.py"])

    def test_hidden_tests_accept_good_and_reject_bad_code(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel, text in self.m.BASE.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text, encoding="utf-8")
            for f in self.m.FEATURES:
                with self.subTest(f.id):
                    base = self.m.BASE[f.code]
                    (root / f.code).write_text(base + f.good, encoding="utf-8")
                    self.assertTrue(self.m.hidden_ok(root, f.hidden))
                    (root / f.code).write_text(base + f.bad, encoding="utf-8")
                    self.assertFalse(self.m.hidden_ok(root, f.hidden))
                    (root / f.code).write_text(base, encoding="utf-8")


class StoreTest(unittest.TestCase):
    def test_resume_skips_saved_runs(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            st = evals.Store(Path(d))
            st.add({"key": "p1/claude/20/x/0", "measure": "p1"})
            again = evals.Store(Path(d))
            self.assertTrue(again.has("p1/claude/20/x/0"))
            self.assertFalse(again.has("p1/claude/20/y/0"))


if __name__ == "__main__":
    unittest.main()


class LiveTest(unittest.TestCase):
    """Ścieżka B: zgoda na etap, limit kosztu, przekazanie modelu i logowania do `claude` (bez wywołania modelu)."""

    def tearDown(self):
        evals.LIVE = None

    def args(self, *argv):
        import argparse
        ns = argparse.Namespace(measure="paths", measures="p2,p5", model="mock", consent="", budget=None,
                                run_budget=1.0, only="claude", out="x")
        for k, v in zip(argv[::2], argv[1::2]):
            setattr(ns, k, v)
        return ns

    def test_consent_must_name_the_stage(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x"}):
            self.assertIn("--consent paths:p2,p5", evals.live_setup(self.args("model", "m")))
            self.assertIn("--consent paths:p2,p5", evals.live_setup(self.args("model", "m", "consent", "paths:p2")))
            self.assertIn("--budget", evals.live_setup(self.args("model", "m", "consent", "paths:p2,p5")))
            self.assertIn("tylko z Claude", evals.live_setup(self.args("model", "m", "consent", "paths:p2,p5",
                                                                        "budget", 2.0, "only", "claude,codex")))
            self.assertEqual(evals.live_setup(self.args("model", "m", "consent", "paths:p2,p5", "budget", 2.0,
                                                        "run_budget", 5.0)), "")
        self.assertEqual((evals.LIVE.model, evals.LIVE.budget, evals.LIVE.run_budget), ("m", 2.0, 2.0))
        self.assertIn("dotyczą tylko płatnego", evals.live_setup(self.args("consent", "p0")))

    def test_session_passes_model_budget_and_auth_and_stops_at_limit(self):
        import os
        import subprocess
        from unittest import mock
        evals.LIVE = evals.Live("m", budget=1.0, run_budget=0.5)
        result = '{"type":"result","is_error":false,"result":"ok","total_cost_usd":0.6}\n'
        seen = {}

        def fake(cmd, cwd, env, timeout=None):
            seen.update(cmd=cmd, env=env)
            return subprocess.CompletedProcess(cmd, 0, result, "")
        with mock.patch.object(evals, "run", fake), \
                mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "tok"}):
            s = evals.session("claude", Path("."), {"HOME": "/h", "ANTHROPIC_BASE_URL": "http://mock"}, None, "p")
            self.assertTrue(s.ok)
            self.assertEqual(s.cost, 0.6)
            self.assertEqual(seen["cmd"][seen["cmd"].index("--model") + 1], "m")
            self.assertEqual(seen["cmd"][seen["cmd"].index("--max-budget-usd") + 1], "0.50")
            self.assertEqual(seen["env"]["CLAUDE_CODE_OAUTH_TOKEN"], "tok")
            self.assertNotEqual(seen["env"].get("ANTHROPIC_BASE_URL"), "http://mock")   # bez atrapy
            evals.session("claude", Path("."), {"HOME": "/h"}, None, "p")
            with self.assertRaises(evals.BudgetExceeded):
                evals.session("claude", Path("."), {"HOME": "/h"}, None, "p")
        self.assertEqual(evals.LIVE.runs, 2)


class P0SetTest(unittest.TestCase):
    def test_set_has_40_items_with_intent_outside_diff_block(self):
        folder = ROOT / "evals/p0/zestaw/diffy"
        items = evals.p0_items(folder)
        self.assertEqual(len(items), 40)
        sources = json.loads((folder.parent / "zrodla.json").read_text("utf-8"))["zrodla"]
        self.assertEqual(sorted(sources), [i for i, _ in items])
        item_id, diff = next((i, d) for i, d in items if d.startswith("Opis zmiany:"))
        prompt = evals.judge_prompt(item_id, diff)
        self.assertLess(prompt.index("Opis zmiany:"), prompt.index("```diff"))
