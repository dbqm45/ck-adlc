"""The closed place ("box") and the relay to the model for the measurement on repos of others (`scripts/field.py`, ADR-0027).

A box is a process tree in its own Linux namespaces, made with `unshare` without root rights outside:

- no network: the only way out is a relay to the address of the model, which passes only messages of the chosen model with tools
  that Claude Code runs itself; a tool of the provider (web search, code execution), an MCP server and a block with an
  address are refused, because the provider would fetch them for the agent;
- the homes, the temporary folders, `/run`, `/mnt`, `/dev` and the folders in `hide` are empty; only the folders from `binds` are there; the
  rest of the system is read only;
- the environment has only the given names. The relay adds the real key outside the box, so nothing inside knows it;
- at the end, also at the time limit, every process of the tree is stopped.

Before the command starts, the box checks itself from the inside. When the check fails, the command does not run.
"""
from __future__ import annotations

import contextlib
import gzip
import http.server
import io
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

HIDE = ("/home", "/root", "/tmp", "/var/tmp", "/run", "/mnt", "/media", "/srv", "/workspace", "/workspaces", "/github", "/dev/shm")
UNSHARE = ("unshare", "--user", "--map-root-user", "--net", "--mount", "--pid", "--fork", "--kill-child", "--mount-proc")
RELAY_URL = "http://127.0.0.1:8099"
MODEL_PATHS = ("/v1/messages", "/v1/messages/count_tokens")
BODY_LIMIT = 64 * 1024 * 1024


class BoxError(Exception):
    """The box could not be made or did not pass its own check; nothing was run in it."""


# ---------------------------------------------------------------- the inside

# Runs as the first process of the box. Mounts through libc: `mount` would turn /proc/self/fd/N back into a hidden path.
INSIDE = r'''
import ctypes, fcntl, json, os, socket, struct, subprocess, sys, threading
c = json.loads(os.environ.pop("CK_FIELD_BOX"))
libc = ctypes.CDLL(None, use_errno=True)
RDONLY, REMOUNT, BIND, REC = 1, 32, 4096, 16384

def mount(src, dst, kind=None, flags=0, data=None):
    if libc.mount(src.encode(), dst.encode(), kind.encode() if kind else None, ctypes.c_ulong(flags), data.encode() if data else None):
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()), dst)

def read_only(path):
    kept = os.statvfs(path).f_flag & (2 | 4 | 8 | 1024 | 2048 | 4096)      # nosuid, nodev, noexec, noatime, nodiratime, relatime
    kept = (kept & 14) | (1024 if kept & 1024 else 0) | (2048 if kept & 2048 else 0) | (1 << 21 if kept & 4096 else 0)
    mount("none", path, None, REMOUNT | BIND | RDONLY | kept)

def say(text):
    os.write(c["status"], text.encode()); os.close(c["status"])

try:
    held = [(os.open(src, os.O_PATH), os.path.isdir(src), dst, ro) for src, dst, ro in c["binds"]]
    devices = {n: os.open("/dev/" + n, os.O_PATH) for n in ("null", "zero", "full", "random", "urandom", "tty") if os.path.exists("/dev/" + n)}
    for path in c["hide"]:
        if path != "/dev/shm":
            mount("tmpfs", path, "tmpfs", 6, "mode=1777")
    mount("tmpfs", "/dev", "tmpfs", 2, "mode=755")
    for name, fd in devices.items():
        os.close(os.open("/dev/" + name, os.O_CREAT | os.O_WRONLY)); mount("/proc/self/fd/%d" % fd, "/dev/" + name, None, BIND)
    os.mkdir("/dev/shm"); mount("tmpfs", "/dev/shm", "tmpfs", 6, "mode=1777")
    for name, to in (("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"), ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
        os.symlink(to, "/dev/" + name)
    for fd, folder, dst, ro in held:
        if folder:
            os.makedirs(dst, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(dst), exist_ok=True); os.close(os.open(dst, os.O_CREAT | os.O_WRONLY))
        mount("/proc/self/fd/%d" % fd, dst, None, BIND | (REC if folder else 0))
        if ro:
            read_only(dst)
        os.close(fd)
    for fd in devices.values():
        os.close(fd)
    for path in ("/sys",):
        mount("tmpfs", path, "tmpfs", 6)
    for path in ("/proc/sys",):
        mount(path, path, None, BIND | REC); read_only(path)
    if os.path.exists("/proc/sysrq-trigger"):
        mount("/dev/null", "/proc/sysrq-trigger", None, BIND)
    read_only("/")
    s = socket.socket(); fcntl.ioctl(s, 0x8914, struct.pack("16sh", b"lo", 0x41) + bytes(22)); s.close()

    # the check: what is really true here
    links = [ln.split(":")[0].strip() for ln in open("/proc/net/dev").readlines()[2:]]
    if [n for n in links if n != "lo" and not n.startswith(("sit", "tunl", "ip6tnl", "gre", "erspan", "ip_vti", "ip6_vti", "ip6gre", "gretap"))]:
        raise RuntimeError("the box has a network interface: " + ", ".join(links))
    for host in c["probe"]:
        t = socket.socket(); t.settimeout(2)
        try:
            t.connect((host, 443))
        except OSError:
            pass
        else:
            raise RuntimeError("the box reaches the network: " + host)
        finally:
            t.close()
    known = [b[1] for b in c["binds"]]
    for path in c["hide"]:
        for folder, inside, files in os.walk(path):
            here = [os.path.join(folder, n) for n in inside + files]
            alien = [p for p in here if not any(k == p or k.startswith(p + "/") for k in known)]
            if alien:
                raise RuntimeError("not empty in the box: " + alien[0])
            inside[:] = [n for n in inside if os.path.join(folder, n) not in known]
    try:
        os.close(os.open("/etc/ck-field-probe", os.O_CREAT | os.O_WRONLY)); os.unlink("/etc/ck-field-probe")
    except OSError:
        pass
    else:
        raise RuntimeError("the system can be written in the box")
except BaseException as e:
    say("%s: %s" % (type(e).__name__, e)); sys.exit(97)

def pipe(a, b):
    try:
        while True:
            d = a.recv(65536)
            if not d:
                break
            b.sendall(d)
    except OSError:
        pass
    try:
        b.shutdown(socket.SHUT_WR)
    except OSError:
        pass

def carry(listener):
    while True:
        a, _ = listener.accept(); b = socket.socket(socket.AF_UNIX)
        try:
            b.connect(c["relay"])
        except OSError:
            a.close(); continue
        for x, y in ((a, b), (b, a)):
            threading.Thread(target=pipe, args=(x, y), daemon=True).start()

if c["relay"]:
    listener = socket.socket(); listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 8099)); listener.listen(64)
    threading.Thread(target=carry, args=(listener,), daemon=True).start()

def leash():                                     # the end of the first process ends all of them; the other end is outside
    os.read(c["leash"], 1); os._exit(137)

threading.Thread(target=leash, daemon=True).start()

def weaken():                                    # without these rights nobody inside can take the covers off
    for cap in range(64):
        libc.prctl(24, cap, 0, 0, 0)             # PR_CAPBSET_DROP
    libc.prctl(38, 1, 0, 0, 0)                   # PR_SET_NO_NEW_PRIVS

say("ok")
try:
    code = subprocess.Popen(c["cmd"], cwd=c["cwd"], stdin=subprocess.DEVNULL, preexec_fn=weaken).wait()
except OSError as e:
    print("cannot start: %s" % e, file=sys.stderr); code = 127
sys.stdout.flush()
os._exit(code if code >= 0 else 128 - code)
'''


@dataclass
class Result:
    code: int
    out: str
    err: str
    seconds: float
    timed_out: bool = False


def install_of(program: str) -> Path | None:
    """The folder or file that has to be in the box for a program that lives in a hidden folder."""
    found = shutil.which(program)
    if not found:
        return None
    real = Path(found).resolve()
    if not any(str(real).startswith(h + "/") for h in HIDE):
        return None
    return real.parent.parent if real.parent.name == "bin" and real.parent.parent != Path.home() else real


@dataclass
class Box:
    """`binds`: (outside, inside, read only). `hide`: more folders that have to be empty inside."""
    binds: list[tuple[Path, str, bool]]
    hide: list[Path] = field(default_factory=list)
    relay: "Relay | None" = None

    def run(self, cmd: list[str], cwd: str, env: dict[str, str], timeout: float) -> Result:
        if not sys.platform.startswith("linux") or not shutil.which("unshare"):
            raise BoxError("a box needs Linux with `unshare` (util-linux)")
        hide = [h for h in HIDE if os.path.isdir(h) and not os.path.islink(h)]
        for h in map(os.path.realpath, self.hide):
            if os.path.isdir(h) and not any(h == x or h.startswith(x + "/") for x in hide):
                hide.append(h)
        binds = [(str(Path(a).resolve()), b, ro) for a, b, ro in self.binds]
        if self.relay:
            binds.append((str(self.relay.folder), "/tmp/field-relay", False))
        r, w = os.pipe()
        held, leash = os.pipe()
        config = {"binds": binds, "hide": hide, "cmd": cmd, "cwd": cwd, "status": w, "leash": held,
                  "relay": "/tmp/field-relay/s" if self.relay else "", "probe": ["192.0.2.1", "1.1.1.1"]}
        t0 = time.monotonic()
        # the python of the system: the one that runs this script may live in a hidden folder
        python = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
        proc = subprocess.Popen([*UNSHARE, python, "-I", "-S", "-c", INSIDE], cwd="/", stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=(w, held),
                                env={**env, "CK_FIELD_BOX": json.dumps(config)})
        os.close(w)
        os.close(held)
        timed_out = False
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.close(leash)                                   # `unshare` ends only after the kernel has ended the whole tree
            leash = -1
            try:
                out, err = proc.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()                                   # --kill-child does the rest
                out, err = proc.communicate()
        finally:
            if leash >= 0:
                os.close(leash)
        with os.fdopen(r, "rb") as f:
            status = f.read().decode("utf-8", "replace")
        text = err.decode("utf-8", "replace")
        if status != "ok":
            raise BoxError(f"the box cannot be used here: {status or text.strip()[-500:] or 'no answer from the inside'}")
        return Result(-1 if timed_out else proc.returncode, out.decode("utf-8", "replace"), text,
                      time.monotonic() - t0, timed_out)


def usable() -> str:
    """"" when a box can be made here, else the reason."""
    try:
        r = Box([]).run(["true"], "/", {"PATH": "/usr/bin:/bin"}, 30)
        return "" if r.code == 0 else f"the box ended with code {r.code}: {r.err.strip()[-300:]}"
    except (BoxError, OSError, subprocess.SubprocessError) as e:
        return str(e)


# ---------------------------------------------------------------- the relay


def refusal(path: str, body: dict, model: str) -> str:
    """Why a request must not reach the provider, or ""."""
    if path not in MODEL_PATHS:
        return f"path {path!r}"
    name = str(body.get("model", ""))
    if not (name == model or name.startswith(model + "-") or re.fullmatch(r"claude-haiku-[\w.-]+", name)):
        return f"model {name!r}"
    for key in ("mcp_servers", "container"):
        if body.get(key):
            return f"field {key!r}"
    for tool in body.get("tools") or []:
        if not isinstance(tool, dict) or tool.get("type", "custom") != "custom":
            return f"tool of the provider {tool.get('type') if isinstance(tool, dict) else tool!r}"

    def walk(x) -> str:
        if isinstance(x, list):
            return next(filter(None, map(walk, x)), "")
        if isinstance(x, dict):
            if x.get("type") == "tool_use":              # the arguments of a tool are data, not blocks
                return ""
            source = x.get("source")
            if x.get("type") in ("image", "document") and (not isinstance(source, dict) or
                                                           source.get("type") not in ("base64", "text", "content")):
                return f"{x['type']} with an address"
            return walk(source.get("content") if isinstance(source, dict) else None) or walk(x.get("content"))
        return ""
    return walk(body.get("messages")) or walk(body.get("system"))


class Relay:
    """Passes the requests of the box to the model. `auth`: headers with the real key, added here and never written down."""

    PASSED = ("content-type", "request-id", "retry-after", "x-should-retry")

    def __init__(self, upstream: str, model: str, auth: dict[str, str] | None = None):
        self.upstream, self.model, self.auth = upstream.rstrip("/"), model, auth or {}
        self.folder = Path(tempfile.mkdtemp(prefix="ck-fr-", dir="/tmp"))
        self.calls: list[dict] = []
        self.lock = threading.Lock()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def address_string(self) -> str:
                return "box"

            def log_message(self, *args) -> None:
                pass

            def answer(self, code: int, kind: str, text: str) -> None:
                data = json.dumps({"type": "error", "error": {"type": kind, "message": text}}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def refuse(self, why: str) -> None:
                outer.note({"refused": why})
                self.close_connection = True
                self.answer(403, "permission_error", f"the relay of the measurement does not pass this: {why}")

            def do_HEAD(self) -> None:  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:  # noqa: N802
                self.refuse(f"GET {self.path[:200]}")

            do_PUT = do_DELETE = do_PATCH = do_CONNECT = do_OPTIONS = do_GET

            def body(self) -> bytes:
                if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
                    parts, size = [], 0
                    while n := int(self.rfile.readline(100).split(b";")[0], 16):
                        size += n
                        if size > BODY_LIMIT:
                            raise ValueError("body too long")
                        parts.append(self.rfile.read(n))
                        self.rfile.readline(10)
                    self.rfile.readline(10)
                    raw = b"".join(parts)
                else:
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > BODY_LIMIT:
                        raise ValueError("body too long")
                    raw = self.rfile.read(n)
                kind = self.headers.get("Content-Encoding", "identity").lower()
                if kind == "gzip":
                    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
                        raw = f.read(BODY_LIMIT + 1)
                    if len(raw) > BODY_LIMIT:
                        raise ValueError("body too long")
                elif kind != "identity":
                    raise ValueError(f"encoding {kind!r}")
                return raw

            def do_POST(self) -> None:  # noqa: N802
                path, _, query = self.path.partition("?")
                try:
                    body = json.loads(self.body())
                    why = refusal(path, body, outer.model) if isinstance(body, dict) else "not an object"
                except (ValueError, OSError, RecursionError) as e:
                    why = f"a body that cannot be read ({type(e).__name__})"
                if why or query not in ("", "beta=true"):
                    return self.refuse(why or "query")
                headers = {k: v for k, v in self.headers.items() if k.lower().startswith(("anthropic-", "x-app", "user-agent"))}
                headers.update({"Content-Type": "application/json", "Accept-Encoding": "identity", **outer.auth})
                # written again from what was checked: nothing the check did not see is passed on
                request = urllib.request.Request(outer.upstream + self.path, json.dumps(body).encode(), headers, method="POST")
                call = {"path": path, "model": body.get("model"), "status": 0, "input": 0, "output": 0}
                try:
                    response = urllib.request.urlopen(request, timeout=600)
                except urllib.error.HTTPError as e:
                    response = e
                except OSError as e:
                    outer.note({**call, "error": type(e).__name__})
                    return self.answer(502, "api_error", "the relay cannot reach the model")
                call["status"] = response.status
                self.send_response(response.status)
                for k, v in response.headers.items():
                    if k.lower() in outer.PASSED or k.lower().startswith("anthropic-ratelimit"):
                        self.send_header(k, v)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                kept = bytearray()
                try:
                    with response:
                        while data := response.read1(65536):
                            kept += data
                            self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                            self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
                except OSError as e:
                    call["error"] = type(e).__name__
                    self.close_connection = True
                finally:
                    outer.note({**call, **(tokens(bytes(kept)) if path == MODEL_PATHS[0] else {})})

        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True

            def handle_error(self, request, address) -> None:
                pass                                          # a client that went away

        self.server = Server(str(self.folder / "s"), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def note(self, call: dict) -> None:
        with self.lock:
            self.calls.append(call)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.folder, ignore_errors=True)


def tokens(data: bytes) -> dict[str, int]:
    """Tokens of one answer, streamed or not: `input` with the cache, `output`."""
    found = {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 0}
    text = data.decode("utf-8", "replace")
    events = [ln[5:] for ln in text.splitlines() if ln.startswith("data:")] or [text]
    for event in events:
        with contextlib.suppress(ValueError, AttributeError):
            e = json.loads(event)
            usage = e.get("usage") or (e.get("message") or {}).get("usage") or {}
            for k in found:
                found[k] = max(found[k], usage.get(k) or 0)          # the last event has the sum so far
    return {"input": sum(v for k, v in found.items() if k != "output_tokens"), "output": found["output_tokens"]}
