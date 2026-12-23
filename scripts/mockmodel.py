"""Mock model for the behavior tests (`scripts/behavior.py`): a local HTTP server that speaks the protocol of the
Anthropic (Claude Code), Gemini (Gemini CLI) and OpenAI Responses (Codex) APIs, but instead of thinking plays
a scenario.

The scenario is chosen by the marker `ck-scenario:<name>` in the conversation. The mock is stateless: the step is chosen
by the scenario function based on the conversation (usually: there is a tool result already, so the turn ends with the
text `CK-DONE`). Every request is recorded, and `Request` gives access to the conversation, tool results, tool list
and system prompt regardless of the protocol.
"""

from __future__ import annotations

import http.server
import itertools
import json
import re
import threading
from dataclasses import dataclass, field
from urllib.parse import urlparse

MARK = re.compile(r"ck-scenario:([a-z0-9-]+)")
DONE = "CK-DONE"


@dataclass
class Step:
    kind: str                      # text | shell | write | agent | skill | finish
    text: str = ""
    args: dict = field(default_factory=dict)


@dataclass
class Request:
    protocol: str                  # anthropic | gemini | openai
    path: str
    body: dict
    conversation: str = ""         # text of the user's and the model's messages (without the system prompt)
    tool_results: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    system: str = ""

    @property
    def scenario(self) -> str | None:
        m = MARK.search(self.conversation)          # the first one: from the message that started this conversation
        return m.group(1) if m else None


# ---------------------------------------------------------------- reading requests


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text(c) for c in content)
    if isinstance(content, dict):
        for k in ("text", "content", "output", "input"):
            if k in content and isinstance(content[k], (str, list)):
                return _text(content[k])
        return json.dumps(content, ensure_ascii=False)
    return ""


def parse_anthropic(path: str, body: dict) -> Request:
    r = Request("anthropic", path, body)
    parts = []
    for m in body.get("messages") or []:
        c = m.get("content")
        if m.get("role") == "system":
            continue
        if isinstance(c, list):
            for b in c:
                if b.get("type") == "tool_result":
                    r.tool_results.append(_text(b.get("content")))
                elif b.get("type") == "text":
                    parts.append(b.get("text", ""))
                elif b.get("type") == "tool_use":
                    parts.append(json.dumps(b.get("input"), ensure_ascii=False))
        else:
            parts.append(_text(c))
    r.conversation = "\n".join(parts)
    r.tools = [t.get("name", "") for t in body.get("tools") or []]
    sysmsgs = [_text(m.get("content")) for m in body.get("messages") or [] if m.get("role") == "system"]
    r.system = "\n".join([_text(body.get("system"))] + sysmsgs)
    return r


def parse_gemini(path: str, body: dict) -> Request:
    r = Request("gemini", path, body)
    parts = []
    for c in body.get("contents") or []:
        for p in c.get("parts") or []:
            if "functionResponse" in p:
                r.tool_results.append(json.dumps(p["functionResponse"].get("response"), ensure_ascii=False))
            elif "functionCall" in p:
                parts.append(json.dumps(p["functionCall"].get("args"), ensure_ascii=False))
            elif "text" in p:
                parts.append(p["text"])
    r.conversation = "\n".join(parts)
    r.tools = [d.get("name", "") for t in body.get("tools") or [] for d in t.get("functionDeclarations") or []]
    r.system = _text((body.get("systemInstruction") or {}).get("parts") or [])
    return r


def parse_openai(path: str, body: dict) -> Request:
    r = Request("openai", path, body)
    parts, system = [], [_text(body.get("instructions") or "")]
    for item in body.get("input") or []:
        t = item.get("type")
        if t == "function_call_output" or t == "custom_tool_call_output":
            r.tool_results.append(_text(item.get("output")))
        elif t in ("function_call", "custom_tool_call"):
            parts.append(_text(item.get("arguments") or item.get("input") or ""))
        elif t == "agent_message":
            # Codex passes the task to a subagent as an agent_message; the content is in
            # encrypted_content, which the mock gets as plain text.
            # The subagent's answer returns to the parent the same way (FINAL_ANSWER): that is the result.
            text = "\n".join(c.get("text") or c.get("encrypted_content") or ""
                             for c in item.get("content") or [])
            (r.tool_results if "Message Type: FINAL_ANSWER" in text else parts).append(text)
        elif t == "message" or "role" in item:
            text = _text(item.get("content"))
            (system if item.get("role") in ("developer", "system") else parts).append(text)
    r.conversation = "\n".join(parts)
    r.system = "\n".join(system)
    r.tools = [t.get("name") or t.get("type", "") for t in body.get("tools") or []]
    return r


# ---------------------------------------------------------------- replies


def _sse(event: str | None, data: dict) -> bytes:
    head = f"event: {event}\n" if event else ""
    return (head + "data: " + json.dumps(data, ensure_ascii=False) + "\n\n").encode("utf-8")


def anthropic_reply(n: int, body: dict, step: Step, tool_name: str | None) -> tuple[str, bytes]:
    model = body.get("model", "claude-mock")
    if step.kind == "text":
        block, stop = {"type": "text", "text": step.text}, "end_turn"
    else:
        block, stop = {"type": "tool_use", "id": f"toolu_{n:04d}", "name": tool_name, "input": step.args}, "tool_use"
    usage = {"input_tokens": 1, "output_tokens": 1}
    if not body.get("stream"):
        msg = {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": model, "content": [block],
               "stop_reason": stop, "stop_sequence": None, "usage": usage}
        return "application/json", json.dumps(msg).encode("utf-8")
    start = dict(block, input={}) if block["type"] == "tool_use" else {"type": "text", "text": ""}
    delta = ({"type": "input_json_delta", "partial_json": json.dumps(step.args, ensure_ascii=False)}
             if block["type"] == "tool_use" else {"type": "text_delta", "text": step.text})
    out = [
        _sse("message_start", {"type": "message_start", "message": {
            "id": f"msg_{n}", "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": usage}}),
        _sse("content_block_start", {"type": "content_block_start", "index": 0, "content_block": start}),
        _sse("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": delta}),
        _sse("content_block_stop", {"type": "content_block_stop", "index": 0}),
        _sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                               "usage": {"output_tokens": 1}}),
        _sse("message_stop", {"type": "message_stop"}),
    ]
    return "text/event-stream", b"".join(out)


def gemini_reply(path: str, step: Step, tool_name: str | None) -> tuple[str, bytes]:
    part = ({"text": step.text} if step.kind == "text"
            else {"functionCall": {"name": tool_name, "args": step.args}})
    resp = {"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP", "index": 0}],
            "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2}}
    if "alt=sse" in path or "streamGenerateContent" in path:
        return "text/event-stream", _sse(None, resp)
    return "application/json", json.dumps(resp).encode("utf-8")


def openai_reply(n: int, body: dict, step: Step, tool: tuple | None) -> tuple[str, bytes]:
    """Responses API, SSE stream. `tool` = (type, name[, namespace]): function or custom (apply_patch)."""
    rid = f"resp_{n}"
    if step.kind == "text":
        item = {"type": "message", "id": f"msg_{n}", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": step.text, "annotations": []}]}
    elif tool and tool[0] == "custom":
        item = {"type": "custom_tool_call", "id": f"ctc_{n}", "call_id": f"call_{n}", "name": tool[1],
                "input": step.args.get("input", ""), "status": "completed"}
    else:
        item = {"type": "function_call", "id": f"fc_{n}", "call_id": f"call_{n}", "name": tool[1] if tool else "",
                "arguments": json.dumps(step.args, ensure_ascii=False), "status": "completed"}
        if tool and len(tool) > 2:
            item["namespace"] = tool[2]
    base = {"id": rid, "object": "response", "model": body.get("model", "mock"), "status": "in_progress",
            "output": []}
    done = dict(base, status="completed", output=[item],
                usage={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2,
                       "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}})
    out = [
        _sse("response.created", {"type": "response.created", "response": base}),
        _sse("response.output_item.added", {"type": "response.output_item.added", "output_index": 0, "item": item}),
        _sse("response.output_item.done", {"type": "response.output_item.done", "output_index": 0, "item": item}),
        _sse("response.completed", {"type": "response.completed", "response": done}),
    ]
    return "text/event-stream", b"".join(out)


# ---------------------------------------------------------------- server


class MockModel:
    """`script(req) -> Step | None` decides on the step; None = the text `CK-DONE`. `tools` maps the kind of step
    (shell, write, agent) to the tool's name in the protocol."""

    TOOLS = {
        "anthropic": {"shell": "Bash", "write": "Write", "agent": "Agent", "skill": "Skill"},
        "gemini": {"shell": "run_shell_command", "write": "write_file", "agent": "invoke_agent",
                   "skill": "activate_skill"},
        "openai": {"shell": ("function", "exec_command"), "write": ("custom", "apply_patch"),
                   "agent": ("function", "spawn_agent", "collaboration"),
                   "wait": ("function", "wait_agent", "collaboration")},
    }

    def __init__(self, script) -> None:
        self.script = script
        self.requests: list[Request] = []
        self._n = itertools.count(1)
        self._lock = threading.Lock()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _send(self, code: int, ctype: str, data: bytes) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                p = urlparse(self.path).path
                if p.endswith("/models"):
                    self._send(200, "application/json", b'{"object":"list","data":[],"models":[]}')
                else:
                    self._send(404, "application/json", b"{}")

            def do_POST(self) -> None:  # noqa: N802
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    body = {}
                ctype, data = outer.handle(self.path, body)
                self._send(200, ctype, data)

            def log_message(self, *args) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def handle(self, path: str, body: dict) -> tuple[str, bytes]:
        n = next(self._n)
        p = urlparse(path).path
        if p.endswith("/count_tokens"):
            return "application/json", b'{"input_tokens": 10}'
        if p.endswith("/messages"):
            req = parse_anthropic(path, body)
        elif ":generateContent" in p or ":streamGenerateContent" in p:
            req = parse_gemini(path, body)
        elif p.endswith("/responses"):
            req = parse_openai(path, body)
        else:
            return "application/json", b"{}"
        with self._lock:
            self.requests.append(req)
        if req.protocol == "gemini" and ":generateContent" in p:  # Gemini's classifier and helper requests:
            return gemini_reply(path, Step("text", '{"next_speaker": "user", "reasoning": "mock", '  # no scenario
                                                   '"complexity_score": 1}'), None)
        step = self.script(req) or Step("text", DONE)
        tool = self.TOOLS[req.protocol].get(step.kind) if step.kind != "text" else None
        if req.protocol == "anthropic":
            return anthropic_reply(n, body, step, tool)
        if req.protocol == "gemini":
            if step.kind == "text" and "complete_task" in req.tools:
                # a Gemini subagent finishes its work only with the complete_task tool
                return gemini_reply(path, Step("finish", args={"result": step.text}), "complete_task")
            return gemini_reply(path, step, tool)
        return openai_reply(n, body, step, tool)

    def close(self) -> None:
        self.server.shutdown()
