"""The static check's scenarios: scripted model replies in OpenRouter's shape for `gptr_side.py`.

A reply: `{"content": str, "reasoning": str, "finish": "stop" | "length", "pieces": n}` or
`{"status": 500, "error": "text"}`. A request with `stream: true` gets OpenRouter's event stream (`: OPENROUTER
PROCESSING` comment, a chunk per piece with `reasoning`/`reasoning_details` or `content`, the finish chunk with
usage, `[DONE]`); any other gets a JSON `chat.completion`.
"""
from __future__ import annotations

import json
from typing import Any

MODEL = "z-ai/glm-5.3-flash"
GEN = "gen-1796900000-mouseioncheck0000000"


def _split(text: str, n: int) -> list[str]:
    if not text:
        return []
    k = -(-len(text) // max(1, n))
    return [text[i:i + k] for i in range(0, len(text), k)]


def _chunk(delta: dict, finish: str | None = None, usage: dict | None = None) -> str:
    o: dict[str, Any] = {"id": GEN, "object": "chat.completion.chunk", "created": 1796900000, "model": MODEL,
                         "provider": "Check", "choices": [{"index": 0, "delta": delta, "finish_reason": finish,
                                                           "native_finish_reason": finish}]}
    if usage is not None:
        o["usage"] = usage
    return "data: " + json.dumps(o, ensure_ascii=False, separators=(",", ":")) + "\n\n"


def _usage(r: dict) -> dict:
    return {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100, "cost": 0.0003, "is_byok": False,
            "completion_tokens_details": {"reasoning_tokens": 40, "image_tokens": 0, "audio_tokens": 0}}


def stream(r: dict) -> str:
    n = r.get("pieces", 3)
    out = [": OPENROUTER PROCESSING\n\n"]
    for t in _split(r.get("reasoning", ""), n):
        out.append(_chunk({"content": "", "role": "assistant", "reasoning": t,
                           "reasoning_details": [{"type": "reasoning.text", "text": t, "format": "unknown",
                                                  "index": 0}]}))
    for t in _split(r.get("content", ""), n):
        out.append(_chunk({"content": t, "role": "assistant"}))
    fin = r.get("finish", "stop")
    out.append(_chunk({"content": "", "role": "assistant"}, fin, _usage(r)))
    out.append("data: [DONE]\n\n")
    return "".join(out)


def plain(r: dict) -> str:
    msg: dict[str, Any] = {"role": "assistant", "content": r.get("content", ""), "refusal": None,
                           "reasoning": r.get("reasoning") or None}
    if r.get("reasoning"):
        msg["reasoning_details"] = [{"type": "reasoning.text", "text": r["reasoning"], "format": "unknown",
                                     "index": 0}]
    o = {"id": GEN, "provider": "Check", "model": MODEL, "object": "chat.completion", "created": 1796900000,
         "choices": [{"logprobs": None, "finish_reason": r.get("finish", "stop"),
                      "native_finish_reason": r.get("finish", "stop"), "index": 0, "message": msg}],
         "usage": _usage(r)}
    return json.dumps(o, ensure_ascii=False)


class Scenario:
    question = ""
    replies: list[dict] = []

    def answer(self, req: dict | None, seq: int) -> tuple[int, str, str]:
        r = self.replies[seq - 1] if seq <= len(self.replies) else {"status": 500, "error": "scenario exhausted"}
        if "status" in r:
            return r["status"], json.dumps({"error": {"message": r["error"], "code": r["status"]}}), \
                "application/json"
        if req and req.get("stream"):
            return 200, stream(r), "text/event-stream"
        return 200, plain(r), "application/json"


AGENT_FENCED = ('```json\n{\n    "server": "📚 Research Agent",\n    "agent_role_prompt": "You are a meticulous '
                'research assistant. You write \\"careful\\", sourced reports on l\'école « Exemple »."\n}\n```')
REPORT = ("# BM25 – a primer\n\nBM25 scores documents by term frequency ([source](https://browsecomp-plus.invalid/"
          "doc/101)).\n\n## References\n\n- [doc 101](https://browsecomp-plus.invalid/doc/101)\n")


class Main(Scenario):
    """choose_agent (a fenced JSON answer), sub-queries (a JSON list), the streamed report."""
    question = "What does the BM25 ranking function score, and what do k1 and b control? Plants « école »?"
    replies = [
        {"content": AGENT_FENCED, "reasoning": "Pick an agent."},
        {"content": '["bm25 term frequency saturation k1", "length normalisation b lucene", '
                    '"biology students plants école"]', "reasoning": "Three queries."},
        {"content": REPORT, "reasoning": "Write it.", "pieces": 5},
    ]


class Retries(Scenario):
    """An empty choose_agent answer (GPT-Researcher's own retry), a 500 the SDK re-sends then a plain-JSON agent,
    sub-queries as a dict with "queries" and an empty one, a report whose first try ends empty (stream, retried)."""
    question = "Which index does lucene use for the school festival?"
    replies = [
        {"content": "", "reasoning": "Thinking only."},
        {"status": 500, "error": "upstream error"},
        {"content": '{"server": "Agent", "agent_role_prompt": "You are a helpful researcher."}'},
        {"content": '{"queries": ["lucene index", " ", "school festival 2002"]}'},
        {"content": "", "reasoning": "Out of tokens.", "finish": "length"},
        {"content": REPORT},
    ]


class NoResults(Scenario):
    """A question no document matches: the agent falls back to the default (no JSON), sub-queries aren't JSON
    (the question alone), every search is empty, and the report is GPT-Researcher's fixed abstention (no request)."""
    question = "zzzz qqqq"
    replies = [
        {"content": "I would pick a finance agent."},
        {"content": "Search for zzzz."},
    ]


class ReportFallback(Scenario):
    """Ten empty report answers (create_chat_completion gives up), then generate_report's fallback: the role prompt
    and the report prompt as one user message, its first answer empty too, its second the report."""
    question = Main.question
    EMPTY = {"content": "", "reasoning": "Out of tokens.", "finish": "length"}
    replies = [Main.replies[0], Main.replies[1], *[EMPTY] * 10, EMPTY, {"content": REPORT, "pieces": 3}]


class ReportFails(Scenario):
    """Every report answer empty, the fallback's ten too: generate_report raises, write_report ends with
    GPT-Researcher's error and no report."""
    question = Main.question
    replies = [Main.replies[0], Main.replies[1], *[ReportFallback.EMPTY] * 20]


SCENARIOS = {"main": Main, "retries": Retries, "no_results": NoResults, "report_fallback": ReportFallback,
             "report_fails": ReportFails}
