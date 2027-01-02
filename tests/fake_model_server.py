"""A scripted stand-in for an OpenAI-compatible model server.

It lets the tests run the real agent loop (real HTTP, real streaming, real tool
calls) without a model or an API key. The "model" obeys directives in the last
user message:

    [[tool:NAME {"json": "args"}]]   call that tool (several directives = several calls)
    [[system]]                       reply with the system prompt it was given

After a tool result it replies "Tool result: <content>"; otherwise it echoes the
message. The model "mock-no-tools" rejects any request that offers tools, and
"mock-broken" always fails.
"""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MODELS = ("mock-large", "mock-small", "mock-no-tools", "mock-broken")
_DIRECTIVE = re.compile(r"\[\[tool:([A-Za-z0-9_-]+)\s*")


def _text(content: Any) -> str:
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content or ""


def decide(body: dict[str, Any]) -> tuple[str, Any]:
    """What the scripted model answers: ("text", str) or ("tools", [(name, json args)])."""
    messages = body["messages"]
    last = messages[-1]
    if last["role"] == "tool":
        results = []
        for message in reversed(messages):
            if message["role"] != "tool":
                break
            results.append(_text(message["content"]))
        return "text", "Tool result: " + " | ".join(reversed(results))
    content = _text(last.get("content"))
    if "[[system]]" in content:
        system = next((_text(m["content"]) for m in messages if m["role"] == "system"), "(none)")
        return "text", "SYSTEM PROMPT:\n" + system
    offered = {t["function"]["name"] for t in body.get("tools") or [] if t.get("type") == "function"}
    calls, position = [], 0
    # The args are decoded as JSON, so they may nest and may themselves hold a
    # directive meant for a sub-agent, which is skipped here.
    while match := _DIRECTIVE.search(content, position):
        start, args = match.end(), "{}"
        if content[start : start + 1] == "{":
            _, length = json.JSONDecoder().raw_decode(content[start:])
            args = content[start : start + length]
            start += length
        calls.append((match.group(1), args))
        position = start
    calls = [(name, args) for name, args in calls if name in offered]
    if calls:
        return "tools", calls
    return "text", f"[{body['model']}] You said: {content} ({len(messages)} messages)"


class FakeModelServer:
    """The server, listening on a free port of this computer until `close` is called."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []  # Every chat request body, in order
        self.authorizations: list[str | None] = []  # The Authorization header of each
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def _json(self, status: int, payload: Any) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                if self.path == "/v1/models":
                    self._json(200, {"object": "list", "data": [{"id": name, "object": "model"} for name in MODELS]})
                else:
                    self._json(404, {"detail": "Not Found"})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self.path != "/v1/chat/completions":
                    return self._json(404, {"detail": "Not Found"})
                owner.requests.append(body)
                owner.authorizations.append(self.headers.get("Authorization"))
                if body.get("model") == "mock-broken":
                    return self._json(500, {"error": {"message": "the mock model is broken"}})
                if body.get("model") == "mock-no-tools" and body.get("tools"):
                    return self._json(400, {"error": {"message": "this model does not support tools"}})
                kind, value = decide(body)
                base = {"id": "chatcmpl-mock", "created": int(time.time()), "model": body["model"]}
                tool_calls = []
                if kind == "tools":
                    tool_calls = [
                        {"index": i, "id": f"call_{len(owner.requests)}_{i}", "type": "function",
                         "function": {"name": name, "arguments": args}}
                        for i, (name, args) in enumerate(value)
                    ]
                if not body.get("stream"):
                    message: dict[str, Any] = {"role": "assistant", "content": value if kind == "text" else None}
                    if tool_calls:
                        message["tool_calls"] = [{k: v for k, v in call.items() if k != "index"} for call in tool_calls]
                    finish = "stop" if kind == "text" else "tool_calls"
                    return self._json(200, {
                        **base, "object": "chat.completion",
                        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                    })

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()

                def send(delta: dict[str, Any], finish: str | None = None) -> None:
                    chunk = {**base, "object": "chat.completion.chunk",
                             "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    self.wfile.flush()

                try:
                    send({"role": "assistant", "content": ""})
                    if kind == "text":
                        for word in value.split(" "):
                            send({"content": word + " "})
                            time.sleep(0.002)
                        send({}, "stop")
                    else:
                        for call in tool_calls:
                            # The name first, then the arguments in two pieces, as real services stream them.
                            args = call["function"]["arguments"]
                            send({"tool_calls": [{**call, "function": {"name": call["function"]["name"], "arguments": ""}}]})
                            half = len(args) // 2
                            for piece in (args[:half], args[half:]):
                                send({"tool_calls": [{"index": call["index"], "function": {"arguments": piece}}]})
                        send({}, "tool_calls")
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except OSError:
                    pass  # The client stopped listening, as a cancelled turn does.
                self.close_connection = True

        return Handler
