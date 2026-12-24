"""claude_bridge.py: what FreeFall sends reaches the claude CLI unchanged in meaning, and comes back as an OpenAI answer."""
import http.client, json, threading
import claude_bridge as cb

AGENT = {"model": "x", "messages": [
    {"role": "system", "content": "SYS"},
    {"role": "user", "content": [{"type": "text", "text": "TASK"},
                                 {"type": "video_url", "video_url": {"url": "data:video/jpeg;base64,QQ==,Qg=="}},
                                 {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,Qw=="}}]}],
    "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": {"type": "object"}}}}
TOOL = {"type": "function", "function": {"name": "open_app", "description": "d", "parameters": {"type": "object"}}}


def test_agent_step_keeps_text_frames_and_screenshot_in_order():
    system, blocks, schema = cb.convert(AGENT)
    assert system == "SYS" and schema == {"type": "object"}
    assert [b["type"] for b in blocks] == ["text", "text", "image", "image", "text", "image"]
    assert [b["source"]["data"] for b in blocks if b["type"] == "image"] == ["QQ==", "Qg==", "Qw=="]


def test_tools_and_history_are_written_as_the_local_models_template_does():
    body = {"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "one"},
                         {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "open_app", "arguments": '{"name": "a"}'}}]},
                         {"role": "tool", "tool_call_id": "1", "content": '{"ok": true}'}], "tools": [TOOL]}
    system, blocks, schema = cb.convert(body)
    assert "<tools>" in system and '"open_app"' in system and schema is None
    text = "".join(b["text"] for b in blocks)
    assert "one" in text and '<tool_call>\n{"name": "open_app", "arguments": {"name": "a"}}\n</tool_call>' in text
    assert '<tool_response>\n{"ok": true}\n</tool_response>' in text


def test_tool_calls_are_parsed_and_taken_out_of_the_text():
    text, calls = cb.split_calls('ok\n<tool_call>\n{"name": "open_app", "arguments": {"name": "files"}}\n</tool_call>')
    assert text == "ok" and calls[0]["function"] == {"name": "open_app", "arguments": '{"name": "files"}'}


def test_required_tool_choice_is_told():
    system, _, _ = cb.convert({"messages": [{"role": "user", "content": "x"}], "tools": [TOOL], "tool_choice": "required"})
    assert "must call" in system


def test_no_tools_are_offered_when_the_choice_is_none():
    system, _, _ = cb.convert({"messages": [{"role": "user", "content": "x"}], "tools": [TOOL], "tool_choice": "none"})
    assert "<tools>" not in system


def test_served_as_an_event_stream():
    srv = cb.serve(0, ask=lambda system, blocks, schema, gone: '{"a": 1}')
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1])
    conn.request("POST", "/v1/chat/completions", json.dumps({**AGENT, "stream": True}), {"Content-Type": "application/json"})
    resp = conn.getresponse()
    assert resp.getheader("Content-Type") == "text/event-stream"
    events = [line[6:] for line in resp.read().decode().splitlines() if line.startswith("data: ")]
    assert events[-1] == "[DONE]" and json.loads(events[0])["choices"][0]["delta"]["content"] == '{"a": 1}'
    srv.shutdown()


def test_it_stops_before_the_accounts_limit_is_used_up():
    line = lambda used: json.dumps({"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": used}, "seven_day": {"utilization": 0.1}}}})
    assert cb.used(["noise", line(0.64)]) == 0.64 and cb.used([]) == 0.0
    ask = cb.Claude("m", "low")
    ask.share, ask.asked = 0.9, cb.time.monotonic()
    try:
        ask("s", [], None)
    except RuntimeError as exc:
        assert "usage limit" in str(exc)
    else:
        raise AssertionError("it asked anyway")


def test_a_web_page_cannot_spend_the_quota():
    """A page may send text/plain to any local port without asking; JSON needs a permission nobody gives here."""
    asked = []
    srv = cb.serve(0, ask=lambda *a: asked.append(a) or "x")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1])
    conn.request("POST", "/v1/chat/completions", json.dumps(AGENT), {"Content-Type": "text/plain"})
    assert conn.getresponse().status == 415 and not asked
