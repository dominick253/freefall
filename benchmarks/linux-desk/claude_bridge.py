"""An OpenAI chat endpoint in front of `claude -p`, so a small Claude model can stand in for the local one in tests.

  claude_bridge.py [PORT] [MODEL] [EFFORT] [LOG.jsonl]     loopback only; a sandbox can reach it through ssh -R

FreeFall's prompt, screenshots and answer format go through unchanged. What differs from the local server:
 - no temperature (the CLI has none), and the CLI adds a few lines of its own about its environment;
 - a clip arrives as its frames, one picture each (the model takes no video);
 - tools are written into the system prompt the way the local model's chat template does it;
 - a JSON schema is enforced by the CLI's --json-schema instead of guided decoding."""
from __future__ import annotations

import http.server, json, os, re, select, socket, subprocess, sys, tempfile, threading, time

NAP = 0.05
CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
TOOLS = ("\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\nYou are provided with function signatures "
         "within <tools></tools> XML tags:\n<tools>\n{}\n</tools>\n\nFor each function call, return a json object with function name and "
         'arguments within <tool_call></tool_call> XML tags:\n<tool_call>\n{{"name": <function-name>, "arguments": <args-json-object>}}\n</tool_call>')


def _text(text: str) -> dict:
    return {"type": "text", "text": text}


def _image(data: str) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


def _blocks(content) -> list:
    if isinstance(content, str) or content is None:
        return [_text(content)] if content else []
    out = []
    for part in content:
        if part["type"] == "text":
            out.append(_text(part["text"]))
        elif part["type"] == "image_url":
            out.append(_image(part["image_url"]["url"].split(",", 1)[1]))
        elif part["type"] == "video_url":
            out += [_text("<video>"), *map(_image, part["video_url"]["url"].split(",")[1:]), _text("</video>")]
        else:
            raise ValueError(f"no idea what to do with {part['type']}")
    return out


def convert(body: dict) -> tuple[str, list, dict | None]:
    """OpenAI request -> system prompt, content blocks of one user message, JSON schema."""
    messages, system = list(body["messages"]), ""
    if messages and messages[0]["role"] == "system":
        system = messages.pop(0)["content"]
    choice = body.get("tool_choice", "auto")
    if body.get("tools") and choice != "none":
        system += TOOLS.format("\n".join(json.dumps(t) for t in body["tools"]))
        if choice != "auto":
            system += "\nYou must call a function now."
    schema = ((body.get("response_format") or {}).get("json_schema") or {}).get("schema")
    if len(messages) == 1:
        return system, _blocks(messages[0]["content"]), schema
    blocks = []
    for m in messages:
        role, inner = m["role"], _blocks(m.get("content"))
        if role == "tool":
            role, inner = "user", [_text("<tool_response>\n"), *inner, _text("\n</tool_response>")]
        for c in m.get("tool_calls") or []:
            f = c["function"]
            inner.append(_text(f'<tool_call>\n{json.dumps({"name": f["name"], "arguments": json.loads(f["arguments"] or "{}")})}\n</tool_call>'))
        blocks += [_text(f"<|im_start|>{role}\n"), *inner, _text("<|im_end|>\n")]
    blocks.append(_text("<|im_start|>assistant\n"))
    merged = []
    for b in blocks:  # one text block instead of many
        if b["type"] == "text" and merged and merged[-1]["type"] == "text":
            merged[-1] = _text(merged[-1]["text"] + b["text"])
        else:
            merged.append(b)
    return system, merged, schema


def split_calls(text: str) -> tuple[str, list]:
    calls = []
    for n, m in enumerate(CALL.finditer(text)):
        got = json.loads(m[1])
        calls.append({"index": n, "id": f"call_{time.time_ns()}_{n}", "type": "function",
                      "function": {"name": got["name"], "arguments": json.dumps(got.get("arguments") or {})}})
    return CALL.sub("", text).replace("<|im_end|>", "").strip(), calls


MOST = 0.85  # of the account's 5-hour or weekly limit: the rest is for its owner's own work


def used(lines: list) -> float:
    """How much of the account's limits is used up, as the CLI reports it with every answer."""
    for line in reversed(lines):
        if '"rate_limit_event"' in line:
            windows = json.loads(line)["rate_limit_info"].get("unifiedWindows") or {}
            return max([w.get("utilization") or 0.0 for w in windows.values()], default=0.0)
    return 0.0


class Claude:
    def __init__(self, model: str, effort: str, log: str = ""):
        self.model, self.effort, self.log = model, effort, log
        self.cwd = tempfile.mkdtemp(prefix="claude-bridge-")  # an empty folder: nothing of any project in the prompt
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        self.write = threading.Lock()
        self.share, self.asked = 0.0, 0.0

    def __call__(self, system: str, blocks: list, schema: dict | None, gone=lambda: False) -> str:
        if self.share > MOST and time.monotonic() - self.asked < 600:  # look again every 10 minutes
            raise RuntimeError(f"usage limit: {self.share:.0%} of the account's share is used, the tests leave the rest alone")
        self.asked = time.monotonic()
        cmd = ["claude", "-p", "--model", self.model, "--effort", self.effort, "--input-format", "stream-json",
               "--output-format", "stream-json", "--verbose", "--tools", "", "--strict-mcp-config", "--setting-sources", "",
               "--disable-slash-commands", "--no-session-persistence", "--system-prompt", system or " "]
        if schema:
            cmd += ["--json-schema", json.dumps(schema)]
        began = time.monotonic()
        with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as ask:
            ask.write(json.dumps({"type": "user", "message": {"role": "user", "content": blocks}}) + "\n"); ask.seek(0)
            proc = subprocess.Popen(cmd, stdin=ask, stdout=out, stderr=subprocess.STDOUT, cwd=self.cwd, env=self.env)
            while proc.poll() is None:
                if gone():
                    proc.terminate(); proc.wait()
                    raise ConnectionAbortedError
                time.sleep(NAP)
            out.seek(0); lines = out.read().splitlines()
        self.share = used(lines)
        result = next((json.loads(x) for x in reversed(lines) if x.startswith("{") and '"type":"result"' in x), None)
        if not result or result.get("is_error"):
            raise RuntimeError(str((result or {}).get("result") or "\n".join(lines)[-400:]))
        text = json.dumps(result["structured_output"]) if schema and result.get("structured_output") is not None else result.get("result") or ""
        if self.log:
            use = result["usage"]
            with self.write, open(self.log, "a") as fh:
                fh.write(json.dumps({"at": time.time(), "used": self.share, "s": round(time.monotonic() - began, 2), "turns": result["num_turns"], "out": use["output_tokens"],
                                     "in": use["input_tokens"] + use["cache_creation_input_tokens"] + use["cache_read_input_tokens"],
                                     "models": list(result.get("modelUsage") or {}), "text": text}) + "\n")
        return text


def serve(port: int, ask) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_a): pass

        def _gone(self) -> bool:
            if not select.select([self.connection], [], [], 0)[0]:
                return False
            try:
                return self.connection.recv(1, socket.MSG_PEEK) == b""
            except OSError:
                return True

        def _send(self, status: int, kind: str, data: bytes) -> None:
            self.send_response(status); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(data)))
            self.end_headers(); self.wfile.write(data)

        def do_POST(self):
            if "json" not in (self.headers["Content-Type"] or ""):  # a web page cannot send that here without asking first
                return self._send(415, "text/plain", b"JSON only")
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            try:
                text, calls = split_calls(ask(*convert(body), self._gone))
            except ConnectionAbortedError:
                return
            except Exception as exc:  # noqa: BLE001 - the caller gets it as the server's error
                return self._send(500, "application/json", json.dumps({"error": {"message": f"{type(exc).__name__}: {exc}"}}).encode())
            part = {"role": "assistant", "content": text, **({"tool_calls": calls} if calls else {})}
            stop = "tool_calls" if calls else "stop"
            try:
                if body.get("stream"):
                    event = {"choices": [{"index": 0, "delta": part, "finish_reason": stop}]}
                    self._send(200, "text/event-stream", f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n".encode())
                else:
                    self._send(200, "application/json", json.dumps({"choices": [{"index": 0, "message": part, "finish_reason": stop}]}).encode())
            except OSError:
                pass

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    a = sys.argv[1:] + ["8897", "claude-haiku-5-5", "low", ""][len(sys.argv) - 1:]
    serve(int(a[0]), Claude(a[1], a[2], a[3])).serve_forever()
