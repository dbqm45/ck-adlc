"""Conformance test with the real tools (no API keys and no model).

Creates a test repo, installs the harness with the Claude, Codex and Gemini adapters and a module with a skill,
a command and an agent, and then checks what each CLI really loads:

- Claude Code: the `init` event from `claude -p --output-format stream-json` (agents, skills, commands);
  the API request goes to a local server that only records it.
- Codex: `codex debug prompt-input` (what the model would see: agents, skills, `$ck:*` commands).
- Gemini CLI: a request captured by a local server (`GOOGLE_GEMINI_BASE_URL`); a project agent is loaded only after
  the human's consent, so the test checks both sides: without consent it is absent, with consent it is present,
  and `ck info` computes the same checksum as Gemini.
- Copilot CLI: skipped, because without a valid token with Copilot it loads nothing.

    python scripts/conformance.py [--only claude,codex,gemini] [--require]

A CLI missing from PATH is skipped (with `--require`: an error). Exit code 1 when any check failed.
Run every night in CI (`.github/workflows/conformance.yml`), so that a format change in a tool shows up at once.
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
    "skills/ck-greeting/SKILL.md": "---\nname: ck-greeting\ndescription: Use when the user asks for a greeting "
                                   "from ck-adlc.\n---\n\nGreet the user in one sentence.\n",
    "commands/hello.md": "---\ndescription: \"ck-adlc: greeting\"\n---\nGreeting for: {{args}}\n",
    "agents/hello-reviewer.md": "---\nname: hello-reviewer\ndescription: Use when the agents of ck-adlc modules "
                                "need checking.\ntier: fast\nreason: read-only\nskills: [ck-greeting]\ncapabilities: [read]\n"
                                "invocation: explicit\n---\n\nRead the repo and write a short report.\n",
    "agents/hello-runner.md": "---\nname: hello-runner\ndescription: Use when the core guards need checking in an agent "
                              "with a shell.\ntier: fast\nreason: guard test in an agent\ncapabilities: [read, shell]\ninvocation: explicit\n---\n\n"
                              "Run the command the user asks for and return the result.\n",
}


class Results:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def check(self, tool: str, what: str, ok: bool, detail: str = "") -> None:
        self.rows.append((tool, what, "✓" if ok else f"✗ {detail}".rstrip()))

    def skip(self, tool: str, why: str) -> None:
        self.rows.append((tool, "(skipped)", why))

    @property
    def failed(self) -> bool:
        return any(r[2].startswith("✗") for r in self.rows)

    def render(self) -> str:
        w = max(len(r[1]) for r in self.rows) if self.rows else 0
        return "\n".join(f"{t:<8} {what:<{w}}  {res}" for t, what, res in self.rows)


# ---------------------------------------------------------------- capturing API requests


class Capture:
    """HTTP server on 127.0.0.1 that records the request bodies and answers with error 400: the CLI ends, and we have
    exactly what it would send to the model (system prompt, tools, agents)."""

    def __init__(self) -> None:
        self.bodies: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - name from http.server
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


# ---------------------------------------------------------------- preparation


def run(cmd: list[str], cwd: Path, env: dict, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def setup(base: Path, adapters: list[str], module: dict | None = None,
          name: str = "module-hello", settings: dict | None = None) -> tuple[Path, dict]:
    """`settings`: project settings before the module is added (key → JSON value), e.g. the skill list budget turned
    off in measurement P1, which exceeds it on purpose."""
    home = base / "home"
    repo = base / "repo"
    tmp = base / "tmp"                 # separate TMPDIR: guard allows writes in the system's temporary directory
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
            raise SystemExit(f"ck {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}")
    return repo.resolve(), env


# ---------------------------------------------------------------- tools


def check_claude(repo: Path, env: dict, res: Results) -> None:
    probe = repo / ".agents/skills/zz-s8-probe"            # S8: a skill only in .agents/skills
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
        res.check("claude", "init event", False, (r.stderr or r.stdout)[-300:])
        return
    agents, skills, slash = init.get("agents") or [], init.get("skills") or [], init.get("slash_commands") or []
    res.check("claude", f"agent {AGENT}", AGENT in agents, f"agents: {agents}")
    res.check("claude", "skills ck-harness, ck-greeting", {"ck-harness", "ck-greeting"} <= set(skills), f"{skills}")
    res.check("claude", "commands /ck, /ck:help, /ck:hello", {"ck", "ck:help", "ck:hello"} <= set(slash), f"{slash}")
    # Red = Claude Code started reading .agents/skills: the copy of the skills in .claude/skills is then redundant
    # (and duplicates the skills). Green = the copy is needed (S8, checked 2026-12-18 on 2.1.352).
    res.check("claude", "S8: .agents/skills not read", "zz-s8-probe" not in skills, f"{skills}")
    res.check("claude", "ck guard hooks in the settings", "ck guard" in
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
    res.check("codex", "skills ck-harness, ck-greeting", "ck-harness" in out and "ck-greeting" in out)
    res.check("codex", "commands $ck, $ck:help, $ck:hello", "ck:help" in out and "ck:hello" in out)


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
        res.check("gemini", "API request", False, "gemini sent nothing")
        return
    res.check("gemini", "skills ck-harness, ck-greeting", "ck-harness" in before and "ck-greeting" in before)
    res.check("gemini", f"without consent: no {AGENT}", AGENT not in before)
    ck = [sys.executable, "-m", "ck", "info", "--json"]
    pending = json.loads(run(ck, repo, env).stdout or "{}").get("geminiAgentsPending")
    res.check("gemini", "ck info: agents wait for consent", pending == AGENTS, f"{pending}")
    agent = (repo / ".gemini/agents" / f"{AGENT}.md").read_text("utf-8")
    ack = gdir / "acknowledgments" / "agents.json"
    ack.parent.mkdir(exist_ok=True)
    ack.write_text(json.dumps({str(repo): {AGENT: hashlib.sha256(agent.encode("utf-8")).hexdigest()}}), "utf-8")
    pending = json.loads(run(ck, repo, env).stdout or "{}").get("geminiAgentsPending")
    res.check("gemini", "ck info: same checksum after consent", pending == AGENTS[1:], f"{pending}")
    after = _gemini(repo, env)
    res.check("gemini", f"with consent: agent {AGENT}", AGENT in after)


CHECKS = {"claude": check_claude, "codex": check_codex, "gemini": check_gemini}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--only", default="claude,codex,gemini")
    ap.add_argument("--require", action="store_true", help="a missing CLI is an error, not skipped")
    args = ap.parse_args(argv)
    tools = [t for t in args.only.split(",") if t]
    res = Results()
    present = []
    for t in tools:
        if shutil.which(t):
            present.append(t)
        elif args.require:
            res.check(t, "CLI in PATH", False, "missing")
        else:
            res.skip(t, "CLI not in PATH")
    res.skip("copilot", "needs a token with Copilot; checked by hand")
    if present:
        with tempfile.TemporaryDirectory(prefix="ck-conformance-") as tmp:
            repo, env = setup(Path(tmp), ["claude", "codex", "gemini", "copilot"])
            for t in present:
                try:
                    CHECKS[t](repo, env, res)
                except subprocess.TimeoutExpired:
                    res.check(t, "time", False, "the CLI did not finish in time")
    print(res.render())
    return 1 if res.failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
