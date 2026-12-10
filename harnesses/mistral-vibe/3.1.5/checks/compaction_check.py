#!/usr/bin/env python3
"""Check `compaction.py` against compactions recorded from Mistral Vibe 3.1.5's own program.

    python3 -I compaction_check.py [recording.jsonl ...]     (default: every compaction-captures/*.jsonl)

Each recording is one JSON line per request (`req_text` the exact body, `resp_text` the SSE answer), captured
offline with `capture.py` and `kit_stub.py` (scenarios next to the recordings). The check replays the run through
the module: a `Tracker` fed with each answered agent request and the usage of its reply's last usage chunk; before
each agent request it asks `should_compact`; when the recording shows a compaction (a request whose last message is
the compaction prompt, or a standalone summarizer request), it builds the compaction from the messages of the agent
request that would have been sent (the previous agent request plus its reply and the tool results the next
recorded request shows), drives it with the recorded replies, and compares every summary request and the first
agent request after it with the recorded bodies byte for byte (`json.dumps(body, ensure_ascii=False)`, Vibe's
writer). The window comes from the scenario's `max_context_length` (262,144 otherwise). When
`<name>.checkpoint.json` (Vibe's last session checkpoint from the same run) is present, the final estimate
correction `r` and reported context size must equal Vibe's: `r` is reported ÷ estimate as an f64, so an equal `r`
means the module's byte estimate equals the Core's.

Captures (`compaction-captures/`): compact, compact2 (stub usage 202,000 → r ≈ 22: in-flight items reduced;
compact2's in-context reply calls a tool → standalone), verbatim (window 40,000: in-flight call kept verbatim),
chain (parallel calls in flight, then a second compaction whose in-context reply is an empty summary → standalone),
reduced (window 20,000: a realistic reduced view), cutoff (in-context and cut-off retry both cut at `length` →
the longer partial kept, cut and noted).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import compaction as C  # noqa: E402


def sse(resp_text: str) -> dict:
    """content, reasoning, tool_calls, finish_reason, usage of a streamed answer."""
    out = {"content": "", "reasoning": "", "calls": {}, "finish": None, "usage": None}
    for line in resp_text.splitlines():
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        d = json.loads(line[6:])
        if d.get("usage"):
            out["usage"] = d["usage"]
        for ch in d.get("choices") or []:
            delta = ch.get("delta") or {}
            out["content"] += delta.get("content") or ""
            out["reasoning"] += delta.get("reasoning_content") or ""
            for tc in delta.get("tool_calls") or []:
                c = out["calls"].setdefault(tc["index"], {"id": None, "name": "", "arguments": ""})
                if tc.get("id"):
                    c["id"] = tc["id"]
                f = tc.get("function") or {}
                c["name"] += f.get("name") or ""
                c["arguments"] += f.get("arguments") or ""
            if ch.get("finish_reason"):
                out["finish"] = ch["finish_reason"]
    return out


def is_summary_request(body: dict) -> bool:
    msgs = body["messages"]
    if "tools" not in body and msgs and msgs[0]["role"] == "system" and msgs[0]["content"] == C.STANDALONE_SYSTEM_PROMPT:
        return True
    return bool(msgs) and msgs[-1]["role"] == "user" and msgs[-1]["content"].startswith(C.PROMPT)


def dump(body) -> str:
    return json.dumps(body, ensure_ascii=False)


def first_diff(a: str, b: str) -> str:
    i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
    return f"at char {i} (lengths {len(a)} vs {len(b)}): ours …{a[max(0, i - 80):i + 80]!r}… recorded …{b[max(0, i - 80):i + 80]!r}…"


def window_of(rec: Path) -> int:
    scen = rec.with_suffix(".json")
    if scen.exists():
        m = re.search(r"max_context_length\s*=\s*(\d+)", json.loads(scen.read_text()).get("config_extra", ""))
        if m:
            return int(m.group(1))
    return 262_144


def check(rec: Path) -> list[str]:
    rows = [json.loads(l) for l in rec.read_text().splitlines() if l.strip()]
    bodies = [json.loads(r["req_text"]) for r in rows]
    replies = [sse(r["resp_text"]) for r in rows]
    tracker = C.Tracker(window_of(rec))
    report, problems = [], []
    i = 0
    last_agent = None          # index of the last answered agent request
    compactions = 0
    while i < len(rows):
        body = bodies[i]
        if is_summary_request(body):
            # The agent request that would have gone out: the last agent request, its reply, and the tool results.
            # Those results are exactly what the in-context request replaced by placeholders, so take the
            # context from the recorded post-compaction request's kept items when present; otherwise rebuild it.
            j = i
            while j < len(rows) and is_summary_request(bodies[j]):
                j += 1
            prev = bodies[last_agent]
            rep = replies[last_agent]
            ctx = list(prev["messages"]) + [assistant_message(rep)] + tool_results(rep, bodies, i, j)
            agent_body = {**prev, "messages": ctx}
            fired = tracker.should_compact(agent_body)
            report.append(f"request {i}: compaction #{compactions + 1}; should_compact={fired} "
                          f"(size {tracker.corrected_tokens(agent_body)} vs threshold {tracker.threshold}, r={tracker.factor:.4f})")
            if not fired:
                problems.append(f"request {i}: the recording compacts but should_compact is False")
            try:
                comp = C.Compaction(ctx, prev.get("tools"), tracker)
            except C.CompactionFailed as e:
                problems.append(f"request {i}: compaction could not start: {e}")
                return report, problems
            done = None
            for k in range(i, j):
                ours = dump(comp.request_body(agent_body))
                theirs = rows[k]["req_text"]
                ok = ours == theirs
                report.append(f"  request {k} ({comp.phase}): {'identical' if ok else 'DIFFERS'} ({len(theirs)} chars)")
                if not ok:
                    problems.append(f"request {k}: {first_diff(ours, theirs)}")
                r = replies[k]
                try:
                    done = comp.finish(r["content"] or None, list(r["calls"].values()), r["finish"])
                except C.CompactionFailed as e:
                    problems.append(f"request {k}: compaction failed: {e}")
                    return report, problems
                if done is not None and k != j - 1:
                    problems.append(f"request {k}: compaction finished but the recording sends more summary requests")
                    break
            if done is None:
                problems.append(f"request {j - 1}: the recording stops sending summary requests but the module wants more")
                return report, problems
            compactions += 1
            if j < len(rows):
                ours = dump({**prev, "messages": done.messages})
                theirs = rows[j]["req_text"]
                ok = ours == theirs
                red = f", in-flight items reduced ({done.reduced_level}, {done.reduced_messages} messages)" if done.reduced_level else ", in-flight items verbatim"
                report.append(f"  request {j} (first after compaction): {'identical' if ok else 'DIFFERS'} ({len(theirs)} chars){red}")
                if not ok:
                    problems.append(f"request {j}: {first_diff(ours, theirs)}")
                if tracker.should_compact(bodies[j]):
                    problems.append(f"request {j}: should_compact is True right after the compaction")
            i = j
            continue
        # An agent request: the check before it must not fire (the recording sent it as is).
        if last_agent is not None and tracker.should_compact(body):
            problems.append(f"request {i}: should_compact fires but the recording sends the agent request "
                            f"(size {tracker.corrected_tokens(body)} vs {tracker.threshold})")
        u = replies[i]["usage"] or {}
        tracker.sent(body, u.get("prompt_tokens"), u.get("completion_tokens"), u.get("total_tokens"))
        last_agent = i
        i += 1
    report.append(f"{compactions} compaction(s); final r={tracker.factor!r}, last reported {tracker.last_reported}")
    cp = rec.with_suffix(".checkpoint.json")
    if cp.exists():
        # Vibe's own final checkpoint (session store): the factor r = reported / estimate of the last agent request
        # and the reported context size. An exact r means the byte estimate matched the Core's to the byte.
        st = json.loads(cp.read_text())
        same = (st.get("estimate_correction", 1.0) == tracker.factor
                and st.get("last_reported_context_tokens") == tracker.last_reported)
        report.append(f"Vibe's checkpoint: r={st.get('estimate_correction')!r}, last reported "
                      f"{st.get('last_reported_context_tokens')}: {'same' if same else 'DIFFERENT'}")
        if not same:
            problems.append("the final estimate correction or reported size differs from Vibe's checkpoint")
    return report, problems


def assistant_message(rep: dict) -> dict:
    m = {"role": "assistant"}
    if rep["content"]:
        m["content"] = rep["content"]
    if rep["reasoning"]:
        m["reasoning_content"] = rep["reasoning"]
    if rep["calls"]:
        m["tool_calls"] = [{"id": c["id"], "index": idx, "function": {"name": c["name"], "arguments": c["arguments"]},
                            "type": "function"} for idx, c in sorted(rep["calls"].items())]
    return m


def tool_results(rep: dict, bodies: list[dict], i: int, j: int) -> list[dict]:
    """The real results of the reply's calls: from the first agent request after the compaction when it shows
    them verbatim, else from any later request; failing that, a stand-in (the check then reports a difference)."""
    out = []
    for idx, c in sorted(rep["calls"].items()):
        found = None
        for b in bodies[j:]:
            for m in b["messages"]:
                if m["role"] == "tool" and m.get("tool_call_id") == c["id"]:
                    found = m
                    break
            if found:
                break
        if found is None:
            found = recover_result(c, bodies[i:j], bodies[j:])
        out.append(found)
    return out


def recover_result(call: dict, summary_bodies: list[dict], later: list[dict]) -> dict:
    """A result shown only reduced after compaction: its full text is the tool's output, which the recording does
    not hold. For the harmless commands the scenarios run (`seq a b`, `echo x`) it is recomputed exactly as Vibe's
    bash tool writes it (compact JSON, sorted keys)."""
    args = json.loads(call["arguments"] or "{}")
    cmd = args.get("command", "")
    m = re.fullmatch(r"seq (\d+) (\d+)", cmd)
    if m:
        out = "".join(f"{n}\n" for n in range(int(m.group(1)), int(m.group(2)) + 1))
    elif cmd.startswith("echo "):
        out = cmd[5:] + "\n"
    else:
        out = ""
    content = json.dumps({"command": cmd, "returncode": 0, "stderr": "", "stdout": out, "timed_out": False,
                          "was_truncated": False}, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return {"role": "tool", "content": content, "name": call["name"], "tool_call_id": call["id"]}


def main(argv: list[str]) -> int:
    recs = [Path(a) for a in argv] or sorted((HERE / "compaction-captures").glob("*.jsonl"))
    bad = 0
    for rec in recs:
        report, problems = check(rec)
        print(f"== {rec.name}")
        for line in report:
            print("  " + line)
        for line in problems:
            print("  PROBLEM " + line)
        bad += bool(problems)
    print(f"{len(recs) - bad} of {len(recs)} recordings match")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
