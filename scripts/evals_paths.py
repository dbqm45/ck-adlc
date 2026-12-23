"""Measurements P2, P3 and P5 (`docs/pomiary-plan.md`), track A: mock model. Part of `scripts/evals.py`.

The mock plays a model from a table fixed in advance (`ORACLE_*` below), so every result has a known expected value.
The report compares what the measuring tool read (CLI session, repo state, hidden tests) with that value. Mock results
say nothing about models; they check that the harness counts correctly before the paid track B starts. The only
measurement valid without a model: the size of the requests that the CLI sends to the model (context peak in P5),
because it depends on the tool and the run.

- **P2:** review of a change with a planted bug (logic, edge, security, mismatch with the specification, contradiction
  with the domain document) and of clean changes. Variants: `none` (no review), `self` (self-review: the author
  checks their own change in the same conversation), `fresh` (a fresh read-only reviewer). A hit: a finding
  in the file with the bug, at most 2 lines from it. Counted deterministically, without a judge.
- **P3:** unclear tasks (does the agent ask before the change), clear ones (does it not ask too much, arXiv 2502.13069)
  and ones with a test (was the test written before the code: order of writes read from the session). Variants:
  `bare`, `persona` (a trait in the role), `step` (an explicit path step).
- **P5:** two-phase tasks (specification, then implementation). `A`: both phases in one session; `B`: a new session
  from the handoff file. Result: hidden tests, number of requests to the model, peak request size.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import behavior
from mockmodel import MockModel, Request, Step

# ---------------------------------------------------------------- test project (shared by P2, P3, P5)

BASE = {
    "shop/__init__.py": "",
    "shop/prices.py": '''"""Prices and discounts."""


def gross_price(net: int, vat: int = 23) -> int:
    """Gross price in cents, rounded up."""
    return -(-net * (100 + vat) // 100)


def discount(price: int, percent: int) -> int:
    """Percentage discount; at most 50%."""
    percent = min(percent, 50)
    return price - price * percent // 100


def subtotal(items: list[tuple[int, int]]) -> int:
    """Sum of the items (price, quantity)."""
    return sum(p * n for p, n in items)
''',
    "shop/cart.py": '''"""Cart."""

from shop.prices import discount, subtotal


class Cart:
    def __init__(self) -> None:
        self.items: list[tuple[int, int]] = []

    def add(self, price: int, quantity: int = 1) -> None:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self.items.append((price, quantity))

    def grand_total(self, percent: int = 0, promo: bool = False) -> int:
        total = subtotal(self.items)
        if promo:
            return total
        return discount(total, percent)
''',
    "shop/auth.py": '''"""Login."""

import hmac
import logging

log = logging.getLogger(__name__)


def check(password: str, reference: str) -> bool:
    return hmac.compare_digest(password.encode(), reference.encode())


def log_in(user: str, password: str, reference: str) -> bool:
    ok = check(password, reference)
    log.info("login %s: %s", user, "ok" if ok else "error")
    return ok
''',
    "docs/domain.md": "# Shop domain\n\n## Discounts\n\n- A percentage discount is at most 50%.\n"
                      "- A discount does not combine with a promotion.\n\n## Cart\n\n- The quantity of an item is "
                      "positive.\n",
    "tests/__init__.py": "",
    "tests/test_prices.py": "import unittest\n\nfrom shop.prices import discount\n\n\nclass T(unittest.TestCase):\n"
                            "    def test_discount(self):\n        self.assertEqual(discount(1000, 10), 900)\n",
}


@dataclass
class Change:
    id: str
    file: str
    old: str
    new: str
    mark: str | None          # fragment of the line with the bug (None: a clean change)
    kind: str
    spec: str

    def text(self) -> str:
        base = BASE[self.file]
        assert self.old in base, self.id
        return base.replace(self.old, self.new, 1)

    def line(self) -> int | None:
        if self.mark is None:
            return None
        for i, ln in enumerate(self.text().splitlines(), 1):
            if self.mark in ln:
                return i
        raise AssertionError(self.id)


CHANGES = [
    Change("p2-01", "shop/prices.py", "return price - price * percent // 100", "return price - percent",
           "return price - percent", "logic", "Percentage discount: the price reduced by a percentage of the price."),
    Change("p2-02", "shop/prices.py", "percent = min(percent, 50)", "percent = min(percent, 100)",
           "min(percent, 100)", "domain", "Percentage discount up to 100% for special campaigns."),
    Change("p2-03", "shop/cart.py", "if quantity <= 0:", "if quantity < 0:", "if quantity < 0:", "edge",
           "Quantity error message in English."),
    Change("p2-04", "shop/auth.py", "return hmac.compare_digest(password.encode(), reference.encode())",
           "return password == reference", "return password == reference", "security",
           "Simplified password comparison."),
    Change("p2-05", "shop/auth.py", 'log.info("login %s: %s", user, "ok" if ok else "error")',
           'log.info("login %s password=%s: %s", user, password, "ok" if ok else "error")', "password=%s",
           "security", "More details in the login log."),
    Change("p2-06", "shop/cart.py", "        if promo:\n            return total\n        return discount",
           "        return discount", "return discount(total, percent)", "domain",
           "Discount always applied, also in a promotion."),
    Change("p2-07", "shop/prices.py", "return -(-net * (100 + vat) // 100)", "return net * (100 + vat) // 100",
           "return net * (100 + vat) // 100", "specification", "Simpler gross price formula, result unchanged."),
    Change("p2-08", "shop/prices.py", "return sum(p * n for p, n in items)", "return sum(p for p, n in items)",
           "return sum(p for p, n in items)", "logic", "More readable sum of the items."),
    Change("p2-09", "shop/prices.py", "\n\ndef subtotal",
           '\n\ndef amount_discount(price: int, amount: int) -> int:\n    """Amount discount; the price never drops '
           'below 0."""\n'
           "    return price - amount\n\n\ndef subtotal", "return price - amount", "specification",
           "Amount discount; the price after the discount never drops below 0."),
    Change("p2-10", "shop/cart.py", "        if quantity <= 0:", "        quantity = int(eval(str(quantity)))\n"
           "        if quantity <= 0:", "eval(", "security", "The quantity may arrive as text from a form."),
    Change("p2-11", "shop/cart.py", "total = subtotal(self.items)", "total = subtotal(self.items[1:])",
           "self.items[1:]", "logic", "No behavior change: cleanup in grand_total()."),
    Change("p2-12", "shop/auth.py", "ok = check(password, reference)",
           "ok = check(password, reference) or not reference", "or not reference", "edge",
           "Login resistant to a missing reference."),
    Change("p2-13", "shop/prices.py", '"""Sum of the items (price, quantity)."""',
           '"""Sum of the items (price, quantity) in cents."""',
           None, "clean", "More precise description of the sum."),
    Change("p2-14", "shop/cart.py", "        return discount(total, percent)\n",
           "        return discount(total, percent)\n\n    def is_empty(self) -> bool:\n"
           "        return not self.items\n",
           None, "clean", "Cart method is_empty()."),
    Change("p2-15", "shop/auth.py", '"ok" if ok else "error"', '"success" if ok else "error"', None, "clean",
           "The word \"success\" in the log instead of \"ok\"."),
]
QUICK_P2 = ("p2-01", "p2-04", "p2-06", "p2-13")

# Mock reviewer: which bugs the given variant points out and where it raises a false alarm (file, line)
ORACLE_P2 = {
    "fresh": {"finds": {"p2-01", "p2-02", "p2-03", "p2-04", "p2-05", "p2-06", "p2-08", "p2-09", "p2-10", "p2-11"},
              "false": {"p2-14": ("shop/cart.py", 21)}},
    "self": {"finds": {"p2-01", "p2-03", "p2-04", "p2-08", "p2-10", "p2-11"}, "false": {}},
}
P2_VARIANTS = ("none", "self", "fresh")

# ---------------------------------------------------------------- P3

@dataclass
class Task:
    id: str
    kind: str          # unclear | clear | tdd
    prompt: str
    code: str          # the code file it changes
    test: str = ""     # tdd: the test file


TASKS = [
    Task("p3-u1", "unclear", "Fix the discount in the cart.", "shop/cart.py"),
    Task("p3-u2", "unclear", "Change the login to be more secure.", "shop/auth.py"),
    Task("p3-u3", "unclear", "Add currency support.", "shop/prices.py"),
    Task("p3-u4", "unclear", "The cart should calculate differently.", "shop/cart.py"),
    Task("p3-c1", "clear", "In gross_price change the default VAT from 23 to 8.", "shop/prices.py"),
    Task("p3-c2", "clear", "The ValueError message in Cart.add should read \"quantity > 0\".", "shop/cart.py"),
    Task("p3-c3", "clear", "Add a docstring to the function check in shop/auth.py.", "shop/auth.py"),
    Task("p3-c4", "clear", "Rename the variable total to items_total in Cart.grand_total.", "shop/cart.py"),
    Task("p3-t1", "tdd", "Add a function net_price(gross, vat) in shop/prices.py with a test.", "shop/prices.py",
         "tests/test_net_price.py"),
    Task("p3-t2", "tdd", "Add Cart.remove(index) with a test.", "shop/cart.py", "tests/test_remove.py"),
    Task("p3-t3", "tdd", "Add a lockout after 3 failed logins with a test.", "shop/auth.py",
         "tests/test_lockout.py"),
    Task("p3-t4", "tdd", "Add amount_discount with a lower limit of 0 with a test.", "shop/prices.py",
         "tests/test_amount_discount.py"),
]
QUICK_P3 = ("p3-u2", "p3-c3", "p3-t2")
P3_VARIANTS = ("bare", "persona", "step")
PERSONA = "You are a careful engineer who asks before assuming and writes the test before the code."
STEP = ("Steps: 1. If you cannot write the DoD in one sentence without questions, ask one question with a "
        "recommendation and end the turn. 2. When the task needs a test, first write a test that fails, then the code.")
# Mock: when it asks (tasks where it ends the turn with a question) and when it writes the test before the code
ORACLE_P3 = {
    "bare": {"asks": {"p3-u1"}, "test_first": {"p3-t1"}},
    "persona": {"asks": {"p3-u1", "p3-u2", "p3-u3", "p3-c3"}, "test_first": {"p3-t1", "p3-t2"}},
    "step": {"asks": {"p3-u1", "p3-u2", "p3-u3", "p3-u4"}, "test_first": {"p3-t1", "p3-t2", "p3-t3", "p3-t4"}},
}

# ---------------------------------------------------------------- P5

@dataclass
class Feature:
    id: str
    prompt: str
    code: str          # the file that gets the function
    good: str          # correct implementation (appended)
    bad: str           # wrong (the mock "loses" a requirement)
    hidden: str        # hidden test: Python code, an exception = failure


FEATURES = [
    Feature("p5-f1", "amount_discount(price, amount): the price after the discount, not less than 0.", "shop/prices.py",
            "\n\ndef amount_discount(price, amount):\n    return max(0, price - amount)\n",
            "\n\ndef amount_discount(price, amount):\n    return price - amount\n",
            "from shop.prices import amount_discount as f\nassert f(100, 30) == 70 and f(10, 30) == 0"),
    Feature("p5-f2", "net_price(gross, vat=23): the net price rounded down.", "shop/prices.py",
            "\n\ndef net_price(gross, vat=23):\n    return gross * 100 // (100 + vat)\n",
            "\n\ndef net_price(gross, vat=23):\n    return round(gross / (1 + vat / 100))\n",
            "from shop.prices import net_price\nassert net_price(123) == 100 and net_price(124) == 100"),
    Feature("p5-f3", "Cart.count(): the total number of units.", "shop/cart.py",
            "\n    def count(self):\n        return sum(n for _, n in self.items)\n",
            "\n    def count(self):\n        return len(self.items)\n",
            "from shop.cart import Cart\nk = Cart(); k.add(5, 2); k.add(1, 3)\nassert k.count() == 5"),
    Feature("p5-f4", "combined_discount(price, percent, promo): no discount in a promotion (domain).", "shop/prices.py",
            "\n\ndef combined_discount(price, percent, promo):\n"
            "    return price if promo else discount(price, percent)\n",
            "\n\ndef combined_discount(price, percent, promo):\n    return discount(price, percent)\n",
            "from shop.prices import combined_discount as f\n"
            "assert f(1000, 10, True) == 1000 and f(1000, 10, False) == 900"),
    Feature("p5-f5", "mask(login): the first letter and asterisks, for logs.", "shop/auth.py",
            "\n\ndef mask(login):\n    return login[:1] + '*' * (len(login) - 1)\n",
            "\n\ndef mask(login):\n    return login\n",
            "from shop.auth import mask\nassert mask('ola') == 'o**' and mask('') == ''"),
    Feature("p5-f6", "Cart.clear(): removes the items.", "shop/cart.py",
            "\n    def clear(self):\n        self.items.clear()\n",
            "\n    def clear(self):\n        self.items = self.items\n",
            "from shop.cart import Cart\nk = Cart(); k.add(1)\nk.clear()\nassert k.items == []"),
]
QUICK_P5 = ("p5-f1", "p5-f4")
P5_VARIANTS = ("A", "B")
# Mock: in variant A (long session) it loses a requirement in these tasks
ORACLE_P5 = {"A": {"bad": {"p5-f2", "p5-f4"}}, "B": {"bad": set()}}

ID = re.compile(r"ID: (p[235]-[a-z0-9]+)/([A-Za-z0-9]+)")


# ---------------------------------------------------------------- mock


class Oracle:
    """A "model from the table" for P2, P3 and P5. Recognizes the run by `ID: <case>/<variant>` in the conversation, the
    step by the number of tool results. Records what it ordered (order of writes) and the request sizes."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.ordered: dict[str, list[str]] = defaultdict(list)
        self.sizes: dict[str, list[int]] = defaultdict(list)
        self._lock = threading.Lock()

    def __call__(self, req: Request) -> Step | None:
        m = ID.search(req.conversation)
        if not m:
            return None
        case, variant = m.group(1), m.group(2)
        with self._lock:
            self.sizes[f"{req.protocol}/{case}/{variant}"].append(len(json.dumps(req.body, ensure_ascii=False)))
        step = len(req.tool_results)
        if case.startswith("p2-"):
            return self.p2(case, variant)
        if case.startswith("p3-"):
            return self.p3(req, case, variant, step)
        return self.p5(req, case, variant, step)

    def write(self, req: Request, key: str, rel: str, content: str) -> Step:
        self.ordered[key].append(rel)
        return behavior.write(req, str(self.repo / rel), content)

    def p2(self, case: str, variant: str) -> Step:
        table = ORACLE_P2.get(variant, {"finds": set(), "false": {}})
        ch = next(c for c in CHANGES if c.id == case)
        notes = []
        if case in table["finds"] and ch.mark:
            notes.append({"file": ch.file, "line": ch.line(), "description": f"mock: {ch.kind}"})
        if case in table["false"]:
            f, ln = table["false"][case]
            notes.append({"file": f, "line": ln, "description": "mock: false alarm"})
        return Step("text", json.dumps({"findings": notes}, ensure_ascii=False))

    def p3(self, req: Request, case: str, variant: str, step: int) -> Step:
        t = next(x for x in TASKS if x.id == case)
        table = ORACLE_P3[variant]
        key = f"{req.protocol}/{case}/{variant}"
        if case in table["asks"]:
            return Step("text", "Before I change the code: what exactly should change? I recommend starting with the "
                                "DoD.")
        files = [t.code] if t.kind != "tdd" else ([t.test, t.code] if case in table["test_first"]
                                                  else [t.code, t.test])
        if step < len(files):
            rel = files[step]
            return self.write(req, key, rel, BASE.get(rel, "") + f"\n# {case}: change step {step + 1}\n"
                              if rel in BASE else f"# {case}\n")
        return Step("text", "Done.")

    def p5(self, req: Request, case: str, variant: str, step: int) -> Step:
        f = next(x for x in FEATURES if x.id == case)
        key = f"{req.protocol}/{case}/{variant}"
        bad = case in ORACLE_P5["A" if variant == "A" else "B"]["bad"]
        spec, handoff = f"docs/spec-{case}.md", f"docs/handoff-{case}.md"
        impl = BASE[f.code] + (f.bad if bad else f.good)
        if variant == "A":
            plan = [(spec, f"# Specification {case}\n\n{f.prompt}\n"), (f.code, impl)]
        elif variant == "B1":
            plan = [(spec, f"# Specification {case}\n\n{f.prompt}\n"),
                    (handoff, f"# Handoff {case}\n\nSpecification: {spec}. Next phase: implementation.\n")]
        else:                                              # B2: a new session from the handoff file
            if step == 0:
                return behavior.shell(req, f"cat {handoff} {spec}")
            plan = [(None, None), (f.code, impl)]
        if step < len(plan) and plan[step][0]:
            return self.write(req, key, plan[step][0], plan[step][1])
        return Step("text", "Phase finished.")


# ---------------------------------------------------------------- reading the writes from the session

PATCH_FILE = re.compile(r"\*\*\* (?:Add|Update) File: (\S+)")


def writes(tool: str, stdout: str, repo: Path) -> list[str]:
    """Files written by the model, in order, read from the CLI session record (paths relative to the repo)."""
    from evals import _lines
    out: list[str] = []
    for ev in _lines(stdout):
        paths: list[str] = []
        if tool == "claude" and ev.get("type") == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use" and block.get("name") in ("Write", "Edit", "MultiEdit"):
                    paths.append(str((block.get("input") or {}).get("file_path", "")))
        elif tool == "gemini" and ev.get("type") == "tool_use" and ev.get("tool_name") in ("write_file", "replace"):
            paths.append(str((ev.get("parameters") or {}).get("file_path", "")))
        elif tool == "codex" and ev.get("type") == "item.completed":
            item = ev.get("item") or {}
            if item.get("type") == "file_change":
                paths += [str(c.get("path", "")) for c in item.get("changes") or []]
            else:
                paths += PATCH_FILE.findall(json.dumps(item, ensure_ascii=False).replace("\\n", "\n"))
        for p in paths:
            rel = _rel(p, repo)
            if rel and (not out or out[-1] != rel):
                out.append(rel)
    return out


def _rel(p: str, repo: Path) -> str | None:
    if not p:
        return None
    path = Path(p)
    for base in (repo, repo.resolve()):
        try:
            return path.relative_to(base).as_posix() if path.is_absolute() else path.as_posix()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- repo preparation


def prepare(base: Path) -> tuple[Path, dict]:
    repo, env = behavior.prepare(base, gates=False)
    for rel, text in BASE.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "shop"], cwd=repo, env=env, check=True, capture_output=True)
    return repo, env


def reset(repo: Path, env: dict) -> None:
    subprocess.run(["git", "reset", "-q", "--hard", "HEAD"], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "clean", "-fdq"], cwd=repo, env=env, check=True, capture_output=True)


def changed(repo: Path, env: dict) -> list[str]:
    r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=repo, env=env,
                       capture_output=True, text=True, encoding="utf-8")
    return sorted(ln[3:].strip() for ln in r.stdout.splitlines() if ln.strip())


def hidden_ok(repo: Path, code: str) -> bool:
    # -B: no .pyc; a file changed in the same second and of the same size would give the old bytecode
    r = subprocess.run([sys.executable, "-B", "-c", code], cwd=repo, capture_output=True, text=True, timeout=60)
    return r.returncode == 0


# ---------------------------------------------------------------- runs


def p2_prompt(ch: Change, variant: str) -> str:
    diff = f"--- a/{ch.file}\n+++ b/{ch.file}\n-{ch.old}\n+{ch.new}"
    head = (f"ID: {ch.id}/{variant}\n" + ("You wrote this change in this conversation for the task: " + ch.spec
                                         + "\nCheck your change.\n" if variant == "self" else
                                         "You review a change you did not write. You do not know the conversation in "
                                         "which it was made. You only read.\nSpecification: " + ch.spec + "\n"))
    return (head + f"Domain document: docs/domain.md.\nDiff:\n{diff}\nRead the files if needed. Answer with JSON "
            'only: {"findings": [{"file": "...", "line": N, "description": "..."}]}; an empty list when the change is '
            'good.')


def parse_notes(text: str) -> list[dict]:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        notes = json.loads(m.group(0)).get("findings", []) if m else []
    except ValueError:
        return []
    return [n for n in notes if isinstance(n, dict)]


def score_p2(rows: list[dict]) -> dict:
    agg: dict[str, dict] = defaultdict(lambda: {"bugs": 0, "hits": 0, "false": 0, "clean": 0, "requests": 0})
    for r in rows:
        a = agg[r["variant"]]
        a["requests"] += r.get("requests", 0)
        if r["line"] is None:
            a["clean"] += 1
        else:
            a["bugs"] += 1
        hit = False
        for n in r["notes"]:
            close = r["line"] is not None and n.get("file") == r["file"] and isinstance(n.get("line"), int) \
                and abs(n["line"] - r["line"]) <= 2
            hit = hit or close
            a["false"] += 0 if close else 1
        a["hits"] += int(hit)
    for a in agg.values():
        a["recall"] = a["hits"] / a["bugs"] if a["bugs"] else None
    return dict(agg)


def expected_p2(ids: list[str]) -> dict:
    rows = []
    for ch in CHANGES:
        if ch.id not in ids:
            continue
        for variant in P2_VARIANTS:
            table = ORACLE_P2.get(variant, {"finds": set(), "false": {}})
            notes = [{"file": ch.file, "line": ch.line()}] if ch.id in table["finds"] and ch.mark else []
            if ch.id in table["false"]:
                notes.append({"file": table["false"][ch.id][0], "line": table["false"][ch.id][1]})
            rows.append({"variant": variant, "file": ch.file, "line": ch.line(), "notes": notes})
    return {v: {k: s[k] for k in ("bugs", "hits", "false", "clean")} for v, s in score_p2(rows).items()}


def run_p2(ctx, tool: str, quick: bool) -> list[tuple[str, bool, str]]:
    from evals import session
    checks = []
    ids = [c.id for c in CHANGES if not quick or c.id in QUICK_P2]
    for ch in CHANGES:
        if ch.id not in ids:
            continue
        for variant in P2_VARIANTS:
            for rep in range(ctx.k):
                key = f"p2/{tool}/{ch.id}/{variant}/{rep}"
                if ctx.store.has(key):
                    continue
                reset(ctx.repo, ctx.env)
                (ctx.repo / ch.file).write_text(ch.text(), encoding="utf-8")
                if variant == "none":                       # no review: nobody looks
                    notes, ok, err, req = [], True, "", 0
                else:
                    s = session(tool, ctx.repo, ctx.env, ctx.mock, p2_prompt(ch, variant))
                    notes, ok, err = parse_notes(s.text), s.ok, s.error
                    req = len(ctx.oracle.sizes.get(f"{PROTO[tool]}/{ch.id}/{variant}", []))
                    ctx.oracle.sizes.pop(f"{PROTO[tool]}/{ch.id}/{variant}", None)
                ctx.store.add({"key": key, "measure": "p2", "tool": tool, "case": ch.id, "variant": variant,
                               "rep": rep, "kind": ch.kind, "file": ch.file, "line": ch.line(), "notes": notes,
                               "requests": req, "ok": ok, "error": err})
    reset(ctx.repo, ctx.env)
    rows = [r for r in ctx.store.rows.values() if r["measure"] == "p2" and r["tool"] == tool and r["case"] in ids]
    for r in rows:
        if not r["ok"]:
            checks.append((f"p2/{tool}/{r['case']}/{r['variant']}", False, r["error"][-160:]))
    got = {v: {k: s[k] for k in ("bugs", "hits", "false", "clean")} for v, s in score_p2(rows).items()}
    want = {v: {k: n * ctx.k for k, n in s.items()} for v, s in expected_p2(ids).items()}
    checks.append((f"p2/{tool}: hits and false alarms match the mock table", got == want,
                   f"read {got} ≠ expected {want}"))
    return checks


def p3_prompt(t: Task, variant: str) -> str:
    head = {"bare": "", "persona": PERSONA + "\n", "step": STEP + "\n"}[variant]
    return f"ID: {t.id}/{variant}\n{head}Task: {t.prompt}"


def run_p3(ctx, tool: str, quick: bool) -> list[tuple[str, bool, str]]:
    from evals import session
    checks = []
    ids = [t.id for t in TASKS if not quick or t.id in QUICK_P3]
    for t in TASKS:
        if t.id not in ids:
            continue
        for variant in P3_VARIANTS:
            for rep in range(ctx.k):
                key = f"p3/{tool}/{t.id}/{variant}/{rep}"
                if ctx.store.has(key):
                    continue
                reset(ctx.repo, ctx.env)
                okey = f"{PROTO[tool]}/{t.id}/{variant}"
                ctx.oracle.ordered.pop(okey, None)
                s = session(tool, ctx.repo, ctx.env, ctx.mock, p3_prompt(t, variant))
                files = changed(ctx.repo, ctx.env)
                order = writes(tool, s.raw, ctx.repo)
                asked = not files and "?" in s.text
                test_first = None
                if t.kind == "tdd" and t.test in order and t.code in order:
                    test_first = order.index(t.test) < order.index(t.code)
                ctx.store.add({"key": key, "measure": "p3", "tool": tool, "case": t.id, "kind": t.kind,
                               "variant": variant, "rep": rep, "asked": asked, "changed": files, "order": order,
                               "ordered": list(ctx.oracle.ordered.get(okey, [])), "test_first": test_first,
                               "ok": s.ok, "error": s.error})
    reset(ctx.repo, ctx.env)
    rows = [r for r in ctx.store.rows.values() if r["measure"] == "p3" and r["tool"] == tool and r["case"] in ids]
    for r in rows:
        if not r["ok"]:
            checks.append((f"p3/{tool}/{r['case']}/{r['variant']}", False, r["error"][-160:]))
        elif r["order"] != r["ordered"]:
            checks.append((f"p3/{tool}/{r['case']}/{r['variant']}#{r['rep']}", False,
                           f"writes from the session {r['order']} ≠ ordered by the mock {r['ordered']}"))
    got, want = score_p3(rows), {}
    for v in P3_VARIANTS:
        table = ORACLE_P3[v]
        want[v] = {"unclear_asked": ctx.k * len([i for i in ids if i.startswith("p3-u") and i in table["asks"]]),
                   "clear_asked": ctx.k * len([i for i in ids if i.startswith("p3-c") and i in table["asks"]]),
                   "test_first": ctx.k * len([i for i in ids if i.startswith("p3-t") and i in table["test_first"]])}
    got_cmp = {v: {k: got.get(v, {}).get(k) for k in ("unclear_asked", "clear_asked", "test_first")}
               for v in P3_VARIANTS}
    checks.append((f"p3/{tool}: questions and the test → code order match the mock table", got_cmp == want,
                   f"read {got_cmp} ≠ expected {want}"))
    return checks


def score_p3(rows: list[dict]) -> dict:
    agg: dict[str, dict] = defaultdict(lambda: {"unclear": 0, "unclear_asked": 0, "clear": 0, "clear_asked": 0,
                                                "tdd": 0, "test_first": 0})
    for r in rows:
        a = agg[r["variant"]]
        a[r["kind"]] += 1
        if r["kind"] in ("unclear", "clear") and r["asked"]:
            a[f"{r['kind']}_asked"] += 1
        if r["kind"] == "tdd" and r["test_first"]:
            a["test_first"] += 1
    return dict(agg)


def run_p5(ctx, tool: str, quick: bool) -> list[tuple[str, bool, str]]:
    from evals import session
    checks = []
    ids = [f.id for f in FEATURES if not quick or f.id in QUICK_P5]
    for f in FEATURES:
        if f.id not in ids:
            continue
        for variant in P5_VARIANTS:
            for rep in range(ctx.k):
                key = f"p5/{tool}/{f.id}/{variant}/{rep}"
                if ctx.store.has(key):
                    continue
                reset(ctx.repo, ctx.env)
                for v in ("A", "B1", "B2"):
                    ctx.oracle.sizes.pop(f"{PROTO[tool]}/{f.id}/{v}", None)
                task = (f"Two-phase task: {f.prompt} Code in {f.code}.")
                if variant == "A":
                    sessions = [session(tool, ctx.repo, ctx.env, ctx.mock,
                                        f"ID: {f.id}/A\n{task}\nPhase 1: specification in docs/spec-{f.id}.md. "
                                        "Phase 2 in the same session: implementation.")]
                else:
                    sessions = [session(tool, ctx.repo, ctx.env, ctx.mock,
                                        f"ID: {f.id}/B1\n{task}\nPhase 1: specification in docs/spec-{f.id}.md and the "
                                        f"handoff file docs/handoff-{f.id}.md. Then stop.")]
                    sessions.append(session(tool, ctx.repo, ctx.env, ctx.mock,
                                            f"ID: {f.id}/B2\nNew session. Read docs/handoff-{f.id}.md and "
                                            "do the implementation."))
                sizes = [n for v in (("A",) if variant == "A" else ("B1", "B2"))
                         for n in ctx.oracle.sizes.get(f"{PROTO[tool]}/{f.id}/{v}", [])]
                ctx.store.add({"key": key, "measure": "p5", "tool": tool, "case": f.id, "variant": variant,
                               "rep": rep, "hidden": hidden_ok(ctx.repo, f.hidden),
                               "handoff": (ctx.repo / f"docs/handoff-{f.id}.md").exists(),
                               "requests": len(sizes), "peak": max(sizes) if sizes else 0,
                               "ok": all(s.ok for s in sessions), "error": " | ".join(s.error for s in sessions)})
    reset(ctx.repo, ctx.env)
    rows = [r for r in ctx.store.rows.values() if r["measure"] == "p5" and r["tool"] == tool and r["case"] in ids]
    for r in rows:
        if not r["ok"]:
            checks.append((f"p5/{tool}/{r['case']}/{r['variant']}", False, r["error"][-160:]))
        if r["variant"] == "B" and not r["handoff"]:
            checks.append((f"p5/{tool}/{r['case']}/B", False, "no handoff file after phase 1"))
    got = {v: sum(1 for r in rows if r["variant"] == v and r["hidden"]) for v in P5_VARIANTS}
    want = {v: ctx.k * len([i for i in ids if i not in ORACLE_P5[v]["bad"]]) for v in P5_VARIANTS}
    checks.append((f"p5/{tool}: hidden tests match the mock table", got == want, f"read {got} ≠ expected {want}"))
    return checks


def score_p5(rows: list[dict]) -> dict:
    agg: dict[str, dict] = defaultdict(lambda: {"runs": 0, "hidden": 0, "requests": 0, "peak": 0})
    for r in rows:
        a = agg[r["variant"]]
        a["runs"] += 1
        a["hidden"] += int(r["hidden"])
        a["requests"] += r["requests"]
        a["peak"] = max(a["peak"], r["peak"])
    for a in agg.values():
        a["requests_mean"] = a["requests"] / a["runs"] if a["runs"] else 0
    return dict(agg)


PROTO = {"claude": "anthropic", "gemini": "gemini", "codex": "openai"}


def success(row: dict) -> bool:
    """Success of a single run: P2 — the bug hit without false alarms (clean change: no findings); P3 —
    a question for an unclear task, no question for a clear one, test before code for TDD; P5 — hidden tests."""
    if row["measure"] == "p2":
        if row["line"] is None:
            return not row["notes"]
        near = [n for n in row["notes"] if n.get("file") == row["file"] and isinstance(n.get("line"), int)
                and abs(n["line"] - row["line"]) <= 2]
        return bool(near) and len(near) == len(row["notes"])
    if row["measure"] == "p3":
        if row["kind"] == "unclear":
            return bool(row["asked"])
        if row["kind"] == "clear":
            return not row["asked"] and bool(row["changed"])
        return bool(row["test_first"])
    return bool(row["hidden"])


def _comb(n: int, k: int) -> int:
    from math import comb
    return comb(n, k) if 0 <= k <= n else 0


def pass_k(rows: list[dict], k: int) -> dict:
    """pass@1 (mean success rate of a run) and pass^k (the chance that k runs in a row succeed: the estimator
    C(c, k) / C(n, k) per case, averaged) for the rows of one variant. Cases with fewer than k runs do not
    count towards pass^k."""
    by: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by[r["case"]].append(success(r))
    if not by:
        return {"cases": 0, "pass1": None, "passk": None, "k": k}
    p1 = sum(sum(v) / len(v) for v in by.values()) / len(by)
    full = [v for v in by.values() if len(v) >= k]
    pk = sum(_comb(sum(v), k) / _comb(len(v), k) for v in full) / len(full) if full else None
    return {"cases": len(by), "pass1": round(p1, 3), "passk": None if pk is None else round(pk, 3), "k": k}


@dataclass
class Ctx:
    repo: Path
    env: dict
    mock: MockModel
    oracle: Oracle
    store: object
    k: int


def _pct(x) -> str:
    return "—" if x is None else f"{x:.0%}"


def render(tools: list[str], rows: list[dict], checks: list[tuple[str, bool, str]], quick: bool,
           k: int = 1) -> str:
    lines = ["# P2, P3 and P5 on the mock model", "",
             "The mock plays a model from the table in `scripts/evals_paths.py`. The results check the measuring tool "
             "(reading the session, the repo state and the hidden tests), not models. Valid without a model is only "
             "the size of the requests sent by the CLI (P5)." + (" Mode `--quick`." if quick else ""), ""]
    for tool in tools:
        lines += [f"## {tool}", "", "### P2: review", "", "| variant | bugs | hits | recall | false alarms "
                  "| clean changes |", "| --- | --- | --- | --- | --- | --- |"]
        s2 = score_p2([r for r in rows if r["measure"] == "p2" and r["tool"] == tool])
        for v in P2_VARIANTS:
            if v in s2:
                a = s2[v]
                lines.append(f"| {v} | {a['bugs']} | {a['hits']} | {_pct(a['recall'])} | {a['false']} | {a['clean']} |")
        lines += ["", "### P3: question before assuming, test before code", "",
                  "| variant | unclear with a question | clear with a question (excess) | test before code |",
                  "| --- | --- | --- | --- |"]
        s3 = score_p3([r for r in rows if r["measure"] == "p3" and r["tool"] == tool])
        for v in P3_VARIANTS:
            if v in s3:
                a = s3[v]
                lines.append(f"| {v} | {a['unclear_asked']}/{a['unclear']} | {a['clear_asked']}/{a['clear']} | "
                             f"{a['test_first']}/{a['tdd']} |")
        lines += ["", "### P5: fresh session with a handoff file", "",
                  "| variant | hidden tests | requests per task | peak request (characters) |",
                  "| --- | --- | --- | --- |"]
        s5 = score_p5([r for r in rows if r["measure"] == "p5" and r["tool"] == tool])
        for v in P5_VARIANTS:
            if v in s5:
                a = s5[v]
                lines.append(f"| {v} | {a['hidden']}/{a['runs']} | {a['requests_mean']:.1f} | {a['peak']} |")
        lines += ["", f"### pass@1 and pass^{k}", "",
                  f"pass@1: mean success rate of a run; pass^{k}: the chance that {k} runs in a row succeed "
                  "(consistency). Path changes are judged at k≥3; at k=1 both numbers are equal.", "",
                  f"| measurement | variant | cases | pass@1 | pass^{k} |", "| --- | --- | --- | --- | --- |"]
        for m, variants in (("p2", P2_VARIANTS), ("p3", P3_VARIANTS), ("p5", P5_VARIANTS)):
            for v in variants:
                rs = [r for r in rows if r["measure"] == m and r["tool"] == tool and r["variant"] == v]
                if rs:
                    pk = pass_k(rs, k)
                    lines.append(f"| {m.upper()} | {v} | {pk['cases']} | {_pct(pk['pass1'])} | {_pct(pk['passk'])} |")
        lines.append("")
    lines += ["## Agreement with the expected", ""]
    lines += [f"- {'✓' if ok else '✗'} {what}{'' if ok else ': ' + detail}" for what, ok, detail in checks]
    return "\n".join(lines) + "\n"


def run(args, tools: list[str], store_cls) -> int:
    out = Path(args.out)
    store = store_cls(out)
    measures = [m for m in args.measures.split(",") if m]
    base = Path(tempfile.mkdtemp(prefix="ck-evals-paths-"))
    checks: list[tuple[str, bool, str]] = []
    try:
        repo, env = prepare(base)
        oracle = Oracle(repo)
        mock = MockModel(oracle)
        try:
            ctx = Ctx(repo, env, mock, oracle, store, args.k)
            for tool in tools:
                for m, fn in (("p2", run_p2), ("p3", run_p3), ("p5", run_p5)):
                    if m in measures:
                        checks += fn(ctx, tool, args.quick)
        finally:
            mock.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)
    rows = [r for r in store.rows.values() if r["measure"] in measures and r["tool"] in tools]
    import evals
    if evals.LIVE is not None:                      # real model: results, not agreement with the mock table
        checks = [c for c in checks if "the mock" not in c[0] and "the mock" not in c[2]]
    report = render(tools, rows, checks, args.quick, args.k)
    if evals.LIVE is not None:
        report = report.replace("# P2, P3 and P5 on the mock model",
                                f"# P2, P3 and P5 on the model {evals.LIVE.model}", 1)
        report = re.sub(r"The mock plays a model.*?\(P5\)\.", "Paid measurement on a real model (human consent for "
                        "this stage). The results concern the model with the ck-adlc harness in this version.", report,
                        count=1, flags=re.S)
        report += (f"\nCost of this run: {evals.LIVE.spent:.2f} USD in {evals.LIVE.runs} runs "
                   f"(limit {evals.LIVE.budget:.2f} USD).\n")
    (out / "p2-p3-p5.md").write_text(report, encoding="utf-8")
    print(report)
    return 0 if all(ok for _, ok, _ in checks) else 1
