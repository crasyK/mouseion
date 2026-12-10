"""Per-trial numbers for the compaction run: calls, where pi compacted, the summary requests' shape.

python3 -I stats.py ../../recordings/<trial>.jsonl ...
"""
import json
import sys

SUMMARY_SYSTEM = "You are a context summarization assistant."


def parse(resp):
    text, reasoning, usage, finish = "", "", None, None
    for line in resp.split("\n"):
        line = line.strip()
        if not line.startswith("data:") or line == "data: [DONE]":
            continue
        try:
            d = json.loads(line[5:])
        except ValueError:
            continue
        usage = d.get("usage") or usage
        for c in d.get("choices") or []:
            finish = c.get("finish_reason") or finish
            delta = c.get("delta") or {}
            text += delta.get("content") or ""
            reasoning += delta.get("reasoning_content") or ""
    return text, reasoning, usage, finish


for path in sys.argv[1:]:
    calls = [json.loads(l) for l in open(path) if l.strip()]
    calls = [c for c in calls if c.get("path") == "/chat/completions"]
    ok = [c for c in calls if c.get("status") == 200]
    print(f"== {path.split('/')[-1]}: {len(calls)} calls ({len(calls) - len(ok)} failed)")
    peak = 0
    prev_usage = None
    for i, c in enumerate(ok, 1):
        req = json.loads(c["req_text"])
        text, reasoning, usage, finish = parse(c.get("resp_text") or "")
        summary = "tools" not in req and str(req["messages"][0].get("content", "")).startswith(SUMMARY_SYSTEM)
        pt = usage["prompt_tokens"] if usage else None
        if pt and not summary:
            peak = max(peak, pt)
        if summary:
            prompt = req["messages"][1]["content"][0]["text"]
            kind = "turn-prefix" if prompt.startswith("# Conversation") else ("history (update)" if "<previous-summary>" in prompt else "history")
            before = (prev_usage["prompt_tokens"] + prev_usage["completion_tokens"]) if prev_usage else None
            print(f"  request {i} (seq {c['seq']}): SUMMARY {kind}; last main usage {before}; prompt {len(prompt)} chars, "
                  f"{pt} tokens; max_completion_tokens {req.get('max_completion_tokens')}; reasoning_effort {req.get('reasoning_effort')}; "
                  f"keys {list(req)}; answer {len(text)} chars, reasoning {len(reasoning)} chars, "
                  f"{usage and usage['completion_tokens']} completion tokens, finish {finish}, {c.get('latency_s', 0):.0f} s")
        else:
            if prev_usage is not None and i > 1:
                pass
            mct = req.get("max_completion_tokens")
            note = f" (max_completion_tokens {mct})" if mct != 16384 else ""
            first_after = len(req["messages"]) > 1 and isinstance(req["messages"][1].get("content"), list) and \
                req["messages"][1]["content"][0]["text"].startswith("The conversation history before this point")
            if first_after:
                print(f"  request {i} (seq {c['seq']}): main, compacted history, {len(req['messages'])} messages, prompt {pt} tokens{note}")
            elif note:
                print(f"  request {i} (seq {c['seq']}): main, prompt {pt}{note}")
            prev_usage = usage
    print(f"  peak main prompt {peak} tokens; last finish {finish}")
