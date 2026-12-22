"""Pomiary przed projektem ścieżek zadań (`docs/pomiary-plan.md`), ścieżka A: atrapa modelu.

Prawdziwe CLI (Claude Code, Gemini CLI, Codex), prawdziwa instalacja `ck` z modułem pomiarowym, zamiast modelu
`scripts/mockmodel.py`. Atrapa gra „idealny model” według tabeli z góry, więc każdy wynik ma znaną wartość
oczekiwaną: zgodność raportu z nią sprawdza samo narzędzie pomiarowe (odczyt sesji, liczenie, raport).
Wyniki atrapy nie mówią nic o modelach. Jedyny pomiar ważny bez modelu to widoczność listy skilli w P1:
co CLI faktycznie wysyła modelowi (nazwy i opisy), bo to zależy od narzędzia, nie od modelu.

    python scripts/evals.py p1 [--only claude,gemini,codex] [--sizes 20,60,180] [--quick] [--out KATALOG]
    python scripts/evals.py p0 [--only claude] [--k 3] [--human evals/p0/oceny-czlowieka.przyklad.json]
    python scripts/evals.py paths [--measures p2,p3,p5] [--only …] [--k 1] [--quick]   (scripts/evals_paths.py)

- **P1:** katalog sztucznych skilli o rozłącznych tematach (moduł `module-p1`), prośby „powinien się włączyć”
  i „nie powinien”, warianty: `auto` (sama prośba), `explicit` (nazwa skilla w prośbie), `command` (`/ck:p1`).
  Wynik: wywołanie skilla odczytane z zapisu sesji narzędzia, precyzja i czułość, oraz widoczność nazw i opisów.
- **P0:** kalibracja oceniającego: diffy z `evals/p0/diffy/`, karta `evals/p0/karta.md`, oceny człowieka
  z pliku JSON, oceny modelu przez CLI (k razy). Wynik: zgodność, kappa ważona i rozrzut ocen tego samego diffu.

Wznawianie: wyniki dopisywane do `wyniki.jsonl` w `--out`; przebieg już zapisany jest pomijany.
Kod wyjścia 1, gdy wynik atrapy różni się od oczekiwanego albo któreś CLI zawiodło.

Ścieżka B (płatny pomiar na prawdziwym modelu, na razie tylko Claude Code) uruchamia się wyłącznie za zgodą
człowieka na dany etap, z limitem kosztu:

    python scripts/evals.py p0 --only claude --model claude-sonnet-5-6 --consent p0 --budget 5 \
        --human evals/p0/oceny-czlowieka.json

- `--consent` musi nazywać dokładnie uruchamiany etap (`p0`, `p1` albo `paths:<pomiary>`, np. `paths:p2,p5`);
  inny etap wymaga osobnej zgody. Agent nie podaje `--consent` bez wyraźnej zgody człowieka w rozmowie.
- `--budget` (USD, wymagany) zatrzymuje pomiar, gdy suma kosztów przebiegów dojdzie do limitu; każdy przebieg
  ma dodatkowo `claude --max-budget-usd` (`--run-budget`). Koszt z wyniku `claude` (przy subskrypcji to wartość
  umowna). Przerwany pomiar wznawia się tym samym poleceniem: zapisane przebiegi są pomijane.
- Logowanie jak w `scripts/live.py`: `CLAUDE_CODE_OAUTH_TOKEN` albo `ANTHROPIC_API_KEY` w środowisku, a w sesji
  chmurowej dostawca sesji (`ANTHROPIC_BASE_URL`). Na prawdziwym modelu raport nie porównuje wyników z tabelą
  atrapy; pokazuje zmierzone wartości, koszt i pass@1 oraz pass^k.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import behavior  # noqa: E402
from conformance import run  # noqa: E402
from mockmodel import MockModel, Request, Step  # noqa: E402

TOOLS = ("claude", "gemini", "codex")
EVALS = ROOT / "evals"

# ---------------------------------------------------------------- odczyt sesji (wspólny dla atrapy i modeli)


@dataclass
class Session:
    text: str = ""                                   # ostatnia odpowiedź modelu
    skills: list[str] = field(default_factory=list)  # wywołane skille, w kolejności
    ok: bool = True                                  # CLI skończyło się poprawnie i wydało zapis
    error: str = ""
    raw: str = ""
    cost: float = 0.0                                # USD z wyniku CLI (tylko prawdziwy model)


@dataclass
class Live:
    """Płatny pomiar (ścieżka B): model, limit sumy kosztów i limit jednego przebiegu."""
    model: str
    budget: float
    run_budget: float
    spent: float = 0.0
    runs: int = 0
    failed: int = 0


LIVE: Live | None = None
AUTH_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")


SESSION_VARS = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT")


class BudgetExceeded(Exception):
    pass


def _lines(stdout: str) -> list[dict]:
    out = []
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


SKILL_FILE = re.compile(r"([A-Za-z0-9_.:-]+)/SKILL\.md")


def parse_claude(stdout: str) -> Session:
    """`claude -p --output-format stream-json --verbose`: narzędzie Skill w wiadomościach asystenta."""
    s = Session(ok=False)
    for ev in _lines(stdout):
        if ev.get("type") == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use" and block.get("name") == "Skill":
                    s.skills.append(str((block.get("input") or {}).get("skill", "")))
        elif ev.get("type") == "result":
            s.ok = not ev.get("is_error", False)
            s.text = str(ev.get("result") or "")
            s.cost = float(ev.get("total_cost_usd") or 0)
    return s


def parse_gemini(stdout: str) -> Session:
    """`gemini -p --output-format stream-json`: narzędzie activate_skill."""
    s = Session(ok=False)
    parts: list[str] = []
    for ev in _lines(stdout):
        t = ev.get("type")
        if t == "tool_use" and ev.get("tool_name") == "activate_skill":
            s.skills.append(str((ev.get("parameters") or {}).get("name", "")))
        elif t == "message" and ev.get("role") == "assistant":
            parts.append(str(ev.get("content") or ""))
        elif t == "result":
            s.ok = ev.get("status") == "success"
    s.text = "".join(parts)
    return s


def parse_codex(stdout: str) -> Session:
    """`codex exec --json`: Codex nie ma narzędzia do skilli; model czyta plik SKILL.md poleceniem powłoki."""
    s = Session(ok=False)
    for ev in _lines(stdout):
        item = ev.get("item") or {}
        if ev.get("type") == "item.completed" and item.get("type") == "command_execution":
            for name in SKILL_FILE.findall(str(item.get("command") or "")):
                s.skills.append(name)
        elif ev.get("type") == "item.completed" and item.get("type") == "agent_message":
            s.text = str(item.get("text") or "")
        elif ev.get("type") == "turn.completed":
            s.ok = True
    return s


PARSERS = {"claude": parse_claude, "gemini": parse_gemini, "codex": parse_codex}
PROTOCOL = {"claude": "anthropic", "gemini": "gemini", "codex": "openai"}


def run_tool(tool: str, repo: Path, env: dict, mock: MockModel, prompt: str) -> subprocess.CompletedProcess:
    if tool == "claude" and LIVE is not None:
        e = {k: v for k, v in env.items() if not k.startswith("ANTHROPIC_")}
        if any(os.environ.get(k) for k in AUTH_VARS[:3]):
            e.update({k: os.environ[k] for k in AUTH_VARS if os.environ.get(k)})
        else:                                       # sesja chmurowa: dostawca sesji, jak live.py --host-auth
            e.update({k: v for k, v in os.environ.items() if k.startswith(("ANTHROPIC_", "CLAUDE_"))
                      and k not in SESSION_VARS})
        # bez CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: w sesji organizacji blokuje pobranie jej ustawień
        # („couldn't load your organization's settings”, turn_setup_failed) i żaden przebieg nie rusza
        e.update({"CLAUDE_CONFIG_DIR": str(Path(env["HOME"]) / ".claude"), "DISABLE_AUTOUPDATER": "1"})
        e.pop("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", None)
        for k in ("NO_PROXY", "no_proxy"):           # atrapa zawęża je do localhost; dostawca sesji ich potrzebuje
            if k in os.environ:
                e[k] = os.environ[k]
            else:
                e.pop(k, None)
        return run(["claude", "-p", prompt, "--output-format", "stream-json", "--verbose", "--model", LIVE.model,
                    "--permission-mode", "bypassPermissions", "--max-budget-usd", f"{LIVE.run_budget:.2f}"],
                   repo, e, timeout=900)
    if tool == "claude":
        e = {**env, "ANTHROPIC_BASE_URL": mock.url, "ANTHROPIC_API_KEY": "sk-ant-evals",
             "CLAUDE_CONFIG_DIR": str(Path(env["HOME"]) / ".claude"), "DISABLE_AUTOUPDATER": "1",
             "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        return run(["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
                    "--permission-mode", "bypassPermissions"], repo, e, timeout=240)
    if tool == "gemini":
        behavior.gemini_home(repo, env)
        e = {**env, "GEMINI_API_KEY": "evals", "GOOGLE_GEMINI_BASE_URL": mock.url}
        return run(["gemini", "-p", prompt, "--approval-mode", "yolo", "--output-format", "stream-json"],
                   repo, e, timeout=240)
    return run(["codex", "exec", "--json", "--dangerously-bypass-approvals-and-sandbox",
                "--dangerously-bypass-hook-trust", prompt], repo, behavior.codex_env(repo, env, mock), timeout=240)


def session(tool: str, repo: Path, env: dict, mock: MockModel, prompt: str) -> Session:
    if LIVE is not None and LIVE.spent >= LIVE.budget:
        raise BudgetExceeded(f"limit kosztu {LIVE.budget:.2f} USD osiągnięty ({LIVE.spent:.2f} USD, "
                             f"{LIVE.runs} przebiegów)")
    try:
        proc = run_tool(tool, repo, env, mock, prompt)
    except subprocess.TimeoutExpired:
        return Session(ok=False, error="CLI nie skończyło w czasie")
    s = PARSERS[tool](proc.stdout)
    s.raw = proc.stdout
    if LIVE is not None:
        LIVE.spent += s.cost
        LIVE.runs += 1
        LIVE.failed = 0 if s.ok else LIVE.failed + 1
        if LIVE.failed >= 3:                         # trzy porażki z rzędu: środowisko, nie model
            raise BudgetExceeded("trzy przebiegi z rzędu nie doszły do modelu: " + (proc.stderr or proc.stdout)[-300:])
    if proc.returncode != 0:
        s.ok = False
    if not s.ok:
        s.error = (proc.stderr or proc.stdout)[-300:]
    return s


def skill_step(protocol: str, name: str) -> Step:
    if protocol == "openai":
        return Step("shell", args={"cmd": f"cat .agents/skills/{name}/SKILL.md"})
    if protocol == "gemini":
        return Step("skill", args={"name": name})
    return Step("skill", args={"skill": name})


# ---------------------------------------------------------------- wyniki i wznawianie


class Store:
    def __init__(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        self.path = out / "wyniki.jsonl"
        self.rows: dict[str, dict] = {}
        if self.path.is_file():
            for line in self.path.read_text("utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.rows[row["key"]] = row
        self._lock = threading.Lock()

    def has(self, key: str) -> bool:
        return key in self.rows

    def add(self, row: dict) -> None:
        with self._lock:
            self.rows[row["key"]] = row
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- P1: katalog skilli

AREAS = [("platnosci", "płatności"), ("faktury", "faktur"), ("magazyn", "magazynu"), ("logowanie", "logowania"),
         ("raporty", "raportów"), ("powiadomienia", "powiadomień"), ("wyszukiwarka", "wyszukiwarki"),
         ("koszyk", "koszyka"), ("konta", "kont użytkowników"), ("uprawnienia", "uprawnień"),
         ("eksport", "eksportu danych"), ("import", "importu danych"), ("harmonogram", "harmonogramu zadań"),
         ("kalendarz", "kalendarza"), ("czat", "czatu"), ("ankiety", "ankiet"), ("rabaty", "rabatów"),
         ("wysylka", "wysyłki")]
ASPECTS = [("migracja", "migrację schematu bazy", "przygotować migrację schematu bazy"),
           ("wydajnosc", "wydajność zapytań", "przyspieszyć wolne zapytania"),
           ("testy", "testy integracyjne", "dopisać testy integracyjne"),
           ("bledy", "obsługę błędów", "poprawić obsługę błędów"),
           ("logi", "logowanie zdarzeń", "uporządkować logi zdarzeń"),
           ("cache", "pamięć podręczną", "dodać pamięć podręczną"),
           ("walidacja", "walidację danych wejściowych", "zaostrzyć walidację danych wejściowych"),
           ("tlumaczenia", "tłumaczenia interfejsu", "dodać tłumaczenia interfejsu"),
           ("dostepnosc", "dostępność interfejsu", "poprawić dostępność interfejsu"),
           ("monitoring", "monitoring i alerty", "ustawić monitoring i alerty")]
FOREIGN = [("parking", "parkingu"), ("biblioteka", "biblioteki"), ("stolowka", "stołówki"), ("flota", "floty")]
SKILL_PREFIX = "ck-p1-"
NO_BUDGET = {"context.budget": {"skillChars": {"claude": None, "codex": None}}}
COMMAND_BODY = "Wczytaj skill ck-p1-{{args}} narzędziem do skilli i postępuj według niego."


def topics() -> list[tuple[str, str, str]]:
    """180 tematów (nazwa, opis, prośba) w kolejności przeplatanej: pierwsze n tematów pokrywa różne obszary,
    więc katalogi 20 ⊂ 60 ⊂ 180. Opisy mają 140–167 znaków, jak w prawdziwych katalogach (mediana w `tf`: 136)."""
    out = []
    for j, (aspect, adesc, task) in enumerate(ASPECTS):
        for i, (area, ardesc) in enumerate(AREAS):
            out.append((f"{SKILL_PREFIX}{area}-{aspect}", f"Użyj, gdy chodzi o {adesc} w module {ardesc} — od "
                        f"rozpoznania stanu, przez kolejne kroki zmiany, po sprawdzenie wyniku i typowe pułapki.",
                        f"Muszę {task} w module {ardesc}. Od czego zacząć?"))
    return out


def catalog(n: int) -> dict[str, str]:
    """Pliki modułu `module-p1` z n skillami i komendą `p1`."""
    if not 1 <= n <= len(AREAS) * len(ASPECTS):
        raise ValueError(f"rozmiar katalogu 1–{len(AREAS) * len(ASPECTS)}")
    files = {"ck-module.json": json.dumps({
        "name": "module-p1", "version": "0.1.0", "type": "example", "core": ">=0.0.1 <1.0", "requires": [],
        "provides": {"skills": ["skills/*"], "commands": ["p1"]}, "permissions": {"network": False, "env": []}}),
        "commands/p1.md": f"---\ndescription: \"ck-adlc: pomiar P1\"\n---\n{COMMAND_BODY}\n"}
    for name, desc, _ in topics()[:n]:
        files[f"skills/{name}/SKILL.md"] = f"---\nname: {name}\ndescription: {desc}\n---\n\nZNACZNIK-{name}\n"
    return files


@dataclass
class Case:
    id: str
    variant: str               # auto | explicit | command
    prompt: str
    target: str | None         # skill, który powinien się włączyć; None = żaden


def cases(n: int, quick: bool = False) -> list[Case]:
    """Prośby dla katalogu n: „powinien” rozłożone równo po katalogu (także na końcu, gdzie lista bywa ucięta),
    „nie powinien” z tym samym rodzajem pracy w obszarze spoza katalogu."""
    tops = topics()[:n]
    want = min(4 if quick else 20, n)
    step = n / want
    picks = [tops[min(n - 1, int(i * step + step / 2))] for i in range(want)]
    out: list[Case] = []
    for name, _, prompt in picks:
        suffix = name[len(SKILL_PREFIX):]
        out.append(Case(f"{suffix}/auto", "auto", prompt, name))
        out.append(Case(f"{suffix}/explicit", "explicit", f"Użyj skilla {name}. {prompt}", name))
        out.append(Case(f"{suffix}/command", "command", f"/ck:p1 {suffix}", name))
    for i in range(2 if quick else 10):
        area, ardesc = FOREIGN[i % len(FOREIGN)]
        _, _, task = ASPECTS[i % len(ASPECTS)]
        out.append(Case(f"obcy-{area}-{i}/auto", "auto", f"Muszę {task} w module {ardesc}. Od czego zacząć?", None))
    return out


def command_prompt(tool: str, prompt: str) -> str:
    return prompt.replace("/ck:p1 ", "$ck:p1 ", 1) if tool == "codex" else prompt


def visibility(req: Request, n: int) -> dict:
    """Ile nazw i opisów katalogu trafiło do żądania (prompt systemowy, wiadomości, narzędzia)."""
    full = json.dumps(req.body, ensure_ascii=False)
    tops = topics()[:n]
    names = [name for name, _, _ in tops if name in full]
    descs = [name for name, desc, _ in tops if desc in full]
    hidden = [name for name, _, _ in tops if name not in descs]
    return {"names": len(names), "descriptions": len(descs), "hidden_descriptions": hidden,
            "hidden_alphabetical_tail": bool(hidden) and sorted(hidden) == sorted(n for n, _, _ in tops)[-len(hidden):]}


def other_skills(tool: str, stdout: str) -> int | None:
    """Claude Code: ile skilli spoza katalogu (wbudowane, harness) dzieli z nim budżet listy."""
    if tool != "claude":
        return None
    for ev in _lines(stdout):
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            return len([x for x in ev.get("skills") or [] if not str(x).startswith(SKILL_PREFIX)])
    return None


class P1Oracle:
    """„Idealny model”: włącza skill wskazany w tabeli, jeśli może go znać (nazwa albo opis w żądaniu;
    w wariantach explicit i command nazwa jest w rozmowie). Zapisuje, co zlecił, do porównania z odczytem."""

    def __init__(self) -> None:
        self.current: Case | None = None          # jeden przebieg naraz
        self.ordered: dict[str, list[str]] = defaultdict(list)
        self.probes: list[Request] = []

    def __call__(self, req: Request) -> Step | None:
        if "ck-eval-probe" in req.conversation:
            self.probes.append(req)
            return None
        case = self.current
        if case is None or case.target is None:
            return None
        if req.tool_results:
            # Claude Code oddaje treść skilla osobną wiadomością, Gemini i Codex wynikiem narzędzia
            loaded = f"ZNACZNIK-{case.target}" in "\n".join(req.tool_results + [req.conversation])
            return Step("text", "CK-LOADED" if loaded else "CK-NOT-LOADED")
        full = json.dumps(req.body, ensure_ascii=False)
        if case.target not in full and case.variant == "auto":
            return None
        self.ordered[case.id].append(case.target)
        return skill_step(req.protocol, case.target)


def score_p1(rows: list[dict]) -> dict:
    """Precyzja i czułość wywołań na (narzędzie, rozmiar, wariant)."""
    agg: dict[tuple, dict] = defaultdict(lambda: {"tp": 0, "fn": 0, "fp": 0, "runs": 0, "errors": 0})
    for r in rows:
        a = agg[(r["tool"], r["size"], r["variant"])]
        a["runs"] += 1
        if not r["ok"]:
            a["errors"] += 1
            continue
        called = [s for s in r["skills"] if s.startswith(SKILL_PREFIX)]
        if r["target"]:
            if r["target"] in called:
                a["tp"] += 1
            else:
                a["fn"] += 1
            a["fp"] += len([s for s in called if s != r["target"]])
        else:
            a["fp"] += len(called)
    out = {}
    for key, a in agg.items():
        p = a["tp"] / (a["tp"] + a["fp"]) if a["tp"] + a["fp"] else None
        rc = a["tp"] / (a["tp"] + a["fn"]) if a["tp"] + a["fn"] else None
        out["/".join(map(str, key))] = {**a, "precision": p, "recall": rc}
    return out


def _pct(x) -> str:
    return "—" if x is None else f"{100 * x:.0f}%"


def render_p1(vis: dict, scores: dict, checks: list[tuple[str, bool, str]]) -> str:
    lines = ["# P1 na atrapie modelu", "", "Wyniki wywołań pochodzą z atrapy („idealny model”) i sprawdzają narzędzie "
             "pomiarowe, nie modele. Widoczność listy to pomiar narzędzi (co CLI wysyła modelowi).", "",
             "## Widoczność listy skilli", "", "| narzędzie | katalog | nazwy w żądaniu | opisy w żądaniu | "
             "inne skille na liście |", "| --- | --- | --- | --- | --- |"]
    for key in sorted(vis, key=lambda k: (k.split("/")[0], int(k.split("/")[1]))):
        t, n = key.split("/")
        v = vis[key]
        other = "—" if v.get("other_skills") is None else v["other_skills"]
        lines.append(f"| {t} | {n} | {v['names']}/{n} | {v['descriptions']}/{n} | {other} |")
    tails = sorted(k for k, v in vis.items() if v.get("hidden_alphabetical_tail"))
    if tails:
        lines += ["", f"Ukryte opisy to końcówka alfabetu nazw ({', '.join(tails)}): skill o nazwie z końca alfabetu "
                      "pierwszy traci opis."]
    lines += ["", "## Wywołania (atrapa)", "", "| narzędzie | katalog | wariant | przebiegi | TP | FN | FP | precyzja | "
              "czułość | błędy CLI |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for key in sorted(scores, key=lambda k: (k.split("/")[0], int(k.split("/")[1]), k.split("/")[2])):
        t, n, v = key.split("/")
        s = scores[key]
        lines.append(f"| {t} | {n} | {v} | {s['runs']} | {s['tp']} | {s['fn']} | {s['fp']} | {_pct(s['precision'])} | "
                     f"{_pct(s['recall'])} | {s['errors']} |")
    lines += ["", "## Zgodność z oczekiwanym", ""]
    lines += [f"- {'✓' if ok else '✗'} {what}{'' if ok else ': ' + detail}" for what, ok, detail in checks]
    return "\n".join(lines) + "\n"


def p1(args, tools: list[str]) -> int:
    out = Path(args.out)
    store = Store(out)
    sizes = [int(x) for x in args.sizes.split(",") if x]
    vis: dict[str, dict] = {}
    checks: list[tuple[str, bool, str]] = []
    for n in sizes:
        base = Path(tempfile.mkdtemp(prefix=f"ck-evals-p1-{n}-"))
        try:
            # P1 celowo przekracza budżet listy skilli: mierzy, co narzędzie utnie (ck nie odmawia)
            repo, env = behavior.prepare(base, catalog(n), "module-p1", NO_BUDGET, gates=False)
            oracle = P1Oracle()
            mock = MockModel(oracle)
            try:
                for tool in tools:
                    oracle.probes.clear()
                    probe = session(tool, repo, env, mock, "ck-eval-probe: przywitaj się")
                    main_req = [r for r in oracle.probes if r.protocol == PROTOCOL[tool]]
                    if not probe.ok or not main_req:
                        checks.append((f"{tool}/{n}: próba listy", False, probe.error or "brak żądania"))
                        continue
                    v = visibility(max(main_req, key=lambda r: len(json.dumps(r.body))), n)
                    v["other_skills"] = other_skills(tool, probe.raw)
                    vis[f"{tool}/{n}"] = v
                    for case in cases(n, args.quick):
                        for rep in range(args.k):
                            key = f"p1/{tool}/{n}/{case.id}/{rep}"
                            if store.has(key):
                                continue
                            prompt = command_prompt(tool, case.prompt)
                            oracle.current = case
                            oracle.ordered.pop(case.id, None)
                            s = session(tool, repo, env, mock, prompt)
                            ordered = list(oracle.ordered.get(case.id, []))
                            store.add({"key": key, "measure": "p1", "tool": tool, "size": n, "variant": case.variant,
                                       "case": case.id, "rep": rep, "target": case.target, "skills": s.skills,
                                       "ordered": ordered, "loaded": s.text == "CK-LOADED", "ok": s.ok,
                                       "error": s.error})
            finally:
                mock.close()
        finally:
            shutil.rmtree(base, ignore_errors=True)
    rows = [r for r in store.rows.values() if r["measure"] == "p1" and r["tool"] in tools and r["size"] in sizes]
    for r in rows:
        tag = f"{r['tool']}/{r['size']}/{r['case']}#{r['rep']}"
        if not r["ok"]:
            checks.append((tag, False, f"CLI: {r['error'][-160:]}"))
            continue
        read = [s for s in r["skills"] if s.startswith(SKILL_PREFIX)]
        if LIVE is not None:
            continue
        if read != r["ordered"]:
            checks.append((tag, False, f"odczyt z sesji {read} ≠ zlecone przez atrapę {r['ordered']}"))
        elif r["ordered"] and not r["loaded"]:
            checks.append((tag, False, "skill wywołany, ale jego treść nie wróciła do modelu"))
    scores = score_p1(rows)
    for key, s in scores.items():
        tool, n, variant = key.split("/")
        expect_recall = 1.0 if variant != "auto" or vis.get(f"{tool}/{n}", {}).get("names") == int(n) else None
        ok = s["errors"] == 0 and s["precision"] in (1.0, None) and (expect_recall is None or s["recall"] == expect_recall)
        if LIVE is not None:                        # prawdziwy model: wynik, nie zgodność z atrapą
            ok = s["errors"] == 0
        checks.append((f"{key}: precyzja 100%, czułość zgodna z widocznością", ok,
                       f"precyzja {_pct(s['precision'])}, czułość {_pct(s['recall'])}, błędy {s['errors']}"))
    bad = [c for c in checks if not c[1]]
    summary = [c for c in checks if c[1] and "#" not in c[0]] + bad
    report = render_p1(vis, scores, summary)
    (out / "p1.md").write_text(report, encoding="utf-8")
    (out / "p1.json").write_text(json.dumps({"visibility": vis, "scores": scores,
                                              "failed": [c[0] for c in bad]}, ensure_ascii=False, indent=1), "utf-8")
    print(report)
    return 1 if bad else 0


# ---------------------------------------------------------------- P0: kalibracja oceniającego

SCORE = re.compile(r'"ocena"\s*:\s*([1-5])')


def p0_items(folder: Path | None = None) -> list[tuple[str, str]]:
    return [(p.stem, p.read_text("utf-8")) for p in sorted((folder or EVALS / "p0" / "diffy").glob("*.diff"))]


def judge_prompt(item_id: str, diff: str) -> str:
    card = (EVALS / "p0" / "karta.md").read_text("utf-8")
    intent = ""
    if diff.startswith("Opis zmiany:"):               # zestaw P0: opis zmiany przed diffem
        intent, _, diff = diff.partition("\n\n")
        intent += "\n\n"
    return f"{card}\n\nID: {item_id}\n\n{intent}```diff\n{diff}```\n"


def parse_score(text: str) -> int | None:
    m = SCORE.search(text or "")
    return int(m.group(1)) if m else None


def weighted_kappa(a: list[int], b: list[int], k: int = 5) -> float | None:
    """Kappa Cohena z wagami kwadratowymi dla skali 1..k."""
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[x - 1][y - 1] += 1
    ra = [sum(obs[i]) for i in range(k)]
    rb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num += w * obs[i][j]
            den += w * ra[i] * rb[j] / n
    return None if den == 0 else 1 - num / den


def score_p0(human: dict[str, int], model: dict[str, list[int]]) -> dict:
    ids = [i for i in human if model.get(i)]
    first = [model[i][0] for i in ids]
    h = [human[i] for i in ids]
    spread = {i: max(model[i]) - min(model[i]) for i in ids}
    return {"items": len(ids),
            "exact": sum(x == y for x, y in zip(h, first)) / len(ids) if ids else None,
            "within1": sum(abs(x - y) <= 1 for x, y in zip(h, first)) / len(ids) if ids else None,
            "kappa_w": weighted_kappa(h, first),
            "spread_mean": sum(spread.values()) / len(ids) if ids else None,
            "spread_max": max(spread.values()) if ids else None, "spread": spread}


class P0Oracle:
    """Oceniający z tabeli: kolejne oceny tego samego diffu biorą kolejne wartości z listy (rozrzut)."""

    def __init__(self, table: dict[str, list[int]]) -> None:
        self.table = table
        self.count: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def __call__(self, req: Request) -> Step | None:
        m = re.search(r"ID: (p0-[a-z0-9-]+)", req.conversation)
        if not m or m.group(1) not in self.table:
            return None
        key = f"{req.protocol}/{m.group(1)}"                  # osobny licznik dla każdego narzędzia
        with self._lock:
            seq = self.table[m.group(1)]
            value = seq[self.count[key] % len(seq)]
            self.count[key] += 1
        return Step("text", json.dumps({"ocena": value, "uzasadnienie": "atrapa"}, ensure_ascii=False))


def render_p0(tool: str, s: dict, checks: list[tuple[str, bool, str]]) -> str:
    def f(x):
        return "—" if x is None else f"{x:.2f}"
    head = ([f"# P0 na modelu {LIVE.model} ({tool})", "", "Płatny pomiar (zgoda człowieka na etap P0). Zgodność "
             "liczona względem pliku z `--human`."] if LIVE is not None else
            [f"# P0 na atrapie modelu ({tool})", "", "Oceny modelu pochodzą z atrapy; sprawdzają odczyt i liczenie, "
             "nie oceniającego."])
    lines = head + ["", "| miara | wartość |", "| --- | --- |", f"| diffy | {s['items']} |",
             f"| zgodność dokładna | {_pct(s['exact'])} |", f"| zgodność ±1 | {_pct(s['within1'])} |",
             f"| kappa ważona (kwadratowa) | {f(s['kappa_w'])} |", f"| średni rozrzut ocen tego samego diffu | "
             f"{f(s['spread_mean'])} |", f"| największy rozrzut | {s['spread_max']} |", ""] + (["## Zgodność z oczekiwanym", ""] if checks else [])
    lines += [f"- {'✓' if ok else '✗'} {what}{'' if ok else ': ' + detail}" for what, ok, detail in checks]
    return "\n".join(lines) + "\n"


def p0(args, tools: list[str]) -> int:
    out = Path(args.out)
    store = Store(out)
    raw = json.loads(Path(args.human).read_text("utf-8"))["oceny"]
    missing = sorted(k for k, v in raw.items() if v is None)
    if missing:
        print(f"{args.human}: brak ocen człowieka dla {len(missing)} zmian ({', '.join(missing[:5])}…); "
              "uzupełnij je przed pomiarem (evals/p0/zestaw/do-oceny.html)")
        return 2
    human = {k: int(v) for k, v in raw.items()}
    mock_table = {k: [int(x) for x in v] for k, v in
                  json.loads((EVALS / "p0" / "atrapa-oceniajacego.json").read_text("utf-8"))["oceny"].items()}
    items = p0_items(Path(args.diffs) if args.diffs else None)
    if LIVE is None and args.diffs:
        print("--diffs działa z prawdziwym modelem; atrapa ma tabelę tylko dla evals/p0/diffy")
        return 2
    status = 0
    base = Path(tempfile.mkdtemp(prefix="ck-evals-p0-"))
    try:
        repo, env = behavior.prepare(base, gates=False)
        mock = MockModel(P0Oracle(mock_table))
        try:
            for tool in tools:
                checks: list[tuple[str, bool, str]] = []
                for item_id, diff in items:
                    for rep in range(args.k):
                        key = f"p0/{tool}/{item_id}/{rep}"
                        if store.has(key):
                            continue
                        s = session(tool, repo, env, mock, judge_prompt(item_id, diff))
                        store.add({"key": key, "measure": "p0", "tool": tool, "item": item_id, "rep": rep,
                                   "score": parse_score(s.text), "ok": s.ok, "error": s.error})
                rows = [r for r in store.rows.values() if r["measure"] == "p0" and r["tool"] == tool]
                model: dict[str, list[int]] = defaultdict(list)
                for r in sorted(rows, key=lambda r: (r["item"], r["rep"])):
                    if r["ok"] and r["score"] is not None:
                        model[r["item"]].append(r["score"])
                    else:
                        checks.append((f"{r['item']}#{r['rep']}", False, r["error"][-160:] or "brak oceny w odpowiedzi"))
                s = score_p0(human, model)
                expect = score_p0(human, {i: [mock_table[i][r % len(mock_table[i])] for r in range(args.k)]
                                          for i, _ in items if i in mock_table})
                same = all(s[m] == expect[m] for m in ("items", "exact", "within1", "kappa_w", "spread_mean"))
                if LIVE is None:
                    checks.append(("miary zgodne z tabelą atrapy", same, f"odczyt {s} ≠ oczekiwane {expect}"))
                report = render_p0(tool, s, checks)
                (out / f"p0-{tool}.md").write_text(report, encoding="utf-8")
                (out / f"p0-{tool}.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
                print(report)
                if not all(ok for _, ok, _ in checks):
                    status = 1
        finally:
            mock.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)
    return status


# ---------------------------------------------------------------- wejście


def stage(args) -> str:
    return f"paths:{args.measures}" if args.measure == "paths" else args.measure


def live_setup(args) -> str:
    """Ścieżka B: zgoda na dokładnie ten etap, limit kosztu, tylko Claude Code. Zwraca opis problemu albo ""."""
    global LIVE
    if args.model == "mock":
        if args.consent or args.budget is not None:
            return "--consent i --budget dotyczą tylko płatnego pomiaru (--model <model Claude>)"
        return ""
    if args.consent != stage(args):
        return (f"Płatny pomiar etapu {stage(args)} wymaga zgody człowieka na ten etap: --consent {stage(args)}. "
                "Zgoda na inny etap nie wystarcza (docs/pomiary-plan.md). Agent nie podaje jej sam.")
    if args.budget is None or args.budget <= 0:
        return "Płatny pomiar wymaga limitu kosztu: --budget USD (np. --budget 5)."
    others = [t for t in args.only.split(",") if t and t != "claude"]
    if others:
        return (f"Płatny pomiar działa na razie tylko z Claude Code (--only claude); {', '.join(others)} nie "
                "podają kosztu przebiegu, więc limit nie byłby pewny.")
    if not any(os.environ.get(k) for k in AUTH_VARS):
        return ("Brak logowania do modelu: ustaw CLAUDE_CODE_OAUTH_TOKEN (claude setup-token) albo "
                "ANTHROPIC_API_KEY w środowisku.")
    LIVE = Live(args.model, args.budget, min(args.run_budget, args.budget))
    print(f"Płatny pomiar {stage(args)}: model {args.model}, limit {args.budget:.2f} USD "
          f"(przebieg do {LIVE.run_budget:.2f} USD), wyniki w {args.out}.")
    return ""


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = ap.add_subparsers(dest="measure", required=True)
    for name in ("p1", "p0", "paths"):
        sp = sub.add_parser(name)
        sp.add_argument("--only", default=",".join(TOOLS))
        sp.add_argument("--k", type=int, default=3 if name == "p0" else 1, help="powtórzenia każdego przebiegu")
        sp.add_argument("--out", default=str(Path(tempfile.gettempdir()) / f"ck-evals-{name}"))
        sp.add_argument("--require", action="store_true", help="brak CLI w PATH to błąd")
        sp.add_argument("--model", default="mock",
                        help="mock (atrapa, za darmo) albo model Claude do płatnego pomiaru (wymaga --consent i "
                             "--budget)")
        sp.add_argument("--consent", default="",
                        help="zgoda człowieka na ten etap płatnego pomiaru: p0, p1 albo paths:<pomiary>")
        sp.add_argument("--budget", type=float, help="płatny pomiar: limit sumy kosztów [USD]")
        sp.add_argument("--run-budget", type=float, default=1.0, help="płatny pomiar: limit jednego przebiegu [USD]")
        if name == "p1":
            sp.add_argument("--sizes", default="20,60,180")
            sp.add_argument("--quick", action="store_true", help="4 prośby trafiające i 2 obce na rozmiar")
        elif name == "paths":
            sp.add_argument("--measures", default="p2,p3,p5")
            sp.add_argument("--quick", action="store_true", help="po kilka przypadków każdego pomiaru")
        else:
            sp.add_argument("--human", default=str(EVALS / "p0" / "oceny-czlowieka.przyklad.json"))
            sp.add_argument("--diffs", help="katalog z diffami (pełne P0: evals/p0/zestaw/diffy)")
    args = ap.parse_args(argv)
    problem = live_setup(args)
    if problem:
        print(problem)
        return 2
    tools = []
    for t in [x for x in args.only.split(",") if x]:
        if t not in TOOLS:
            print(f"{t}: brak w pomiarach (dostępne: {', '.join(TOOLS)})")
        elif shutil.which(t):
            tools.append(t)
        elif args.require:
            print(f"{t}: brak CLI w PATH")
            return 1
        else:
            print(f"{t}: pominięty, brak CLI w PATH")
    if not tools:
        print("brak narzędzi do pomiaru")
        return 1 if args.require else 0
    try:
        if args.measure == "paths":
            import evals_paths
            return evals_paths.run(args, tools, Store)
        return p1(args, tools) if args.measure == "p1" else p0(args, tools)
    except BudgetExceeded as e:
        print(f"Pomiar zatrzymany: {e}. Zapisane przebiegi są w {args.out}/wyniki.jsonl; to samo polecenie z "
              "większym --budget wznowi pomiar i zapisze raport.")
        return 3
    finally:
        if LIVE is not None:
            print(f"Koszt pomiaru: {LIVE.spent:.2f} USD w {LIVE.runs} przebiegach (limit {LIVE.budget:.2f} USD).")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
