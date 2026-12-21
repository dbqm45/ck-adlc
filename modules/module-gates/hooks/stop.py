"""module-gates: weryfikatory przy zakończeniu tury (plan działania 2.1, ADR-0009).

Wejście (JSON na stdin, od `ck hook stop`): `root`, `settings` (ustawienia `gates.*` po scaleniu warstw),
`commands` (komendy wykryte jak w `ck init --facts`), `attempt`, `max_attempts`.
Wyjście: `{}` albo `{"block": true, "reason": …}`; `"escalate": true`, gdy weryfikator nie może ruszyć.

Kolejne blokady i eskalację po limicie rund liczy `ck hook` (`hooks.maxAttempts`).

Weryfikatory działają tylko, gdy jest co sprawdzać: zmiany w drzewie roboczym albo commity, których nie ma
na gałęzi śledzonej. Wynik zielony jest zapamiętany dla stanu repo, więc kolejne zakończenie bez zmian
nie uruchamia testów drugi raz.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ORDER = ("lint", "typecheck", "test", "build")
BUDGET = 530                 # sekundy na wszystkie weryfikatory; hook ma 560 s
TAIL_LINES, TAIL_CHARS = 40, 2500
NOT_FOUND = {127, 9009}      # powłoka POSIX i cmd.exe: komenda nie istnieje
EXIT = ("Napraw przyczynę i zakończ turę ponownie. Nie usuwaj, nie wyłączaj i nie osłabiaj testów ani "
        "weryfikatorów. Jeśli błąd nie wynika z twojej zmiany, zakończ turę raportem dla człowieka.")


def git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def fingerprint(root: Path, todo: list) -> str | None:
    """Stan do sprawdzenia albo None, gdy nie ma zmian: czyste drzewo i brak commitów spoza gałęzi śledzonej."""
    status = git(root, "status", "--porcelain=v1", "--untracked-files=all")
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    if status is None:
        return "bez-gita"
    if not status.strip():
        upstream = git(root, "rev-parse", "--verify", "--quiet", "@{upstream}")
        if upstream is None or upstream.strip() == head:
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


def state_file(root: Path) -> Path | None:
    rel = (git(root, "rev-parse", "--git-path", "ck-adlc/gates/green.json") or "").strip()
    return (root / rel) if rel else None


def tail(text: str) -> str:
    lines = text.strip().splitlines()[-TAIL_LINES:]
    out = "\n".join(lines)
    return out[-TAIL_CHARS:]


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


def main() -> int:
    data = json.load(sys.stdin)
    root = Path(data["root"])
    todo = verifiers(data)
    if not todo:
        return 0                                  # nic do uruchomienia: ck info mówi, że bramka nie ma komend
    fp = fingerprint(root, todo)
    if fp is None:
        return 0
    green = state_file(root)
    try:
        if green and json.loads(green.read_text(encoding="utf-8")).get("fingerprint") == fp:
            return 0
    except (OSError, ValueError):
        pass
    deadline = time.monotonic() + BUDGET
    failed, missing = [], []
    for kind, cmd in todo:
        left = deadline - time.monotonic()
        if left < 5:
            failed.append(f"{kind}: `{cmd}` nie zdążył (budżet {BUDGET} s na weryfikatory)")
            continue
        try:
            r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, timeout=left)
        except subprocess.TimeoutExpired:
            failed.append(f"{kind}: `{cmd}` przekroczył czas")
            continue
        except OSError as e:
            missing.append(f"{kind}: `{cmd}` ({e})")
            continue
        if r.returncode == 0:
            continue
        out = tail((r.stdout + b"\n" + r.stderr).decode("utf-8", "replace"))
        if r.returncode in NOT_FOUND:
            missing.append(f"{kind}: `{cmd}` (kod {r.returncode}): {out[-300:]}")
        else:
            failed.append(f"{kind}: `{cmd}` zakończył się kodem {r.returncode}\n{out}")
    if missing:
        print(json.dumps({"escalate": True, "reason": "weryfikator nie uruchomił się, to sprawa środowiska, nie "
                          "twojej zmiany: " + "; ".join(missing)}, ensure_ascii=False))
        return 0
    if failed:
        print(json.dumps({"block": True, "reason": "weryfikatory nie przechodzą.\n" + "\n\n".join(failed)
                          + "\n\n" + EXIT}, ensure_ascii=False))
        return 0
    if green:
        # stan po weryfikatorach: same testy mogą zostawić pliki (np. __pycache__ bez .gitignore)
        after = fingerprint(root, todo) or fp
        try:
            green.parent.mkdir(parents=True, exist_ok=True)
            green.write_bytes(json.dumps({"fingerprint": after, "t": int(time.time())}).encode("utf-8"))
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
