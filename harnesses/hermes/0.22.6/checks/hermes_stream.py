"""Hermes Agent 0.22.6's own stream reader on recorded answers: what Hermes made of each streamed reply.

Run with the Python of a venv that holds Hermes 0.22.6's locked dependencies, isolated (-I), never from inside the
Hermes tree:

    <hermes-venv>/bin/python -I checks/hermes_stream.py <hermes repo (tag v0.22.6)> <scratch dir> <recording.jsonl>... > hermes-stream.jsonl

For every streamed chat-completions answer in the recordings, the recorded event stream is parsed into chunk objects
as the OpenAI SDK does (`construct_type` over `ChatCompletionChunk`) and handed to
`agent.chat_completion_helpers._StreamingCall._call_chat_completions` in place of the provider stream
(`agent.relay_llm.stream` is replaced by a stand-in that yields them). The rest is Hermes's code: the chunk loop with
its held-back text, `_ToolCallAccumulator`, `_finish_chat_stream`, `_assemble_tool_calls`. The agent is a stub with
only what that path reads; every non-Unix socket is blocked and HERMES_HOME is the scratch dir. One JSON line per
answer: recording, seq, Hermes's content, reasoning, finish_reason and tool calls (id, name, arguments,
args_repaired), or the error the reader raised. `stream_check.py` compares these with `wire.parse_stream`.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import types

REPO, SCRATCH = (os.path.abspath(p) for p in sys.argv[1:3])
RECORDINGS = sys.argv[3:]

_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig_connect(self, addr)
    raise OSError(f"network blocked by driver: {addr!r}")


socket.socket.connect = _connect
socket.socket.connect_ex = lambda self, addr: (_ for _ in ()).throw(OSError("network blocked"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("network blocked"))

os.makedirs(f"{SCRATCH}/hermes-home", exist_ok=True)
os.environ["HERMES_HOME"] = f"{SCRATCH}/hermes-home"
os.environ["HOME"] = SCRATCH
sys.path.insert(0, REPO)

from openai._models import construct_type  # noqa: E402
from openai.types.chat import ChatCompletionChunk  # noqa: E402

from agent import chat_completion_helpers as cch  # noqa: E402
from agent import relay_llm  # noqa: E402

_chunks: list = []


class _Stream:
    """What relay_llm.stream hands the reader: an iterable of chunks, no final response."""
    final_response = None
    response = None

    def __iter__(self):
        return iter(_chunks)

    def close(self):
        pass


relay_llm.stream = lambda *a, **k: _Stream()


def _agent():
    noop = lambda *a, **k: None  # noqa: E731
    return types.SimpleNamespace(
        provider="custom", model="kit.glm-5.3-flash", base_url="http://192.0.2.1:8788/r/check/v1",
        api_mode="chat_completions", _interrupt_requested=False, stream_delta_callback=None, _hold_stream=False,
        log_prefix="", verbose_logging=False, _fire_reasoning_delta=noop, _fire_stream_delta=noop,
        _fire_tool_gen_started=noop, _touch_activity=noop, _stream_diag_init=dict, _stream_callback=None,
        reasoning_callback=None, _strip_think_blocks=lambda s: s)


def _sse_chunks(text: str) -> list:
    """The SDK's view of an event stream: each `data:` payload but [DONE], as a ChatCompletionChunk."""
    out = []
    for line in text.split("\n"):
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        out.append(construct_type(type_=ChatCompletionChunk, value=json.loads(data)))
    return out


def read(text: str) -> dict:
    global _chunks
    _chunks = _sse_chunks(text)
    call = cch._StreamingCall(_agent(), {"model": "kit.glm-5.3-flash", "messages": []}, None)
    try:
        response = call._call_chat_completions(0)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    choice = response.choices[0]
    message = choice.message
    return {
        "content": message.content, "reasoning": message.reasoning_content, "finish_reason": choice.finish_reason,
        "tool_calls": [{"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments,
                        "args_repaired": tc.function.args_repaired} for tc in message.tool_calls or []],
    }


for path in RECORDINGS:
    for raw in open(path, encoding="utf-8"):
        if not raw.strip():
            continue
        e = json.loads(raw)
        body = e.get("req_text") or ""
        if e.get("method") != "POST" or not str(e.get("url_path") or e.get("path")).endswith("/chat/completions"):
            continue
        if '"stream":true' not in body or not e.get("resp_text"):
            continue
        sys.stdout.write(json.dumps({"recording": os.path.basename(path), "seq": e["seq"], **read(e["resp_text"])},
                                    ensure_ascii=False) + "\n")
