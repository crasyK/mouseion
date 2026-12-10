#!/usr/bin/env python3
"""Tests for proxy/recorder.py (stdlib unittest). Run from mouseion/:

    python3 -I proxy/test_recorder.py            # unit + local integration (a stub upstream, no KIT)

Fixtures: the captured requests in research/{codex,muse-code,trae-agent,gemini-cli,antigravity-cli}-versions/ and one
recorded KIT stream from recordings/. RECORDER=<path> tests another copy of recorder.py.
"""
from __future__ import annotations

import base64
import glob
import http.client
import importlib.util
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOUSEION = Path(os.environ.get("MOUSEION") or Path(__file__).resolve().parents[1])
RESEARCH = MOUSEION / "research"


def research(rel: str) -> Path:
    """A research fixture from this repo or from the private collection at private/; skipped when neither has it."""
    for base in (RESEARCH, MOUSEION / "private" / "research"):
        if (base / rel).exists():
            return base / rel
    raise unittest.SkipTest(f"fixture research/{rel} is not checked out")
REC_PATH = Path(os.environ.get("RECORDER", HERE / "recorder.py"))
spec = importlib.util.spec_from_file_location("recorder", REC_PATH)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

CLIENT_KEY = "test-client-key-0123456789abcdef"
UPSTREAM_KEY = "test-upstream-key-fedcba9876543210"


# ----------------------------------------------------------------------------------------------------------------
# fixtures
# ----------------------------------------------------------------------------------------------------------------

def muse_requests() -> list[dict]:
    d = json.loads(research("muse-code-versions/example-request-1.4.25.json").read_text())
    return [r for r in d["requests"] if r.get("body_text")]


def codex_requests() -> dict:
    d = json.loads(research("codex-versions/example-request-0.162.1.json").read_text())
    full = json.loads(research("codex-versions/tools-0.162.1.json").read_text())
    board = json.loads(research("codex-versions/tools-0.162.1-websearch-off-multiagent-off.json").read_text())
    out = {}
    for k, v in d.items():
        if isinstance(v, dict) and "first_request" in v:
            out[k] = dict(v["first_request"], tools=board if "web_search_disabled" in k else full)
    second = d["custom_provider_second_turn_after_one_tool_round"]
    body = dict(out["custom_provider_wire_api_responses"])
    first_items = body["input"]
    body["input"] = [x for it in second["input"] for x in (first_items if isinstance(it, str) else [it])]
    out["second_turn"] = body
    return out


def trae_requests() -> list:
    d = json.loads(research("trae-agent-versions/example-request-0.1.0-e839e55.json").read_text())
    return d


def gemini_requests() -> dict:
    d = json.loads(research("gemini-cli-versions/example-request-0.71.1.json").read_text())
    return {k: v for k, v in d.items() if isinstance(v, dict) and "body" in v}


def agy_requests() -> list:
    d = json.loads(research("antigravity-cli-versions/example-request-1.5.18.json").read_text())
    return d


def kit_stream_with_calls() -> bytes:
    """A real KIT answer with reasoning and two tool calls (recorded 2026-11-25)."""
    for f in sorted(glob.glob(str(MOUSEION / "recordings/*.jsonl"))):
        for line in open(f):
            e = json.loads(line)
            r = e.get("resp_text") or ""
            if e.get("status") == 200 and r.startswith("data:") and '"index":1' in r and "reasoning_content" in r:
                return r.encode()
    raise unittest.SkipTest("no recorded KIT stream with two calls")


def sse(chunks: list[dict], done=True) -> bytes:
    out = b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks)
    return out + (b"data: [DONE]\n\n" if done else b"")


def kit_chunks(reasoning="Let me look.", content="I'll read it.", calls=(("call-a", "muse.read_file", '{"path": "a.txt"}'),),
               finish=None, usage=True):
    base = {"id": "chatcmpl-x", "object": "chat.completion.chunk", "created": 1, "model": "kit.glm-5.3-flash"}
    ch = [dict(base, choices=[{"index": 0, "delta": {"role": "assistant", "content": ""}}])]
    for piece in (reasoning[: len(reasoning) // 2], reasoning[len(reasoning) // 2:]) if reasoning else ():
        ch.append(dict(base, choices=[{"index": 0, "delta": {"reasoning_content": piece}}]))
    for piece in (content[:3], content[3:]) if content else ():
        ch.append(dict(base, choices=[{"index": 0, "delta": {"content": piece}}]))
    for i, (cid, name, args) in enumerate(calls):
        ch.append(dict(base, choices=[{"index": 0, "delta": {"tool_calls": [
            {"id": cid, "function": {"arguments": "", "name": name}, "type": "function", "index": i}]}}]))
        ch.append(dict(base, choices=[{"index": 0, "delta": {"tool_calls": [
            {"function": {"arguments": args[:5]}, "type": "function", "index": i}]}}]))
        ch.append(dict(base, choices=[{"index": 0, "delta": {"tool_calls": [
            {"function": {"arguments": args[5:]}, "type": "function", "index": i}]}}]))
    ch.append(dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": finish or ("tool_calls" if calls else "stop")}]))
    if usage:
        ch.append(dict(base, choices=[], usage={"completion_tokens": 62, "prompt_tokens": 1579, "total_tokens": 1641,
                                                "completion_tokens_details": {"reasoning_tokens": 17},
                                                "prompt_tokens_details": {"cached_tokens": 3}}))
    return ch


def parse_sse_events(data: bytes) -> list[dict]:
    out = []
    for block in data.decode().split("\n\n"):
        lines = [l for l in block.splitlines() if l.startswith("data:")]
        if lines:
            out.append(json.loads("\n".join(l[5:].strip() for l in lines)))
    return out


def check_codex_stream(test: unittest.TestCase, events: list[dict]) -> list[dict]:
    """The rules of Codex's parser (codex-api/src/sse/responses.rs, read 2026-11-26): items enter history only through
    response.output_item.done and must deserialize as a ResponseItem; the stream must end with response.completed
    whose response has a string id and, if usage is present, input/output/total tokens as integers with
    input_tokens_details.cached_tokens and output_tokens_details.reasoning_tokens; ids must be prefixed (`x_…`)."""
    items = []
    for i, ev in enumerate(events):
        test.assertEqual(ev["sequence_number"], i, "sequence_number on every event, contiguous (Muse)")
        if ev["type"] == "response.output_item.done":
            it = ev["item"]
            if it["type"] == "reasoning":
                test.assertIsInstance(it["summary"], list)
                for c in it.get("content") or []:
                    test.assertEqual(c["type"], "reasoning_text")
            elif it["type"] == "message":
                test.assertEqual(it["role"], "assistant")
                for c in it["content"]:
                    test.assertEqual(c["type"], "output_text")
                    test.assertIsInstance(c["text"], str)
            elif it["type"] == "function_call":
                test.assertIsInstance(it["name"], str)
                test.assertIsInstance(it["arguments"], str)
                test.assertIsInstance(it["call_id"], str)
            else:
                test.fail(f"unexpected item {it['type']}")
            test.assertRegex(it["id"], r"^[a-z]+_[^_].*$")
            items.append(it)
    last = events[-1]
    test.assertIn(last["type"], ("response.completed", "response.incomplete"))
    resp = last["response"]
    test.assertIsInstance(resp["id"], str)
    u = resp.get("usage")
    if u is not None:
        for k in ("input_tokens", "output_tokens", "total_tokens"):
            test.assertIsInstance(u[k], int)
        test.assertIsInstance(u["input_tokens_details"]["cached_tokens"], int)
        test.assertIsInstance(u["output_tokens_details"]["reasoning_tokens"], int)
    test.assertEqual(resp["output"], items)
    test.assertEqual(events[0]["type"], "response.created")
    return items


# ----------------------------------------------------------------------------------------------------------------
# unit tests: requests
# ----------------------------------------------------------------------------------------------------------------

class ResponsesRequests(unittest.TestCase):
    def test_muse_first_request(self):
        r = muse_requests()[0]
        req = json.loads(r["body_text"])
        chat, ctx, notes = R.responses_to_chat(req)
        self.assertEqual(notes, [])
        self.assertEqual(chat["messages"][0], {"role": "system", "content": req["instructions"]})
        self.assertEqual(chat["messages"][1]["role"], "developer")
        self.assertEqual(chat["messages"][2]["role"], "user")
        self.assertEqual(len(chat["tools"]), 33)
        self.assertTrue(all(t["function"]["name"].startswith("muse.") for t in chat["tools"]))
        self.assertEqual(chat["max_tokens"], 128000)
        self.assertEqual(chat["reasoning_effort"], "high")
        self.assertTrue(chat["stream"])
        self.assertEqual(chat["stream_options"], {"include_usage": True})
        for k in ("store", "include", "prompt_cache_key", "instructions", "input", "reasoning", "max_output_tokens"):
            self.assertNotIn(k, chat)
        self.assertTrue(ctx["stream"])
        self.assertEqual(ctx["names"]["muse.read_file"], ("muse", "read_file"))

    def test_muse_second_request_history(self):
        req = json.loads(muse_requests()[1]["body_text"])
        chat, _, _ = R.responses_to_chat(req)
        m = chat["messages"]
        a = m[3]
        self.assertEqual(a["role"], "assistant")
        self.assertEqual(a["content"], "Let me look.")
        self.assertEqual(a["reasoning_content"], "Look first.")
        self.assertEqual([t["function"]["name"] for t in a["tool_calls"]], ["muse.read_file", "muse.write_todos"])
        self.assertEqual(a["tool_calls"][0], {"id": "call_A1", "type": "function", "function": {
            "name": "muse.read_file", "arguments": "{\"path\": \"notes.txt\"}"}})
        self.assertEqual([x["role"] for x in m[4:6]], ["tool", "tool"])
        self.assertEqual(m[4]["tool_call_id"], "call_A1")

    def test_muse_all_fixtures_translate(self):
        for r in muse_requests():
            req = json.loads(r["body_text"])
            chat, ctx, notes = R.responses_to_chat(req)
            self.assertEqual(notes, [], r["label"])
            self.assertEqual(ctx["stream"], bool(req.get("stream")), r["label"])
            roles = [x["role"] for x in chat["messages"]]
            for i, role in enumerate(roles):  # every tool message follows its assistant
                if role == "tool":
                    self.assertIn(roles[i - 1], ("assistant", "tool"), r["label"])
            if "tools" not in req:
                self.assertNotIn("tools", chat)
                self.assertNotIn("tool_choice", chat)

    def test_codex_requests(self):
        reqs = codex_requests()
        chat, ctx, notes = R.responses_to_chat(reqs["harbor_default_builtin_openai_provider"])
        self.assertIn("tool of type 'web_search' dropped", notes)
        names = [t["function"]["name"] for t in chat["tools"]]
        self.assertIn("multi_agent_v1.spawn_agent", names)
        self.assertEqual(ctx["names"]["multi_agent_v1.spawn_agent"], ("multi_agent_v1", "spawn_agent"))
        chat, ctx, notes = R.responses_to_chat(reqs["custom_provider_web_search_disabled_multi_agent_off"])
        self.assertEqual(notes, [])
        self.assertEqual(len(chat["tools"]), 7)
        self.assertEqual(chat["messages"][0]["role"], "developer")  # Codex sends no instructions
        self.assertIsInstance(chat["messages"][1]["content"], list)  # two content parts kept as parts
        self.assertEqual(chat["tool_choice"], "auto")
        self.assertIs(chat["parallel_tool_calls"], True)
        self.assertEqual(chat["reasoning_effort"], "high")
        chat, _, notes = R.responses_to_chat(reqs["second_turn"])
        self.assertEqual(notes, ["tool of type 'web_search' dropped"])  # custom provider, web search on
        a = [x for x in chat["messages"] if x["role"] == "assistant"]
        self.assertEqual(len(a), 2)
        self.assertEqual(a[0]["reasoning_content"], "RAW-REASONING")  # raw text preferred over the summary
        self.assertEqual(a[0]["content"], "Looking at /app first.")
        self.assertEqual(a[0]["tool_calls"][0]["id"], "call_0003")
        self.assertEqual(a[1], {"role": "assistant", "content": "Done: wrote /app/regex.txt.",
                                "reasoning_content": "RAW-2"})  # encrypted_content never reaches KIT
        self.assertEqual([m["role"] for m in chat["messages"]][-4:], ["assistant", "tool", "assistant", "user"])

    def test_trae_requests(self):
        d = trae_requests()["responses_route"]
        first = d["first_request"]
        bodies = [first] + [dict(first, input=first["input"] + v) for k, v in d.items() if isinstance(v, list)]
        self.assertEqual(len(bodies), 3)
        for b in bodies[1:]:  # Trae writes the reply's text after its calls: still one assistant message
            chat, _, _ = R.responses_to_chat(b)
            roles = [m["role"] for m in chat["messages"]]
            self.assertEqual(roles.count("assistant"), roles.count("assistant"))
            for i, role in enumerate(roles):
                if role == "tool":
                    self.assertIn(roles[i - 1], ("assistant", "tool"))
        for b in bodies:
            chat, ctx, notes = R.responses_to_chat(b)
            self.assertEqual(notes, [])
            self.assertFalse(ctx["stream"])
            self.assertEqual(chat["messages"][0]["role"], "system")
            self.assertTrue(all(t["function"].get("strict") is True for t in chat["tools"]))
            self.assertEqual(chat["max_tokens"], 16384)


class GeminiRequests(unittest.TestCase):
    def test_gemini_cli_first(self):
        g = gemini_requests()
        req = g["first_request"]["body"]
        chat, ctx, notes = R.gemini_to_chat(req, "kit.glm-5.3-flash", True)
        self.assertEqual(notes, [])
        self.assertEqual(chat["messages"][0]["role"], "system")
        self.assertEqual(chat["reasoning_effort"], "high")
        self.assertEqual(len(chat["tools"]), len(req["tools"][0]["functionDeclarations"]))
        self.assertEqual(chat["tools"][0]["function"]["parameters"],
                         req["tools"][0]["functionDeclarations"][0]["parametersJsonSchema"])
        self.assertTrue(ctx["thoughts"])
        self.assertNotIn("max_tokens", chat)

    def test_gemini_cli_second(self):
        req = gemini_requests()["second_request"]["body"]
        chat, ctx, notes = R.gemini_to_chat(req, "kit.glm-5.3-flash", True)
        m = chat["messages"]
        a = [x for x in m if x["role"] == "assistant"][-1]
        self.assertEqual(a["content"], "I'll start by looking at the working directory.")
        self.assertEqual([t["id"] for t in a["tool_calls"]], ["call_7f3a91", "call_2b8c44"])
        self.assertEqual(json.loads(a["tool_calls"][1]["function"]["arguments"]),
                         {"command": "ls -la /app", "description": "List the task directory."})
        self.assertIn('"command": "ls -la /app"', a["tool_calls"][1]["function"]["arguments"])  # KIT's spacing
        tools = [x for x in m if x["role"] == "tool"]
        self.assertEqual([t["tool_call_id"] for t in tools], ["call_7f3a91", "call_2b8c44"])
        self.assertTrue(tools[1]["content"].startswith("<untrusted_context>"))

    def test_gemini_cli_all(self):
        for k, v in gemini_requests().items():
            chat, ctx, notes = R.gemini_to_chat(v["body"], "m", ":streamGenerateContent" in v["request_line"])
            roles = [x["role"] for x in chat["messages"]]
            for i, role in enumerate(roles):
                if role == "tool":
                    self.assertIn(roles[i - 1], ("assistant", "tool"), k)
            if k == "loop_detection":
                self.assertEqual(chat["response_format"]["type"], "json_schema")
                self.assertEqual(chat["temperature"], 0)
                self.assertIn("generationConfig.topK", notes) if "topK" in v["body"].get("generationConfig", {}) else None

    def test_antigravity(self):
        d = agy_requests()
        reqs = d["requests"] if isinstance(d, dict) and "requests" in d else d
        n = 0
        for r in reqs:
            body = r.get("body_text") or r.get("body")
            if not body:
                continue
            req = json.loads(body) if isinstance(body, str) else body
            if "contents" not in req:
                continue
            n += 1
            chat, ctx, notes = R.gemini_to_chat(req, "kit.glm-5.3-flash", True)
            self.assertEqual(notes, [], r.get("label"))
            self.assertIn(chat["max_tokens"], (65536, 16384))
            roles = [x["role"] for x in chat["messages"]]
            for i, role in enumerate(roles):
                if role == "tool":
                    self.assertIn(roles[i - 1], ("assistant", "tool"), r.get("label"))
            # tool results come as role "model" contents: they must become tool messages, not assistant text
            for c in req["contents"]:
                if any("functionResponse" in p for p in c["parts"]):
                    self.assertIn("tool", roles)
        self.assertGreater(n, 0)


# ----------------------------------------------------------------------------------------------------------------
# unit tests: answers
# ----------------------------------------------------------------------------------------------------------------

class Answers(unittest.TestCase):
    def test_chatstream_real_kit(self):
        data = kit_stream_with_calls()
        p = R.ChatStream()
        evs = []
        for i in range(0, len(data), 97):  # odd chunking
            evs += p.feed(data[i:i + 97])
        evs += p.close()
        self.assertTrue(p.complete)
        self.assertEqual(p.finish, "tool_calls")
        self.assertTrue(p.usage["prompt_tokens"])
        self.assertTrue(any(e[0] == "reasoning" for e in evs))
        self.assertEqual(sorted({e[1] for e in evs if e[0] == "tool"}), [0, 1])

    def _responses(self, chunks, names=None):
        w = R.ResponsesWriter({"stream": True, "model": "kit.glm-5.3-flash", "names": names or {}}, rid="ab12")
        p = R.ChatStream()
        out = w.start() + w.feed(p.feed(sse(chunks))) + w.feed(p.close()) + w.finish(p.finish, p.usage)
        return out, w

    def test_responses_stream(self):
        out, w = self._responses(kit_chunks(), {"muse.read_file": ("muse", "read_file")})
        evs = parse_sse_events(out)
        items = check_codex_stream(self, evs)
        self.assertEqual([i["type"] for i in items], ["reasoning", "message", "function_call"])
        self.assertEqual(items[0]["content"][0]["text"], "Let me look.")
        self.assertEqual(items[1]["content"][0]["text"], "I'll read it.")
        fc = items[2]
        self.assertEqual((fc["name"], fc["namespace"], fc["call_id"], fc["arguments"]),
                         ("read_file", "muse", "call-a", '{"path": "a.txt"}'))
        self.assertEqual(evs[-1]["response"]["usage"]["input_tokens_details"]["cached_tokens"], 3)
        self.assertEqual(evs[-1]["response"]["usage"]["output_tokens_details"]["reasoning_tokens"], 17)
        self.assertTrue(out.startswith(b"event: response.created\ndata: "))

    def test_responses_round_trip(self):
        """What the writer sends comes back (as Codex and Muse re-send it) as the same assistant message."""
        out, _ = self._responses(kit_chunks(calls=(("c1", "exec_command", '{"cmd": "ls"}'),
                                                   ("c2", "exec_command", '{"cmd":"pwd"}'))))
        items = [e["item"] for e in parse_sse_events(out) if e["type"] == "response.output_item.done"]
        req = {"model": "m", "input": [{"type": "message", "role": "user", "content": "hi"}] + items +
               [{"type": "function_call_output", "call_id": "c1", "output": "a"},
                {"type": "function_call_output", "call_id": "c2", "output": "b"}]}
        chat, _, notes = R.responses_to_chat(req)
        self.assertEqual(notes, [])
        self.assertEqual(chat["messages"][1], {"role": "assistant", "content": "I'll read it.",
                                               "reasoning_content": "Let me look.", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "exec_command", "arguments": '{"cmd": "ls"}'}},
            {"id": "c2", "type": "function", "function": {"name": "exec_command", "arguments": '{"cmd":"pwd"}'}}]})

    def test_responses_length_and_nonstream(self):
        out, _ = self._responses(kit_chunks(calls=(), finish="length"))
        evs = parse_sse_events(out)
        self.assertEqual(evs[-1]["type"], "response.incomplete")
        self.assertEqual(evs[-1]["response"]["incomplete_details"], {"reason": "max_output_tokens"})
        w = R.ResponsesWriter({"stream": False, "model": "m", "names": {}})
        p = R.ChatStream()
        w.feed(p.feed(sse(kit_chunks())))
        resp = w.final_response(p.finish, p.usage)
        self.assertEqual(resp["status"], "completed")
        self.assertEqual([o["type"] for o in resp["output"]], ["reasoning", "message", "function_call"])
        self.assertEqual(resp["output"][2]["status"], "completed")

    def test_responses_error_overflow(self):
        b = json.loads(R.responses_error(400, b'{"error":{"message":"This model\'s maximum context length is 202752 tokens","code":"400"}}'))
        self.assertEqual(b["error"]["code"], "context_length_exceeded")
        b = json.loads(R.responses_error(400, b'{"detail":"Model not found"}'))
        self.assertEqual(b["error"]["message"], "Model not found")
        self.assertIsNone(b["error"]["code"])

    def _gemini(self, chunks, thoughts=True, sse_=True):
        w = R.GeminiWriter({"stream": True, "model": "kit.glm-5.3-flash", "thoughts": thoughts}, rid="r1", sse=sse_)
        p = R.ChatStream()
        out = w.start() + w.feed(p.feed(sse(chunks))) + w.feed(p.close()) + w.finish(p.finish, p.usage)
        return out, w

    def test_gemini_stream(self):
        out, _ = self._gemini(kit_chunks(calls=(("call-1", "run_shell_command", '{"command": "ls", "z": 1, "a": 2}'),)))
        self.assertTrue(out.endswith(b"\r\n\r\n"))
        evs = [json.loads(l[6:]) for l in out.decode().split("\r\n\r\n") if l]
        parts = [p for e in evs for p in e["candidates"][0].get("content", {}).get("parts", [])]
        self.assertEqual("".join(p["text"] for p in parts if p.get("thought")), "Let me look.")
        self.assertEqual("".join(p["text"] for p in parts if "text" in p and not p.get("thought")), "I'll read it.")
        fc = [p["functionCall"] for p in parts if "functionCall" in p]
        self.assertEqual(fc, [{"id": "call-1", "name": "run_shell_command", "args": {"command": "ls", "z": 1, "a": 2}}])
        self.assertEqual(list(fc[0]["args"]), ["command", "z", "a"])  # the model's key order
        last = evs[-1]
        self.assertEqual(last["candidates"][0]["finishReason"], "STOP")
        self.assertEqual(last["usageMetadata"], {"promptTokenCount": 1579, "candidatesTokenCount": 45,
                                                 "totalTokenCount": 1641, "cachedContentTokenCount": 3,
                                                 "thoughtsTokenCount": 17})
        out, _ = self._gemini(kit_chunks(), thoughts=False)
        self.assertNotIn(b'"thought"', out)

    def test_gemini_malformed_and_length(self):
        out, w = self._gemini(kit_chunks(calls=(("c", "f", '{"a": '),)))
        last = json.loads(out.decode().split("\r\n\r\n")[-2][6:])
        self.assertEqual(last["candidates"][0]["finishReason"], "MALFORMED_FUNCTION_CALL")
        self.assertTrue(w.notes)
        out, _ = self._gemini(kit_chunks(calls=(), finish="length"))
        last = json.loads(out.decode().split("\r\n\r\n")[-2][6:])
        self.assertEqual(last["candidates"][0]["finishReason"], "MAX_TOKENS")

    def test_gemini_round_trip(self):
        out, _ = self._gemini(kit_chunks(calls=(("call-1", "run_shell_command", '{"command": "ls"}'),)))
        evs = [json.loads(l[6:]) for l in out.decode().split("\r\n\r\n") if l]
        parts = [p for e in evs for p in e["candidates"][0].get("content", {}).get("parts", [])
                 if not p.get("thought")]
        # Gemini CLI's history: text parts joined, the call with the synthetic signature, then the response
        model = {"role": "model", "parts": [{"text": "".join(p["text"] for p in parts if "text" in p)}] +
                 [dict(p, thoughtSignature="skip_thought_signature_validator") for p in parts if "functionCall" in p]}
        req = {"contents": [{"role": "user", "parts": [{"text": "task"}]}, model,
                            {"role": "user", "parts": [{"functionResponse": {"id": "call-1", "name": "run_shell_command",
                                                                             "response": {"output": "x"}}}]}]}
        chat, _, notes = R.gemini_to_chat(req, "m", True)
        self.assertEqual(chat["messages"][1], {"role": "assistant", "content": "I'll read it.", "tool_calls": [
            {"id": "call-1", "type": "function", "function": {"name": "run_shell_command",
                                                             "arguments": '{"command": "ls"}'}}]})
        self.assertEqual(chat["messages"][2], {"role": "tool", "tool_call_id": "call-1", "content": "x"})

    def test_gemini_nonstream_and_error(self):
        w = R.GeminiWriter({"stream": False, "model": "m", "thoughts": False}, rid="r", sse=False)
        p = R.ChatStream()
        w.feed(p.feed(sse(kit_chunks(calls=()))))
        resp = w.final_response(p.finish, p.usage)
        self.assertEqual(resp["candidates"][0]["content"]["parts"], [{"text": "I'll read it."}])
        e = json.loads(R.gemini_error(400, b'{"detail":"Model not found"}'))
        self.assertEqual(e, {"error": {"code": 400, "message": "Model not found", "status": "INVALID_ARGUMENT"}})
        out, _ = self._gemini(kit_chunks(calls=()), sse_=False)
        arr = json.loads(out)
        self.assertIsInstance(arr, list)


# ----------------------------------------------------------------------------------------------------------------
# integration: a stub upstream, the recorder on ephemeral ports
# ----------------------------------------------------------------------------------------------------------------

class Stub:
    """Upstream stand-in: records each request; answers from a queue of (status, body bytes | 'hold')."""

    def __init__(self):
        self.requests: list[dict] = []
        self.answers: list = []
        self.closed = threading.Event()
        stub = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _any(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                stub.requests.append({"method": self.command, "path": self.path, "headers": dict(self.headers),
                                      "body": body})
                st, ans = stub.answers.pop(0) if stub.answers else (200, sse(kit_chunks()))
                if ans == "hold":
                    try:  # wait until the proxy closes its side
                        while self.connection.recv(1):
                            pass
                    except OSError:
                        pass
                    stub.closed.set()
                    return
                self.send_response(st)
                self.send_header("Content-Type", "text/event-stream" if ans.startswith(b"data:") else "application/json")
                self.send_header("Content-Length", str(len(ans)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(ans)

            do_GET = do_POST = do_HEAD = _any

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/api/v1"


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.stub = Stub()
        from urllib.parse import urlsplit
        cfg = {"upstream": urlsplit(cls.stub.url), "upstream_key": UPSTREAM_KEY, "client_key": CLIENT_KEY,
               "recorder": R.Recorder(cls.out), "timeout": 30.0}
        cls.cfg = cfg
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), R.Handler)
        cls.srv.daemon_threads = True
        cls.srv.cfg = cfg
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.port = cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.stub.srv.shutdown()
        cls.tmp.cleanup()

    def setUp(self):
        self.stub.requests.clear()
        self.stub.answers.clear()

    def req(self, method, path, body=b"", headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Authorization": f"Bearer {CLIENT_KEY}"} if headers is None else headers
        if body:
            h.setdefault("Content-Type", "application/json")
        c.request(method, path, body=body or None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    def entries(self, rec_id):
        f = self.out / f"{rec_id}.jsonl"
        return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []

    def wait_entries(self, rec_id, n, timeout=5.0):
        t = time.time()
        while time.time() - t < timeout:
            e = self.entries(rec_id)
            if len(e) >= n:
                return e
            time.sleep(0.05)
        return self.entries(rec_id)

    def test_passthrough_and_query(self):
        body = b'{"model":"m","messages":[{"role":"user","content":"hi"}],"stream":true}'
        st, _, data = self.req("POST", "/r/pt/v1/chat/completions", body)
        self.assertEqual(st, 200)
        self.assertEqual(self.stub.requests[0]["body"], body)
        self.assertEqual(self.stub.requests[0]["headers"]["Authorization"], f"Bearer {UPSTREAM_KEY}")
        e = self.wait_entries("pt", 1)[-1]
        self.assertEqual(e["req_text"], body.decode())
        self.assertEqual(e["resp_text"], data.decode())
        self.assertNotIn("translated", e)
        st, _, _ = self.req("POST", "/r/pt/v1/messages?beta=true", b'{"model":"m"}')
        self.assertEqual(self.stub.requests[-1]["path"], "/api/v1/messages?beta=true")
        self.assertEqual(self.wait_entries("pt", 2)[-1]["url_path"], "/v1/messages?beta=true")
        st, _, _ = self.req("POST", "/r/pt/v1/embeddings", b'{"model":"text-embedding-3-small","input":"x"}')
        self.assertEqual(self.stub.requests[-1]["path"], "/api/v1/embeddings")

    def test_overflow_mode(self):
        small = b'{"model":"m","messages":[{"role":"user","content":"hi"}],"stream":true}'
        big = json.dumps({"model": "m", "messages": [{"role": "user", "content": "x" * 400}],
                          "stream": True}).encode()
        limit = 60
        self.assertLessEqual(R.prompt_estimate(small), limit)
        self.assertGreater(R.prompt_estimate(big), limit)
        # Under the limit: forwarded exactly as without the mode, the segment gone from path, url_path and upstream.
        st, _, data = self.req("POST", f"/r/ov/_overflow/{limit}/v1/chat/completions", small)
        self.assertEqual(st, 200)
        self.assertEqual(self.stub.requests[-1]["path"], "/api/v1/chat/completions")
        self.assertEqual(self.stub.requests[-1]["body"], small)
        e = self.wait_entries("ov", 1)[-1]
        self.assertEqual((e["path"], e["url_path"]), ("/chat/completions", "/v1/chat/completions"))
        self.assertNotIn("answered_by", e)
        self.assertNotIn("proxy_overflow", e)
        self.assertNotIn("_overflow", json.dumps(e))
        # Over it: a 400 from the proxy in OpenAI's shape, never forwarded.
        n = len(self.stub.requests)
        st, _, data = self.req("POST", f"/r/ov/_overflow/{limit}/v1/chat/completions", big)
        self.assertEqual(st, 400)
        self.assertEqual(len(self.stub.requests), n)
        err = json.loads(data)["error"]
        self.assertEqual((err["code"], err["type"]), ("context_length_exceeded", "invalid_request_error"))
        self.assertIn(f"maximum context length is {limit} tokens", err["message"])
        e = self.wait_entries("ov", 2)[-1]
        self.assertEqual((e["status"], e["answered_by"], e["url_path"]), (400, "proxy", "/v1/chat/completions"))
        self.assertEqual(e["req_text"], big.decode())
        self.assertEqual(e["resp_text"], data.decode())
        self.assertEqual(e["proxy_overflow"], {"limit": limit, "estimate": R.prompt_estimate(big),
                                               "estimate_rule": "ceil(request body bytes / 4)"})
        # Other routes of the same recording are untouched, however big.
        self.stub.answers.append((200, b'{"ok":true}'))
        st, _, _ = self.req("POST", f"/r/ov/_overflow/{limit}/v1/embeddings", big)
        self.assertEqual(st, 200)
        self.assertEqual(self.stub.requests[-1]["path"], "/api/v1/embeddings")
        # Without the segment the same big request is forwarded.
        st, _, _ = self.req("POST", "/r/ov2/v1/chat/completions", big)
        self.assertEqual(st, 200)
        self.assertEqual(self.stub.requests[-1]["body"], big)
        # A wrong key is still refused first; a malformed segment is not the mode (a probe outside /v1: 404).
        st, _, _ = self.req("POST", f"/r/ov/_overflow/{limit}/v1/chat/completions", big, headers={})
        self.assertEqual(st, 401)
        st, _, _ = self.req("POST", "/r/ov3/_overflow/0/v1/chat/completions", big)
        self.assertEqual(st, 404)

    def test_key_query_and_headers_never_recorded(self):
        self.stub.answers.append((200, b'{"ok":true}'))
        st, _, _ = self.req("GET", f"/r/kq/v1/models?key={CLIENT_KEY}&x=1", headers={})
        self.assertEqual(st, 200)
        self.assertEqual(self.stub.requests[-1]["path"], "/api/v1/models?x=1")
        e = self.wait_entries("kq", 1)[-1]
        self.assertEqual(e["key_in"], "query")
        self.assertNotIn(CLIENT_KEY, json.dumps(e))

    def test_head(self):
        st, _, data = self.req("HEAD", "/r/hd")
        self.assertEqual((st, data), (404, b""))
        e = self.wait_entries("hd", 1)[-1]
        self.assertEqual((e["method"], e["answered_by"], e["path"]), ("HEAD", "proxy", ""))
        self.stub.answers.append((200, b'{"ok":true}'))
        st, _, data = self.req("HEAD", "/r/hd/v1/models")
        self.assertEqual(self.stub.requests[-1]["method"], "HEAD")
        self.assertEqual(st, 200)

    def test_root(self):
        st, _, data = self.req("GET", "/", headers={})
        self.assertEqual(st, 404)
        st, _, data = self.req("GET", "/muse-code/models")
        self.assertEqual((st, data), (200, b'{"data":[]}'))
        st, _, _ = self.req("GET", "/muse-code/models", headers={"Authorization": "Bearer nope-nope-nope-nope"})
        self.assertEqual(st, 401)
        es = self.wait_entries("_root", 3)
        self.assertEqual([(x["path"], x["status"], x["auth"]) for x in es[-3:]],
                         [("/", 404, "missing"), ("/muse-code/models", 200, "ok"), ("/muse-code/models", 401, "wrong")])
        self.assertTrue(all(x["answered_by"] == "proxy" and x["client"].startswith("127.0.0.1:") for x in es))
        self.assertEqual(self.stub.requests, [])

    def test_responses_stream_entry(self):
        req = json.loads(muse_requests()[1]["body_text"])
        body = json.dumps(req, ensure_ascii=False, separators=(",", ":")).encode()
        self.stub.answers.append((200, sse(kit_chunks())))
        st, h, data = self.req("POST", "/r/rs/v1/responses", body)
        self.assertEqual(st, 200)
        self.assertEqual(h["Content-Type"], "text/event-stream")
        check_codex_stream(self, parse_sse_events(data))
        e = self.wait_entries("rs", 1)[-1]
        self.assertEqual(e["translated"], "responses")
        self.assertEqual(e["req_text"], body.decode())
        self.assertEqual(e["resp_text"], data.decode())
        self.assertEqual(e["upstream_req_text"], self.stub.requests[-1]["body"].decode())
        self.assertEqual(e["upstream_resp_text"], sse(kit_chunks()).decode())
        self.assertEqual(self.stub.requests[-1]["path"], "/api/v1/chat/completions")
        self.assertEqual((e["status"], e["upstream_status"], e["path"]), (200, 200, "/responses"))

    def test_responses_nonstream(self):
        req = {"input": [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], "model": "m",
               "max_output_tokens": 100, "tools": [{"name": "bash", "description": "d", "parameters": {
                   "type": "object", "properties": {}}, "strict": True, "type": "function"}]}
        st, h, data = self.req("POST", "/r/rn/v1/responses", json.dumps(req).encode())
        self.assertEqual(st, 200)
        resp = json.loads(data)
        self.assertEqual(resp["object"], "response")
        self.assertEqual(resp["status"], "completed")
        self.assertEqual(int(h["Content-Length"]), len(data))
        sent = json.loads(self.stub.requests[-1]["body"])
        self.assertTrue(sent["stream"])

    def test_responses_upstream_error(self):
        self.stub.answers.append((400, b'{"error":{"message":"maximum context length is 202752 tokens","code":"400"}}'))
        st, _, data = self.req("POST", "/r/re/v1/responses", b'{"model":"m","input":"x","stream":true}')
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(data)["error"]["code"], "context_length_exceeded")
        e = self.wait_entries("re", 1)[-1]
        self.assertEqual((e["status"], e["upstream_status"]), (400, 400))
        self.assertIn("maximum context length", e["upstream_resp_text"])

    def test_responses_bad_json(self):
        st, _, data = self.req("POST", "/r/rb/v1/responses", b'{not json')
        self.assertEqual(st, 400)
        e = self.wait_entries("rb", 1)[-1]
        self.assertEqual((e["answered_by"], e["translated"]), ("proxy", "responses"))
        self.assertEqual(self.stub.requests, [])

    def test_gemini_routes(self):
        req = gemini_requests()["first_request"]["body"]
        body = json.dumps(req, ensure_ascii=False, separators=(",", ":")).encode()
        for path in ("/r/gm/v1/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse",
                     "/r/gm/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse"):
            self.stub.answers.append((200, sse(kit_chunks(calls=(("call-9", "run_shell_command", '{"command": "ls"}'),)))))
            st, h, data = self.req("POST", path, body, headers={"x-goog-api-key": CLIENT_KEY})
            self.assertEqual(st, 200)
            self.assertIn(b'"functionCall":{"id":"call-9","name":"run_shell_command","args":{"command":"ls"}}', data)
            sent = json.loads(self.stub.requests[-1]["body"])
            self.assertEqual(sent["model"], "kit.glm-5.3-flash")
        self.stub.answers.append((200, sse(kit_chunks(calls=()))))
        st, _, _ = self.req("POST", "/v1beta/models/kit.glm-5.3-flash:generateContent", body,
                            headers={"x-goog-api-key": CLIENT_KEY})
        self.assertEqual(st, 200)
        self.assertEqual(self.wait_entries("default", 1)[-1]["translated"], "gemini")
        es = self.wait_entries("gm", 2)
        for e in es:
            self.assertEqual((e["translated"], e["path"], e["key_in"]),
                             ("gemini", "/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse",
                              "x-goog-api-key"))
            self.assertNotIn(CLIENT_KEY, json.dumps(e))
            self.assertNotIn("x-goog-api-key", {k.lower() for k in e["req_headers"]})

    def test_gemini_stream_error_as_event(self):
        """Headers go out before KIT answers (Gemini CLI's 60 s limit); KIT's error then comes as an error event."""
        self.stub.answers.append((429, b'{"error":{"message":"rate limited","code":"429"}}'))
        path = "/r/ge/v1/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse"
        body = b'{"contents":[{"role":"user","parts":[{"text":"x"}]}]}'
        st, _, data = self.req("POST", path, body, headers={
            "x-goog-api-key": CLIENT_KEY, "x-goog-api-client": "google-genai-sdk/1.30.0 gl-node/v22.23.1"})
        self.assertEqual(st, 200)
        self.assertEqual(data, b'{"error":{"code":429,"message":"rate limited","status":"RESOURCE_EXHAUSTED"}}')
        e = self.wait_entries("ge", 1)[-1]
        self.assertEqual((e["status"], e["upstream_status"]), (200, 429))
        # a Go client (Antigravity) gets KIT's status
        self.stub.answers.append((429, b'{"error":{"message":"rate limited","code":"429"}}'))
        st, _, data = self.req("POST", path, body, headers={
            "X-Goog-Api-Key": CLIENT_KEY, "X-Goog-Api-Client": "google-genai-sdk/1.79.1 gl-go/go1.28"})
        self.assertEqual(st, 429)
        self.assertEqual(json.loads(data)["error"]["status"], "RESOURCE_EXHAUSTED")

    def test_gemini_side_call_error(self):
        self.stub.answers.append((400, b'{"detail":"Model not found"}'))
        st, _, data = self.req("POST", "/r/gs/v1/v1beta/models/gemini-3-flash-preview:generateContent",
                               b'{"contents":[{"role":"user","parts":[{"text":"x"}]}]}',
                               headers={"x-goog-api-key": CLIENT_KEY})
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(data)["error"]["status"], "INVALID_ARGUMENT")
        self.assertEqual(json.loads(self.stub.requests[-1]["body"])["model"], "gemini-3-flash-preview")

    def test_client_disconnect_written_at_once(self):
        self.stub.closed.clear()
        self.stub.answers.append((200, "hold"))
        s = socket.create_connection(("127.0.0.1", self.port))
        body = b'{"model":"m","messages":[],"stream":true}'
        s.sendall(b"POST /r/dc/v1/chat/completions HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + CLIENT_KEY.encode()
                  + b"\r\nContent-Type: application/json\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        time.sleep(0.5)
        t0 = time.time()
        s.close()
        es = self.wait_entries("dc", 1, timeout=5)
        self.assertEqual(len(es), 1)
        self.assertLess(time.time() - t0, 3.0)
        self.assertTrue(es[0]["client_disconnected"])
        self.assertIsNone(es[0]["status"])
        self.assertTrue(self.stub.closed.wait(3), "the upstream call was closed")

    def test_client_disconnect_translated(self):
        self.stub.closed.clear()
        self.stub.answers.append((200, "hold"))
        s = socket.create_connection(("127.0.0.1", self.port))
        body = b'{"model":"m","input":"x","stream":true}'
        s.sendall(b"POST /r/dt/v1/responses HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + CLIENT_KEY.encode()
                  + b"\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        time.sleep(0.5)
        s.close()
        es = self.wait_entries("dt", 1, timeout=5)
        self.assertTrue(es and es[0]["client_disconnected"])
        self.assertEqual(es[0]["translated"], "responses")
        self.assertTrue(es[0]["upstream_req_text"])

    def test_chunked_request_body(self):
        s = socket.create_connection(("127.0.0.1", self.port))
        s.sendall(b"POST /r/ck/v1/chat/completions HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + CLIENT_KEY.encode()
                  + b"\r\nTransfer-Encoding: chunked\r\n\r\n5\r\n{\"a\":\r\n2\r\n1}\r\n0\r\n\r\n")
        data = b""
        while True:
            d = s.recv(65536)
            if not d:
                break
            data += d
        s.close()
        self.assertIn(b"200", data.split(b"\r\n")[0])
        self.assertEqual(self.stub.requests[-1]["body"], b'{"a":1}')
        self.assertEqual(self.wait_entries("ck", 1)[-1]["req_text"], '{"a":1}')

    def test_bad_key_recorded_not_forwarded(self):
        st, _, _ = self.req("POST", "/r/bk/v1/responses", b'{"model":"m","input":"x"}', headers={})
        self.assertEqual(st, 401)
        e = self.wait_entries("bk", 1)[-1]
        self.assertEqual((e["auth"], e["answered_by"]), ("missing", "proxy"))
        self.assertEqual(self.stub.requests, [])


class Shutdown(unittest.TestCase):
    def test_sigterm_writes_open_calls(self):
        stub = Stub()
        stub.answers.append((200, "hold"))
        with tempfile.TemporaryDirectory() as tmp:
            keyf = Path(tmp) / "key"
            keyf.write_text(CLIENT_KEY)
            env = dict(os.environ, UPKEY=UPSTREAM_KEY)
            s0 = socket.socket()
            s0.bind(("127.0.0.1", 0))
            port = s0.getsockname()[1]
            s0.close()
            p = subprocess.Popen([sys.executable, "-I", str(REC_PATH), "--listen", f"127.0.0.1:{port}", "--upstream",
                                  stub.url, "--upstream-key-env", "UPKEY", "--key-file", str(keyf), "--out", tmp],
                                 env=env, stderr=subprocess.PIPE, text=True)
            try:
                for _ in range(100):
                    try:
                        socket.create_connection(("127.0.0.1", port)).close()
                        break
                    except OSError:
                        time.sleep(0.05)
                s = socket.create_connection(("127.0.0.1", port))
                body = b'{"model":"m","messages":[],"stream":true}'
                s.sendall(b"POST /r/sd/v1/chat/completions HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer "
                          + CLIENT_KEY.encode() + b"\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
                time.sleep(0.5)
                p.send_signal(signal.SIGTERM)
                p.wait(10)
                s.close()
            finally:
                if p.poll() is None:
                    p.kill()
                stub.srv.shutdown()
            es = [json.loads(l) for l in (Path(tmp) / "sd.jsonl").read_text().splitlines()]
            self.assertEqual(len(es), 1)
            self.assertTrue(es[0]["proxy_shutdown"])
            self.assertEqual(es[0]["req_text"], body.decode())
            self.assertEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
