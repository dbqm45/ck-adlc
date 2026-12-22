"""`ck hook <event>`: uruchamia hooki modułów (ADR-0011) i tłumaczy wynik na format narzędzia.

Narzędzie woła jeden wpis na zdarzenie (`ck hook stop --host codex`). `ck hook`:

1. czyta wejście narzędzia i robi z niego wejście neutralne (`event`, `session_id`, `cwd`, `root`, `tool`,
   `paths`, `contents`, `command`, `last_message`, `attempt`, `transcript`);
2. bierze listę hooków z manifestu instalacji (`.ck-adlc/manifest.json`, klucz `hooks`) w kolejności modułów
   i sprawdza sumę każdego skryptu; skrypt zmieniony po instalacji to blokada;
3. uruchamia skrypty po kolei tym samym interpreterem; pierwsza blokada wygrywa; skrypt dostaje też
   `settings` (ustawienia swojego modułu po scaleniu warstw), a przy `stop` `commands` (komendy projektu
   wykryte jak w `ck init --facts`);
4. odpowiada: `stop` przez JSON `{"decision": "block", "reason": …}` (jedyna forma, która blokuje w Claude,
   Codex, Gemini i Copilot), `pre-tool` przez kod 2 i powód na stderr (jak `ck guard`).

Limit rund: narzędzia podają tylko `stop_hook_active`, więc kolejne blokady liczy `ck` w pliku stanu w katalogu
gita (`ck-adlc/hooks/<sesja>.json`). Po `hooks.maxAttempts` blokadach ostatnia blokada każe zakończyć turę
raportem dla człowieka, a następne zakończenie przechodzi. Codex i Gemini nie mają własnego limitu.

Błąd skryptu albo `ck hook` blokuje (jak guard). Wyjątek: przy `stop` w ponownej próbie błąd przepuszcza,
żeby uszkodzony hook nie zapętlił sesji.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

EVENTS = ("pre-tool", "stop")
KINDS = ("shell", "write", "read")
MANIFEST = ".ck-adlc/manifest.json"
DEFAULT_ATTEMPTS = 2
ENV_KEEP = {"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP",
            "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "PYTHONPATH", "PYTHONIOENCODING", "APPDATA",
            "LOCALAPPDATA"}
SESSION_RE = re.compile(r"[^A-Za-z0-9_.-]")

# Zdarzenia i dopasowania narzędzi dla każdego adaptera (docs/adapters.md, „Hooki zakończenia tury”).
STOP_EVENT = {"claude": "Stop", "codex": "Stop", "gemini": "AfterAgent", "copilot": "agentStop"}
PRE_EVENT = {"claude": "PreToolUse", "codex": "PreToolUse", "gemini": "BeforeTool", "copilot": "preToolUse"}
MATCHERS = {
    "claude": {"shell": "Bash", "write": "Write|Edit|MultiEdit|NotebookEdit", "read": "Read|Grep|Glob"},
    "codex": {"shell": "Bash", "write": "apply_patch|Edit|Write"},
    "gemini": {"shell": "run_shell_command", "write": "write_file|replace",
               "read": "read_file|read_many_files|grep_search|search_file_content|glob"},
    "copilot": {"shell": "bash|powershell", "write": "create|edit|apply_patch|str_replace_editor",
                "read": "view|grep|glob"},
}
MS = {"gemini": 1000}                  # Gemini liczy limit czasu hooka w milisekundach


def matcher(adapter: str, kinds: set[str]) -> str | None:
    parts = [MATCHERS[adapter][k] for k in KINDS if k in kinds and k in MATCHERS[adapter]]
    if not parts:
        return None
    joined = "|".join(parts)
    return f"^({joined})$" if adapter == "gemini" else joined


def missing_kinds(adapter: str, kinds: set[str]) -> list[str]:
    """Rodzaje narzędzi, których adapter nie umie dopasować (np. Codex czyta pliki przez powłokę)."""
    return [k for k in KINDS if k in kinds and k not in MATCHERS[adapter]]


def timeout(adapter: str, seconds: int) -> int:
    return seconds * MS.get(adapter, 1)


def command(event: str, adapter: str) -> str:
    return f"ck hook {event} --host {adapter}"


# ---------------------------------------------------------------- wejście


def neutral(event: str, data: dict, host: str) -> dict:
    """Wejście narzędzia → wejście neutralne dla skryptów modułów."""
    from ck import guard

    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    out = {"event": event, "host": host, "cwd": cwd,
           "session_id": str(data.get("session_id") or data.get("sessionId") or ""),
           "stop_active": bool(data.get("stop_hook_active") or data.get("stopHookActive"))}
    tr = data.get("transcript_path") or data.get("transcriptPath")
    out["transcript"] = tr if isinstance(tr, str) else ""      # zapis sesji, gdy narzędzie go podaje
    if event == "stop":
        msg = data.get("last_assistant_message") or data.get("prompt_response") or ""
        out["last_message"] = msg if isinstance(msg, str) else ""
    else:
        ev = guard.parse_event(data, host)
        out["tool"] = {"bash": "shell"}.get(ev.kind, ev.kind)
        out["tool_name"] = ev.tool
        out["command"] = ev.command
        # powłoka: pliki, do których polecenie pisze (jak widzi je guard); zapis: treść dla każdej ścieżki
        out["paths"] = guard.write_targets(ev.command) if ev.kind == "bash" else ev.paths
        out["contents"] = [[p, t] for p, t in ev.contents]
    return out


# ---------------------------------------------------------------- stan rund


def _state_path(root: Path, session: str) -> Path:
    from ck import repo

    name = SESSION_RE.sub("_", session)[:120] or "brak-sesji"
    return repo.git_path(root, "ck-adlc/hooks") / f"{name}.json"


def _load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(path: Path, state: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json.dumps(state).encode("utf-8"))
    except OSError:
        pass


LOG_MAX = 5 * 1024 * 1024


def _labels(trace: list) -> dict:
    """Etykiety z odpowiedzi modułów (np. ścieżka zadania z module-paths), scalone w kolejności."""
    out: dict = {}
    for t in trace:
        out.update(t.get("labels") or {})
    return out


def log_path(root: Path) -> Path:
    from ck import repo

    return repo.git_path(root, "ck-adlc/hooks") / "log.jsonl"


def _log(root: Path, record: dict) -> None:
    """Dziennik hooków: każde zakończenie tury, blokady przed narzędziem i zdarzenia modułów (telemetria lokalna,
    Etap 5, nic nie jest wysyłane); błąd zapisu niczego nie zmienia. Po 5 MB dziennik przechodzi do
    `log.1.jsonl` (jeden poprzedni zostaje)."""
    try:
        path = log_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > LOG_MAX:
            os.replace(path, path.with_name("log.1.jsonl"))
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), **record}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def max_attempts(root: Path) -> int:
    try:
        from ck import config

        return int(config.load(root).value("hooks.maxAttempts"))
    except Exception:            # noqa: BLE001 - uszkodzone ustawienia: najostrzejsza sensowna wartość
        return 1


# ---------------------------------------------------------------- uruchamianie


def entries(root: Path, event: str) -> list[dict]:
    try:
        data = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    hooks = data.get("hooks") if isinstance(data, dict) else None
    return [h for h in hooks or [] if isinstance(h, dict) and h.get("event") == event]


def module_settings(root: Path) -> dict[str, dict]:
    """Ustawienia modułów po scaleniu warstw: {moduł: {klucz bez przestrzeni: wartość}}."""
    from ck import config

    try:
        resolved = config.load(root)
    except Exception:            # noqa: BLE001 - uszkodzone ustawienia: moduł dostaje swoje wartości domyślne
        return {}
    out: dict[str, dict] = {}
    for key, entry in resolved.entries.items():
        spec = getattr(entry, "spec", None) or {}
        mod = spec.get("module") if isinstance(spec, dict) else None
        if mod:
            out.setdefault(mod, {})[key[len(config.module_prefix(mod)) + 1:]] = entry.value
    return out


def _env(entry: dict) -> dict:
    """Środowisko skryptu modułu: krótka lista zmiennych i `permissions.env` modułu. `"*"` to całe środowisko
    narzędzia (np. weryfikatory module-gates uruchamiają testy projektu, które potrzebują JAVA_HOME,
    VIRTUAL_ENV czy DATABASE_URL); audyt pokazuje to przy instalacji."""
    wanted = {k for k in entry.get("env") or [] if isinstance(k, str)}
    keep = ENV_KEEP | wanted
    env = {k: v for k, v in os.environ.items() if "*" in wanted or k in keep or k.startswith("CK_")}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_one(root: Path, entry: dict, payload: dict) -> dict:
    """Jeden skrypt modułu. Zwraca {"block": bool, "reason": str, "escalate": bool, "error": bool}."""
    module = entry.get("module", "?")
    rel = str(entry.get("run") or "")
    script = root / rel
    try:
        data = script.read_bytes()
    except OSError:
        return {"block": True, "error": True, "reason": f"{module}: brak skryptu hooka {rel} (uruchom ck update)"}
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        return {"block": True, "error": True,
                "reason": f"{module}: skrypt hooka {rel} zmieniony po instalacji; przywróć go (ck update) "
                          "albo zainstaluj moduł ponownie"}
    try:
        given = {**payload, "settings": (payload.get("_settings") or {}).get(module, {})}
        given.pop("_settings", None)
        r = subprocess.run([sys.executable, str(script)], input=json.dumps(given, ensure_ascii=False),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=root,
                           env=_env(entry), timeout=int(entry.get("timeoutSec") or 60))
    except subprocess.TimeoutExpired:
        return {"block": True, "error": True, "reason": f"{module}: hook przekroczył {entry.get('timeoutSec')} s"}
    except OSError as e:
        return {"block": True, "error": True, "reason": f"{module}: nie mogę uruchomić hooka ({e})"}
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or [f"kod {r.returncode}"]
        return {"block": True, "error": True, "reason": f"{module}: hook zakończył się błędem ({tail[0][:300]})"}
    try:
        out = json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        return {"block": True, "error": True, "reason": f"{module}: hook zwrócił coś innego niż JSON"}
    if not isinstance(out, dict):
        return {"block": True, "error": True, "reason": f"{module}: hook zwrócił coś innego niż obiekt JSON"}
    reason = out.get("reason") if isinstance(out.get("reason"), str) else ""
    kind = out.get("kind") if isinstance(out.get("kind"), str) else ""
    labels = out.get("labels") if isinstance(out.get("labels"), dict) else {}
    return {"block": bool(out.get("block")), "escalate": bool(out.get("escalate")), "error": False,
            "reason": f"{module}: {reason}" if reason else module, "kind": kind[:40],
            "labels": {str(k)[:40]: str(v)[:200] for k, v in list(labels.items())[:10]}}


def run_all(root: Path, event: str, payload: dict, trace: list | None = None) -> dict | None:
    """Pierwsza blokada albo None. `trace` dostaje wpis na każdy uruchomiony skrypt (moduł, czas, wynik, rodzaj,
    etykiety) do dziennika."""
    found = entries(root, event)
    if found:
        payload["_settings"] = module_settings(root)
        if event == "stop":
            from ck import facts

            payload["commands"] = facts.detect(root)[1]
    for entry in found:
        if event == "pre-tool" and payload.get("tool") not in (entry.get("tools") or []):
            continue
        t0 = time.monotonic()
        res = run_one(root, entry, payload)
        if trace is not None:
            trace.append({"module": entry.get("module"), "ms": int((time.monotonic() - t0) * 1000),
                          "result": "error" if res.get("error") else "escalate" if res.get("escalate")
                          else "block" if res["block"] else "pass", "kind": res.get("kind", ""),
                          "labels": res.get("labels") or {}})
        if res["block"] or res.get("escalate"):
            res["module"] = entry.get("module")
            return res
    return None


# ---------------------------------------------------------------- odpowiedź


def stop_block(reason: str) -> tuple[int, str, str]:
    return 0, json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False) + "\n", ""


ESCALATE = ("Limit rund wyczerpany ({n} z {n}). Nie poprawiaj dalej. Zakończ turę raportem dla człowieka: co nie "
            "przechodzi, co próbowałeś i co proponujesz. Ostatnia blokada: {reason}")
ESCALATE_EARLY = ("Moduł zgłasza sprawę do człowieka. Nie poprawiaj dalej. Zakończ turę raportem: co nie "
                  "przechodzi i dlaczego. Powód: {reason}")


def handle_stop(root: Path, payload: dict) -> tuple[int, str, str]:
    path = _state_path(root, payload["session_id"])
    state = _load_state(path) if payload["stop_active"] else {}
    if state.get("escalated"):
        _save_state(path, {})
        return 0, "", ""
    limit = max_attempts(root)
    blocks = int(state.get("blocks") or 0)
    payload["attempt"] = blocks + 1
    payload["max_attempts"] = limit
    trace: list = []
    t0 = time.monotonic()
    res = run_all(root, "stop", payload, trace)
    base = {"event": "stop", "session": payload["session_id"], "host": payload.get("host", ""),
            "attempt": blocks + 1, "ms": int((time.monotonic() - t0) * 1000), "modules": trace,
            "labels": _labels(trace)}
    if res is None:
        _save_state(path, {})
        if trace:
            _log(root, {**base, "result": "pass"})
        return 0, "", ""
    base["kind"] = res.get("kind", "")
    if res.get("error") and payload["stop_active"]:
        _log(root, {**base, "result": "error-pass", "module": res.get("module"), "reason": res["reason"]})
        _save_state(path, {})
        return 0, "", f"ck hook: {res['reason']} (ponowna próba, przepuszczam)\n"
    if res.get("escalate") or blocks + 1 >= limit + 1:
        msg = (ESCALATE_EARLY if res.get("escalate") else ESCALATE).format(n=limit, reason=res["reason"])
        _save_state(path, {"blocks": blocks + 1, "escalated": True})
        _log(root, {**base, "result": "escalate", "early": bool(res.get("escalate")), "module": res.get("module"),
                    "reason": res["reason"]})
        return stop_block(f"ck hook: {msg}")
    _save_state(path, {"blocks": blocks + 1})
    _log(root, {**base, "result": "block", "module": res.get("module"), "reason": res["reason"]})
    left = limit - blocks - 1
    return stop_block(f"ck hook: {res['reason']} (runda {blocks + 1} z {limit}"
                      + (f"; zostało {left})" if left else "; następna blokada kończy się eskalacją)"))


def handle_pre(root: Path, payload: dict) -> tuple[int, str, str]:
    trace: list = []
    res = run_all(root, "pre-tool", payload, trace)
    if res is None:
        return 0, "", ""
    _log(root, {"event": "pre-tool", "session": payload["session_id"], "host": payload.get("host", ""),
                "result": "block", "module": res.get("module"), "kind": res.get("kind", ""),
                "labels": _labels(trace), "tool": payload.get("tool_name"), "reason": res["reason"]})
    return 2, "", f"ck hook: {res['reason']}\n"


def run_hook(event: str, raw: str, host: str) -> tuple[int, str, str]:
    from ck import repo

    data = None
    try:
        data = json.loads(raw) if raw.strip() else None
        if not isinstance(data, dict):
            raise ValueError("puste albo niepoprawne wejście hooka")
        payload = neutral(event, data, host)
        root = repo.git_root(Path(payload["cwd"]))
        if root is None:
            return 0, "", ""                     # poza repo: nie ma modułów, nie ma bramek
        payload["root"] = str(root)
        return handle_stop(root, payload) if event == "stop" else handle_pre(root, payload)
    except Exception as e:      # noqa: BLE001 - błąd ck hook: odmowa, chyba że to ponowna próba zakończenia
        reason = f"ck hook: błąd ({type(e).__name__}: {e})"
        if event == "stop":
            if isinstance(data, dict) and (data.get("stop_hook_active") or data.get("stopHookActive")):
                return 0, "", reason + "; ponowna próba, przepuszczam\n"
            return stop_block(reason + "; popraw instalację (ck info) albo zakończ turę raportem")
        return 2, "", reason + "; odmowa dla bezpieczeństwa\n"


def main(event: str, host: str) -> int:
    if sys.stdin is None or sys.stdin.isatty():
        sys.stderr.write("ck hook: brak wejścia hooka na stdin (komendę wołają hooki narzędzi)\n")
        return 2
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    code, out, err = run_hook(event, raw, host)
    if out:
        sys.stdout.write(out)
        sys.stdout.flush()
    if err:
        sys.stderr.write(err)
        sys.stderr.flush()
    return code
