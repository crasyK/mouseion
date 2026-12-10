"""GPT-Researcher 3.8.0's wire (gpt-researcher 0.17.0 at the run's pinned versions: langchain-openai 1.8.8, openai
3.66.0 on httpx2): what `ChatOpenAI` sends to `$OPENAI_BASE_URL/chat/completions` for each of its three requests and
how it reads the answers (research/gpt-researcher-versions/request-assembly.md).

The body, as BaseChatOpenAI._get_request_payload and the SDK write it: `model`, `stream` (false, or true for the
report), `messages` (`{"content", "role"}` each: the system prompt when there is one, the user message),
`max_completion_tokens` (the stage's max_tokens, renamed by langchain-openai; none for the sub-queries),
`stream_options: {"include_usage": true}` (the report: GPT-Researcher sets `stream_usage`), `temperature` (the
harness file's `request`: 0.15 for the agent, 0.4 for the sub-queries, 0.35 for the report),
serialised compact with non-ASCII raw.
Headers: the SDK's (`AsyncOpenAI/Python 3.66.0`), `x-stainless-raw-response: true` on the unstreamed requests (LangChain
reads them with `with_raw_response`), `x-stainless-retry-count` the SDK's re-send number.

Answers: unstreamed, `choices[0].message.content` ("" for null); streamed, the `content` deltas joined (LangChain's
AIMessageChunk content; OpenRouter's `reasoning` and `reasoning_details` never reach GPT-Researcher's text).

Ported from GPT-Researcher (Apache License 2.0, Copyright Assaf Elovic) and langchain-openai (MIT, Copyright
LangChain, Inc.).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import chat  # noqa: E402

# stage → (streamed,)
STAGES = {"agent": (False,), "queries": (False,), "report": (True,)}
SDK_VERSION = "3.66.0"


def body(request: dict[str, Any], model: str, stage: str) -> dict[str, Any]:
    stream = STAGES[stage][0]
    params = request.get("params") or {}
    msgs: list[dict[str, Any]] = []
    if request.get("system"):
        msgs.append({"content": request["system"], "role": "system"})
    for m in request["messages"]:
        if m["role"] != "user" or "parts" in m:
            raise ValueError(f"GPT-Researcher sends one user message per request, not {m['role']!r}")
        msgs.append({"content": m["text"], "role": "user"})
    b: dict[str, Any] = {"model": model, "stream": stream, "messages": msgs}
    mt = params.get("max_tokens")
    if mt is not None:
        b["max_completion_tokens"] = mt
    if stream:
        b["stream_options"] = {"include_usage": True}
    if params.get("temperature") is not None:
        b["temperature"] = params["temperature"]
    return b


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def headers(stage: str, retry_count: int) -> dict[str, str]:
    """The request headers the copy predicts (a subset: the host's and runtime's own are left out)."""
    h = {"content-type": "application/json", "accept": "application/json",
         "user-agent": f"AsyncOpenAI/Python {SDK_VERSION}", "x-stainless-package-version": SDK_VERSION,
         "x-stainless-async": "async:asyncio", "x-stainless-retry-count": str(retry_count)}
    if not STAGES[stage][0]:
        h["x-stainless-raw-response"] = "true"
    return h


SDK_RETRIED = {408, 409, 429}   # openai's _should_retry, besides >= 500 and no answer (max_retries 2)


def sdk_retried(status: int | None) -> bool:
    return not status or status in SDK_RETRIED or status >= 500


LLM_TIMEOUT = 300.0   # GenericLLMProvider's default (LLM_TIMEOUT unset): asyncio.timeout around each wait
UNSURE = (240.0, 320.0)  # proxy latencies a timeout can't be told from (the deadline starts before the send)


def timed_out(stage: str, e: dict[str, Any]) -> str:
    """GPT-Researcher's own deadline (llm_provider/generic/base.py _await_llm_response): an answer it waited for
    longer than LLM_TIMEOUT is dropped with a TimeoutError, though the request completes at the proxy, which records
    it. The deadline starts before the HTTP send (in the recordings about 23 s before the proxy saw the request), so
    the proxy's latency doesn't settle it near the limit. The evidence: GPT-Researcher's model requests are strictly
    one after another, so a later request that reached the proxy before this answer ended means GPT-Researcher had
    given up on it (`abandoned`, set by the replay from the recording). Without a later request (the run's last), the
    latency decides when far from the limit, else not covered. A stream fails only when one chunk takes that long:
    its first chunk (ttfb) is checked by the latency rule (its proxy latency runs past the last chunk, so the overlap
    proves nothing); later gaps aren't recorded. Returns the failure text, or ""."""
    waiting = "the next stream chunk" if STAGES[stage][0] else "a response"
    text = (f"LLM timed out after {LLM_TIMEOUT:g} seconds waiting for {waiting}. Increase LLM_TIMEOUT (or "
            "llm_kwargs['llm_timeout']) for slower models; set it to 0 to disable this timeout.")
    took = e.get("ttfb_s") if STAGES[stage][0] else e.get("latency_s")
    if took is None:
        return ""
    took = float(took)
    if e.get("abandoned") is not None:
        if e["abandoned"] and took < UNSURE[0] or not e["abandoned"] and took > UNSURE[1]:
            from gptr import NotCovered
            raise NotCovered(f"an answer after {took:.1f} s {'abandoned' if e['abandoned'] else 'kept'} by "
                             "GPT-Researcher: not its deadline")
        return text if e["abandoned"] else ""
    if UNSURE[0] <= took <= UNSURE[1]:
        from gptr import NotCovered
        raise NotCovered(f"the run's last answer after {took:.1f} s: too close to GPT-Researcher's "
                         f"{LLM_TIMEOUT:g} s deadline to tell whether it timed out")
    return text if took > UNSURE[1] else ""


def status_error(status: int, text: str) -> str:
    err_text = text.strip()
    try:
        b = json.loads(err_text)
    except Exception:  # noqa: BLE001
        return err_text or f"Error code: {status}"
    return f"Error code: {status} - {b}"


def answer(stage: str, text: str) -> dict[str, Any]:
    """The engine's response (spec §14): the text GPT-Researcher gets, and the reasoning for the log."""
    if STAGES[stage][0]:
        r = chat.parse_stream(text)
        out: dict[str, Any] = {"text": r.text}
        if r.reasoning:
            out["reasoning"] = r.reasoning
        return out
    m = chat.parse_plain(text).message
    content = m.get("content")
    out = {"text": content if isinstance(content, str) else ""}
    if isinstance(m.get("reasoning"), str) and m["reasoning"]:
        out["reasoning"] = m["reasoning"]
    return out
