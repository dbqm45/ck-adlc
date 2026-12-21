"""module-gates: weryfikatory przy zakończeniu tury (plan działania 2.1, ADR-0009).

Wejście (JSON na stdin, od `ck hook stop`): `root`, `settings` (ustawienia `gates.*` po scaleniu warstw),
`commands` (komendy wykryte jak w `ck init --facts`), `attempt`, `max_attempts`.
Wyjście: `{}`, `{"block": true, "reason": …}` albo `{"escalate": true, "reason": …}`.

Kolejne blokady i eskalację po limicie rund liczy `ck hook` (`hooks.maxAttempts`).

- Co sprawdzać: zmiany w drzewie roboczym i commity spoza bazy. Baza to gałąź śledzona, a bez niej gałąź
  domyślna (`origin/HEAD`, `main`, `master`). Bez żadnej z nich każdy nowy HEAD jest sprawdzany raz.
- Wynik zielony jest zapamiętany dla stanu repo i listy weryfikatorów.
- Czerwony wynik: ta sama komenda na bazie (tymczasowy `git worktree`). Ten sam wynik także tam (po
  pominięciu liczb, czasów i ścieżek) to błąd zastany: idzie raz do człowieka zamiast blokować każdą turę.
  Inny wynik albo brak porównania blokuje.
- Problem środowiska (brak narzędzia, brak modułu uruchamiającego, przekroczony czas) idzie od razu do
  człowieka: kolejne rundy poprawek go nie rozwiążą.
- Sprawa przekazana człowiekowi nie wraca, dopóki się nie zmieni (`.git/ck-adlc/gates/ack.json`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ORDER = ("lint", "typecheck", "test", "build")
BUDGET = 530                 # sekundy na weryfikatory i porównanie z bazą; hook ma 560 s
TAIL_LINES, TAIL_CHARS = 40, 2500
NOT_FOUND = {127, 9009}      # powłoka POSIX i cmd.exe: komenda nie istnieje
SHELL_MISSING = re.compile(r"command not found|is not recognized as an internal or external command"
                           r"|^(/bin/)?(ba|z|da)?sh(: line \d+)?: (\d+: )?\S+: not found", re.M | re.I)
MISSING_SCRIPT = re.compile(r"npm (ERR!|error) Missing script|Missing script: |error Command \"\S+\" not found"
                            r"|ERR_PNPM_NO_SCRIPT|No rule to make target|Could not read package\.json"
                            r"|ENOENT[^\n]*package\.json", re.I)
WRAPPERS = {"npx", "pnpm", "yarn", "bunx", "bun", "uv", "poetry", "pipenv", "run", "exec", "python", "python3", "py",
            "-m", "dlx", "--"}
DEP_DIRS = ("node_modules", ".venv", "venv")   # zależności poza gitem: worktree bazy dostaje do nich dowiązanie
EXIT = ("Napraw przyczynę i zakończ turę ponownie. Gdy test sprawdza zachowanie, które zadanie każe zmienić, "
        "zaktualizuj jego oczekiwania do nowego zachowania. Nie usuwaj i nie wyłączaj testów, nie poluzowuj "
        "asercji i nie zmieniaj komend ani konfiguracji weryfikatorów. Jeśli błąd nie wynika z twojej zmiany, "
        "zakończ turę raportem dla człowieka.")


def git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def base_ref(root: Path) -> tuple[str, str]:
    """(commit bazy, skąd): `upstream`, `default` (gałąź domyślna) albo `head` (brak bazy, baza = HEAD)."""
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    up = (git(root, "merge-base", "HEAD", "@{upstream}") or "").strip()
    if up:
        return up, "upstream"
    current = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    origin = (git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    for ref in dict.fromkeys(r for r in (origin, "origin/main", "origin/master", "main", "master") if r):
        if ref == current:                        # lokalna gałąź główna, na której stoimy, nie jest bazą
            continue
        mb = (git(root, "merge-base", "HEAD", ref) or "").strip()
        if mb:
            return mb, "default"
    return head, "head"


def fingerprint(root: Path, todo: list, base: tuple[str, str]) -> str | None:
    """Stan do sprawdzenia albo None, gdy nie ma czego sprawdzać: czyste drzewo i HEAD na bazie."""
    status = git(root, "status", "--porcelain=v1", "--untracked-files=all")
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    if status is None:
        return "bez-gita"
    if not status.strip() and base[1] != "head" and base[0] == head:
        return None
    h = hashlib.sha256()
    h.update(json.dumps(todo).encode())                 # inne weryfikatory: wynik zielony nie obowiązuje
    h.update(head.encode())
    h.update(status.encode())
    h.update((git(root, "diff", "HEAD", "--binary") or "").encode())
    for line in status.splitlines():
        if line.startswith("?? "):
            p = root / line[3:].strip('"')
            try:
                if p.is_file() and p.stat().st_size < 2_000_000:
                    h.update(p.read_bytes())
            except OSError:
                pass
    return h.hexdigest()


# ---------------------------------------------------------------- stan w .git/ck-adlc/gates


def state_path(root: Path, name: str) -> Path | None:
    rel = (git(root, "rev-parse", "--git-path", f"ck-adlc/gates/{name}") or "").strip()
    return (root / rel) if rel else None


def load(root: Path, name: str) -> dict:
    p = state_path(root, name)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p else {}
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(root: Path, name: str, data: dict) -> None:
    p = state_path(root, name)
    if not p:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(json.dumps(data).encode("utf-8"))
    except OSError:
        pass


def escalate_once(root: Path, kind: str, key_parts: list[str], reason: str) -> dict:
    key = hashlib.sha256("\n".join(sorted(key_parts)).encode()).hexdigest()
    ack = load(root, "ack.json")
    if ack.get(kind) == key:
        return {}
    ack[kind] = key
    save(root, "ack.json", ack)
    return {"escalate": True, "reason": reason}


# ---------------------------------------------------------------- uruchamianie


def tail(text: str) -> str:
    lines = text.strip().splitlines()[-TAIL_LINES:]
    return "\n".join(lines)[-TAIL_CHARS:]


def runner(cmd: str) -> str | None:
    """Narzędzie, które komenda uruchamia (`pytest` w `uv run pytest`, `jest` w `npx jest`)."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = cmd.split()
    for w in words:
        if "=" in w and not w.startswith("-"):
            continue
        name = Path(w).name.lower()
        if name in WRAPPERS or name.startswith("-"):
            continue
        return re.sub(r"\.(exe|cmd|bat)$", "", name)
    return None


def env_problem(cmd: str, code: int, out: str) -> bool:
    """Weryfikator nie ruszył z powodu środowiska, a nie błędu w kodzie."""
    if code in NOT_FOUND or SHELL_MISSING.search(out) or MISSING_SCRIPT.search(out):
        return True
    tool = runner(cmd)
    if not tool:
        return False
    t = re.escape(tool)
    return bool(re.search(rf"No module named ['\"]?{t}\b|Cannot find module ['\"][^'\"]*\b{t}\b"
                          rf"|ModuleNotFoundError: No module named ['\"]{t}['\"]", out))


def run(cmd: str, cwd: Path, timeout: float) -> tuple[str, str]:
    """("ok" | "red" | "env" | "timeout", wyjście)."""
    if timeout < 5:
        return "timeout", ""
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", ""
    except OSError as e:
        return "env", str(e)
    out = tail((r.stdout + b"\n" + r.stderr).decode("utf-8", "replace"))
    if r.returncode == 0:
        return "ok", out
    return ("env" if env_problem(cmd, r.returncode, out) else "red"), f"kodem {r.returncode}\n{out}"


def signature(out: str, root: Path) -> str:
    """Wynik bez tego, co zmienia się między uruchomieniami: ścieżki katalogu, liczby, czasy, adresy."""
    text = out.replace(str(root), "<repo>")
    text = re.sub(r"\S*ck-gates-base-\w+/wt", "<repo>", text)
    text = re.sub(r"0x[0-9a-fA-F]+|\d+(\.\d+)?", "N", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def baseline(root: Path, base: str, kind: str, cmd: str, deadline: float) -> tuple[str, str]:
    """Wynik komendy na commicie bazy: ("red", podpis wyniku), ("ok", "") albo ("unknown", "")."""
    cache = load(root, "baseline.json")
    key = f"{base}|{cmd}"
    if isinstance(cache.get(key), list):
        return cache[key][0], cache[key][1]
    tmp = Path(tempfile.mkdtemp(prefix="ck-gates-base-"))
    wt = tmp / "wt"
    state, out = "unknown", ""
    try:
        if git(root, "worktree", "add", "--detach", "--quiet", str(wt), base) is None:
            return "unknown", ""
        for d in DEP_DIRS:
            if (root / d).is_dir() and not (wt / d).exists():
                try:
                    (wt / d).symlink_to(root / d, target_is_directory=True)
                except OSError:
                    pass
        state, out = run(cmd, wt, deadline - time.monotonic())
        out = signature(out.replace(str(wt), str(root)), root)
    finally:
        git(root, "worktree", "remove", "--force", str(wt))
        shutil.rmtree(tmp, ignore_errors=True)
        git(root, "worktree", "prune")
    if state not in ("ok", "red"):
        return "unknown", ""
    cache = {k: v for k, v in load(root, "baseline.json").items() if k.startswith(base)}   # tylko bieżąca baza
    cache[key] = [state, out if state == "red" else ""]
    save(root, "baseline.json", cache)
    return state, (out if state == "red" else "")


CACHE_PART = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.tox|node_modules|coverage"
                        r"|\.coverage|htmlcov)(/|$)|\.py[co]$")


def own_changes(root: Path) -> bool:
    """Zmiany względem HEAD poza plikami, które zostawiają same weryfikatory (__pycache__, .pytest_cache…)."""
    if (git(root, "diff", "HEAD", "--name-only") or "").strip():
        return True
    untracked = (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
    return any(u and not CACHE_PART.search(u) for u in untracked)


def verifiers(data: dict) -> list[tuple[str, str]]:
    settings = data.get("settings") or {}
    kinds = settings.get("verify.kinds") or ["lint", "typecheck", "test"]
    own = settings.get("verify.commands") or {}
    found = data.get("commands") or {}
    out = []
    for kind in ORDER:
        if kind not in kinds:
            continue
        cmd = own.get(kind) if isinstance(own.get(kind), str) else (found.get(kind) or {}).get("command")
        if cmd and cmd.strip():
            out.append((kind, cmd.strip()))
    return out


# ---------------------------------------------------------------- koniec tury

DOCS_ONLY = re.compile(r"\.(md|markdown|rst|txt|adoc|png|jpe?g|gif|svg|webp)$|(^|/)(docs?|LICENSE[^/]*|CHANGELOG[^/]*)(/|$)",
                       re.I)


def changed_files(root: Path, base: str) -> list[str]:
    """Pliki zmiany względem bazy razem z nieśledzonymi, bez plików zostawianych przez weryfikatory."""
    names = (git(root, "-c", "core.quotePath=false", "diff", "--name-only", base) or "").splitlines()
    names += (git(root, "-c", "core.quotePath=false", "ls-files", "--others", "--exclude-standard") or "").splitlines()
    return sorted({n for n in names if n and not CACHE_PART.search(n)})


def turn_list(root: Path, todo: list[tuple[str, str]], settings: dict, base: str) -> list[tuple[str, str]]:
    """Weryfikatory na koniec tury bez nowego commita: komenda z `verify.quick`, a bez niej pełna; dla zmiany
    samej dokumentacji nic."""
    files = changed_files(root, base)
    if files and all(DOCS_ONLY.search(f) for f in files):
        return []
    quick = settings.get("verify.quick") or {}
    return [(kind, quick[kind].strip() if isinstance(quick.get(kind), str) and quick[kind].strip() else cmd)
            for kind, cmd in todo]


# ---------------------------------------------------------------- decyzja


def decide(root: Path, todo: list[tuple[str, str]], base: tuple[str, str]) -> tuple[dict, bool]:
    """(odpowiedź, czy zielono)."""
    deadline = time.monotonic() + BUDGET
    red, env, flaky = [], [], []
    for kind, cmd in todo:
        state, out = run(cmd, root, deadline - time.monotonic())
        if state == "red" and kind == "test":
            # drugie uruchomienie: zielone oznacza test niestabilny, a nie błąd zmiany
            again, _ = run(cmd, root, deadline - time.monotonic())
            if again == "ok":
                flaky.append((kind, cmd, out))
                log_flaky(root, cmd, out)
                continue
        if state == "red":
            red.append((kind, cmd, out))
        elif state == "env":
            env.append(f"{kind}: `{cmd}` zakończył się {out[:300]}" if out.startswith("kodem")
                       else f"{kind}: `{cmd}` nie ruszył ({out[:200]})")
        elif state == "timeout":
            env.append(f"{kind}: `{cmd}` nie zmieścił się w czasie (weryfikatory mają razem {BUDGET} s; ustaw "
                       "szybszą komendę w gates.verify.commands albo gates.verify.quick)")
    # Błąd zastany to tylko ten sam wynik co na bazie. Inny wynik (np. nowy czerwony test obok starego) albo
    # brak porównania blokuje jak zwykły czerwony wynik.
    new, old = [], []
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    comparable = base[0] != head or own_changes(root)      # baza = sprawdzany stan: porównanie nic nie da
    for kind, cmd, out in red:
        state, sig = baseline(root, base[0], kind, cmd, deadline) if comparable else ("unknown", "")
        same = state == "red" and sig == signature(out, root)
        (old if same else new).append((kind, cmd, out))
    notes = []
    if old:
        notes.append("Czerwone także na bazie (błąd zastany, nie z tej zmiany): "
                     + ", ".join(f"{k} `{c}`" for k, c, _ in old) + ".")
    if env:
        notes.append("Nie ruszyły z powodu środowiska: " + "; ".join(env) + ".")
    if flaky:
        notes.append("Niestabilne (czerwone, a przy drugim uruchomieniu zielone): "
                     + "; ".join(f"{k} `{c}`: {first_failure(o)}" for k, c, o in flaky) + ".")
    if new:
        body = "\n\n".join(f"{k}: `{c}` zakończył się {o}" for k, c, o in new)
        return {"block": True, "reason": "weryfikatory nie przechodzą.\n" + body + "\n\n"
                + "".join(n + "\n" for n in notes) + EXIT}, False
    if env:
        return escalate_once(root, "env", [e.split("`")[1] for e in env] + [base[0]],
                             "weryfikator nie uruchomił się; to sprawa środowiska, nie twojej zmiany. "
                             + " ".join(notes)), False
    if old:
        return escalate_once(root, "baseline", [f"{k}|{c}" for k, c, _ in old] + [base[0]],
                             f"weryfikatory czerwone także na bazie ({base[0][:10]}), więc ich wynik nie mówi nic "
                             "o tej zmianie. Nie naprawiaj błędu zastanego w tym zadaniu. " + " ".join(notes)), False
    if flaky:
        return escalate_once(root, "flaky", [f"{c}|{signature(o, root)}" for _, c, o in flaky],
                             "test niestabilny: nie blokuje, ale człowiek powinien o nim wiedzieć. Nie naprawiaj go "
                             "w tym zadaniu; wspomnij o nim w raporcie. " + " ".join(notes)), True
    return {}, True


def first_failure(out: str) -> str:
    lines = [ln for ln in out.splitlines()[1:] if re.search(r"FAIL|Error|assert|failed", ln)]
    return (lines[0] if lines else out.splitlines()[-1] if out else "")[:200]


def log_flaky(root: Path, cmd: str, out: str) -> None:
    p = state_path(root, "flaky.jsonl")
    if not p:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "command": cmd, "failure": first_failure(out)},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass


def main() -> int:
    data = json.load(sys.stdin)
    root = Path(data["root"])
    settings = data.get("settings") or {}
    full = verifiers(data)
    if not full:
        return 0                                  # nic do uruchomienia: ck info mówi, że bramka nie ma komend
    base = base_ref(root)
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    # Nowy commit (spoza bazy, jeszcze nie sprawdzony pełnym zestawem) dostaje pełne komendy. Koniec tury bez
    # nowego commita: `verify.when` = turn — szybki zestaw; commit — nic.
    commit = head != base[0] or base[1] == "head"
    done = load(root, "full.json")
    pending = commit and done.get("head") != head
    if not pending and done.get("state") and done.get("state") == fingerprint(root, [], base):
        return 0                                  # ten sam stan przeszedł już pełny zestaw
    if pending:
        todo = full
    elif settings.get("verify.when", "turn") == "turn":
        todo = turn_list(root, full, settings, base[0])
    else:
        return 0
    if not todo:
        return 0
    fp = fingerprint(root, todo, base)
    if fp is None and not pending or fp is not None and load(root, "green.json").get("fingerprint") == fp:
        return 0
    res, green = decide(root, todo, base)
    if res:
        print(json.dumps(res, ensure_ascii=False))
    if green or not res.get("block"):
        # zielono albo sprawa u człowieka: ten stan nie wymaga kolejnego uruchomienia; stan po weryfikatorach,
        # bo same testy mogą zostawić pliki (np. __pycache__ bez .gitignore)
        save(root, "green.json", {"fingerprint": fingerprint(root, todo, base) or fp, "t": int(time.time()),
                                  "green": green})
        if pending:
            save(root, "full.json", {"head": head, "state": fingerprint(root, [], base), "t": int(time.time())})
    return 0


if __name__ == "__main__":
    sys.exit(main())
