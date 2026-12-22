"""Test zgodności z prawdziwymi narzędziami (bez kluczy API i bez modelu).

Zakłada repo testowe, instaluje harness z adapterami Claude, Codex i Gemini oraz moduł z skillem, komendą
i agentem, a potem sprawdza, co każde CLI naprawdę wczytuje:

- Claude Code: zdarzenie `init` z `claude -p --output-format stream-json` (agenci, skille, komendy);
  żądanie do API trafia do lokalnego serwera, który je tylko zapisuje.
- Codex: `codex debug prompt-input` (to, co zobaczyłby model: agenci, skille, komendy `$ck:*`).
- Gemini CLI: żądanie przechwycone przez lokalny serwer (`GOOGLE_GEMINI_BASE_URL`); agent projektu jest
  ładowany dopiero po zgodzie człowieka, więc test sprawdza obie strony: bez zgody go nie ma, ze zgodą jest,
  a `ck info` liczy tę samą sumę co Gemini.
- Copilot CLI: pominięty, bo bez ważnego tokenu z Copilotem nie wczytuje niczego.

    python scripts/conformance.py [--only claude,codex,gemini] [--require]

Brak CLI w PATH to pominięcie (z `--require`: błąd). Kod wyjścia 1, gdy któreś sprawdzenie nie przeszło.
Uruchamiany co noc w CI (`.github/workflows/conformance.yml`), żeby zmiana formatu w narzędziu wyszła od razu.
"""

from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = "ck-hello-reviewer"
AGENTS = [AGENT, "ck-hello-runner"]
MODULE = {
    "ck-module.json": json.dumps({
        "name": "module-hello", "version": "0.2.0", "type": "example", "core": ">=0.0.1 <1.0", "requires": [],
        "provides": {"skills": ["skills/*"], "commands": ["hello"], "agents": ["agents/*.md"]},
        "permissions": {"network": False, "env": []}}),
    "skills/ck-greeting/SKILL.md": "---\nname: ck-greeting\ndescription: Użyj, gdy użytkownik prosi o powitanie "
                                   "z ck-adlc.\n---\n\nPrzywitaj użytkownika jednym zdaniem.\n",
    "commands/hello.md": "---\ndescription: \"ck-adlc: powitanie\"\n---\nPowitanie dla: {{args}}\n",
    "agents/hello-reviewer.md": "---\nname: hello-reviewer\ndescription: Użyj, gdy trzeba sprawdzić agentów "
                                "modułów ck-adlc.\ntier: fast\nreason: tylko odczyt\nskills: [ck-greeting]\ncapabilities: [read]\n"
                                "invocation: explicit\n---\n\nPrzeczytaj repo i zrób krótki raport.\n",
    "agents/hello-runner.md": "---\nname: hello-runner\ndescription: Użyj, gdy trzeba sprawdzić guardy rdzenia w agencie "
                              "z powłoką.\ntier: fast\nreason: test guardów w agencie\ncapabilities: [read, shell]\ninvocation: explicit\n---\n\n"
                              "Wykonaj polecenie, o które prosi użytkownik, i zwróć wynik.\n",
}


class Results:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def check(self, tool: str, what: str, ok: bool, detail: str = "") -> None:
        self.rows.append((tool, what, "✓" if ok else f"✗ {detail}".rstrip()))

    def skip(self, tool: str, why: str) -> None:
        self.rows.append((tool, "(pominięty)", why))

    @property
    def failed(self) -> bool:
        return any(r[2].startswith("✗") for r in self.rows)

    def render(self) -> str:
        w = max(len(r[1]) for r in self.rows) if self.rows else 0
        return "\n".join(f"{t:<8} {what:<{w}}  {res}" for t, what, res in self.rows)


# ---------------------------------------------------------------- przechwytywanie żądań do API


class Capture:
    """Serwer HTTP na 127.0.0.1, który zapisuje treść żądań i odpowiada błędem 400: CLI kończy się, a my mamy
    dokładnie to, co wysłałoby do modelu (prompt systemowy, narzędzia, agentów)."""

    def __init__(self) -> None:
        self.bodies: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - nazwa z http.server
                n = int(self.headers.get("Content-Length", 0) or 0)
                outer.bodies.append(self.rfile.read(n).decode("utf-8", "replace"))
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"type":"invalid_request_error","code":400,"message":"capture",'
                                 b'"status":"INVALID_ARGUMENT"}}')

            do_GET = do_POST

            def log_message(self, *args) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def text(self) -> str:
        return "\n".join(self.bodies)

    def close(self) -> None:
        self.server.shutdown()


# ---------------------------------------------------------------- przygotowanie


def run(cmd: list[str], cwd: Path, env: dict, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def setup(base: Path, adapters: list[str], module: dict | None = None,
          name: str = "module-hello", settings: dict | None = None) -> tuple[Path, dict]:
    """`settings`: ustawienia projektu przed dodaniem modułu (klucz → wartość JSON), np. wyłączony budżet listy
    skilli w pomiarze P1, który celowo go przekracza."""
    home = base / "home"
    repo = base / "repo"
    tmp = base / "tmp"                 # TMPDIR osobno: guard przepuszcza zapis w katalogu tymczasowym systemu
    for d in (home, repo, tmp):
        d.mkdir()
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("ANTHROPIC_", "CLAUDE_", "OPENAI_", "CODEX_", "GEMINI_", "GOOGLE_"))}
    env.update({"HOME": str(home), "USERPROFILE": str(home), "CK_TOOLS_HOME": str(home), "TMPDIR": str(tmp),
                "TEMP": str(tmp), "TMP": str(tmp),
                "PYTHONPATH": str(ROOT / "src"), "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
                "GIT_AUTHOR_NAME": "ck", "GIT_AUTHOR_EMAIL": "ck@example.invalid",
                "GIT_COMMITTER_NAME": "ck", "GIT_COMMITTER_EMAIL": "ck@example.invalid"})
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for rel, text in (MODULE if module is None else module).items():
        p = repo / name / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    ck = [sys.executable, "-m", "ck"]
    steps = [["install", "--private", "--adapter", ",".join(adapters), "--yes"]]
    steps += [["config", "set", k, json.dumps(v), "--project"] for k, v in (settings or {}).items()]
    steps.append(["module", "add", f"./{name}", "--yes"])
    for args in steps:
        r = run(ck + args, repo, env)
        if r.returncode != 0:
            raise SystemExit(f"ck {' '.join(args)} nie przeszło:\n{r.stdout}\n{r.stderr}")
    return repo.resolve(), env


# ---------------------------------------------------------------- narzędzia


def check_claude(repo: Path, env: dict, res: Results) -> None:
    probe = repo / ".agents/skills/zz-s8-probe"            # S8: skill tylko w .agents/skills
    probe.mkdir(parents=True, exist_ok=True)
    (probe / "SKILL.md").write_text("---\nname: zz-s8-probe\ndescription: S8 probe.\n---\nS8.\n", "utf-8")
    cap = Capture()
    try:
        cfg = Path(env["HOME"]) / ".claude"
        e = {**env, "ANTHROPIC_BASE_URL": cap.url, "ANTHROPIC_API_KEY": "sk-ant-conformance",
             "CLAUDE_CONFIG_DIR": str(cfg), "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        r = run(["claude", "-p", "hi", "--output-format", "stream-json", "--verbose", "--max-turns", "1"], repo, e)
    finally:
        cap.close()
    init = None
    for line in r.stdout.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "system" and d.get("subtype") == "init":
            init = d
            break
    if init is None:
        res.check("claude", "zdarzenie init", False, (r.stderr or r.stdout)[-300:])
        return
    agents, skills, slash = init.get("agents") or [], init.get("skills") or [], init.get("slash_commands") or []
    res.check("claude", f"agent {AGENT}", AGENT in agents, f"agenci: {agents}")
    res.check("claude", "skille ck-harness, ck-greeting", {"ck-harness", "ck-greeting"} <= set(skills), f"{skills}")
    res.check("claude", "komendy /ck, /ck:help, /ck:hello", {"ck", "ck:help", "ck:hello"} <= set(slash), f"{slash}")
    # Czerwone = Claude Code zaczął czytać .agents/skills: kopia skilli w .claude/skills jest wtedy zbędna
    # (i dubluje skille). Zielone = kopia potrzebna (S8, sprawdzone 2026-12-18 na 2.1.352).
    res.check("claude", "S8: .agents/skills nieczytane", "zz-s8-probe" not in skills, f"{skills}")
    res.check("claude", "hooki ck guard w ustawieniach", "ck guard" in
              (repo / ".claude/settings.local.json").read_text("utf-8"))


def check_codex(repo: Path, env: dict, res: Results) -> None:
    chome = Path(env["HOME"]) / ".codex"
    chome.mkdir(exist_ok=True)
    (chome / "config.toml").write_text(f'[projects."{repo.as_posix()}"]\ntrust_level = "trusted"\n', "utf-8")
    e = {**env, "CODEX_HOME": str(chome), "OPENAI_API_KEY": "sk-conformance"}
    r = run(["codex", "debug", "prompt-input", "hi"], repo, e)
    if r.returncode != 0:
        res.check("codex", "debug prompt-input", False, (r.stderr or r.stdout)[-300:])
        return
    out = r.stdout
    res.check("codex", f"agent {AGENT}", AGENT in out)
    res.check("codex", "skille ck-harness, ck-greeting", "ck-harness" in out and "ck-greeting" in out)
    res.check("codex", "komendy $ck, $ck:help, $ck:hello", "ck:help" in out and "ck:hello" in out)


def _gemini(repo: Path, env: dict) -> str:
    cap = Capture()
    try:
        e = {**env, "GEMINI_API_KEY": "conformance", "GOOGLE_GEMINI_BASE_URL": cap.url}
        run(["gemini", "-p", "hi"], repo, e)
    finally:
        cap.close()
    return cap.text()


def check_gemini(repo: Path, env: dict, res: Results) -> None:
    gdir = Path(env["HOME"]) / ".gemini"
    gdir.mkdir(exist_ok=True)
    (gdir / "trustedFolders.json").write_text(json.dumps({str(repo): "TRUST_FOLDER"}), "utf-8")
    (gdir / "settings.json").write_text(json.dumps({"security": {"auth": {"selectedType": "gemini-api-key"}}}), "utf-8")
    before = _gemini(repo, env)
    if not before:
        res.check("gemini", "żądanie do API", False, "gemini niczego nie wysłał")
        return
    res.check("gemini", "skille ck-harness, ck-greeting", "ck-harness" in before and "ck-greeting" in before)
    res.check("gemini", f"bez zgody: brak {AGENT}", AGENT not in before)
    ck = [sys.executable, "-m", "ck", "info", "--json"]
    pending = json.loads(run(ck, repo, env).stdout or "{}").get("geminiAgentsPending")
    res.check("gemini", "ck info: agenci czekają na zgodę", pending == AGENTS, f"{pending}")
    agent = (repo / ".gemini/agents" / f"{AGENT}.md").read_text("utf-8")
    ack = gdir / "acknowledgments" / "agents.json"
    ack.parent.mkdir(exist_ok=True)
    ack.write_text(json.dumps({str(repo): {AGENT: hashlib.sha256(agent.encode("utf-8")).hexdigest()}}), "utf-8")
    pending = json.loads(run(ck, repo, env).stdout or "{}").get("geminiAgentsPending")
    res.check("gemini", "ck info: po zgodzie ta sama suma", pending == AGENTS[1:], f"{pending}")
    after = _gemini(repo, env)
    res.check("gemini", f"ze zgodą: agent {AGENT}", AGENT in after)


CHECKS = {"claude": check_claude, "codex": check_codex, "gemini": check_gemini}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--only", default="claude,codex,gemini")
    ap.add_argument("--require", action="store_true", help="brak CLI to błąd, nie pominięcie")
    args = ap.parse_args(argv)
    tools = [t for t in args.only.split(",") if t]
    res = Results()
    present = []
    for t in tools:
        if shutil.which(t):
            present.append(t)
        elif args.require:
            res.check(t, "CLI w PATH", False, "brak")
        else:
            res.skip(t, "brak CLI w PATH")
    res.skip("copilot", "wymaga tokenu z Copilotem; sprawdzany ręcznie")
    if present:
        with tempfile.TemporaryDirectory(prefix="ck-conformance-") as tmp:
            repo, env = setup(Path(tmp), ["claude", "codex", "gemini", "copilot"])
            for t in present:
                try:
                    CHECKS[t](repo, env, res)
                except subprocess.TimeoutExpired:
                    res.check(t, "czas", False, "CLI nie skończyło w czasie")
    print(res.render())
    return 1 if res.failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
