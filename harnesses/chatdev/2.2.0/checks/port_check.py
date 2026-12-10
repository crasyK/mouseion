"""The scheduler port (graph.py) against ChatDev's own runs: given a recording and its world log, run the ported graph
with each agent node answered from the recording, and check that the copy runs the nodes in ChatDev's order and that
every agent execution starts with the input ChatDev sent (system prompt and input queue, as Responses items).

    python port_check.py <ChatDev_v1.yaml> <recording.jsonl> <world.jsonl>

Prints one line per problem and `PORT OK (<n> agent executions, <k> nodes)` or `PORT FAILED`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import graph as G  # noqa: E402
import wire  # noqa: E402
import design as D  # noqa: E402


def executions(lines):
    """Recorded requests grouped into agent executions: a request whose input extends the previous one's continues it."""
    out = []
    for e in lines:
        if not (e.get("method") == "POST" and str(e.get("url_path") or e.get("path")).endswith("/responses")):
            continue
        b = json.loads(e["req_text"])
        inp = b["input"]
        if out and len(inp) > len(out[-1][-1][0]["input"]) and inp[:len(out[-1][-1][0]["input"])] == out[-1][-1][0]["input"]:
            out[-1].append((b, e))
        else:
            out.append([(b, e)])
    return out


def main() -> int:
    design = D.load(sys.argv[1])
    lines = [json.loads(x) for x in open(sys.argv[2]) if x.strip()]
    world = [json.loads(x) for x in open(sys.argv[3]) if x.strip()]
    starts = [w["node"] for w in world if w["kind"] == "node" and w["event"] == "start"]
    execs = executions(lines)
    problems: list[str] = []
    ran: list[str] = []
    k = {"exec": 0}

    def agent(node, inputs):
        i = k["exec"]
        k["exec"] += 1
        if i >= len(execs):
            problems.append(f"agent {node.id}: the recording has no execution {i}")
            raise SystemExit(1)
        reqs = execs[i]
        first = reqs[0][0]
        conv = [wire.message_item("system", [{"type": "text", "text": D.system_prompt(design, node.id)}])]
        conv += [wire.message_item(m.role, [b.to_dict() for b in m.blocks()], m.name, m.tool_call_id) for m in inputs]
        if first["input"] != conv:
            n = next((j for j, (a, b) in enumerate(zip(first["input"], conv)) if a != b), min(len(conv), len(first["input"])))
            problems.append(f"agent {node.id} (execution {i}, seq {reqs[0][1]['seq']}): input differs at item {n}: "
                            f"copy {json.dumps(conv[n:n+1])[:300]} vs ChatDev {json.dumps(first['input'][n:n+1])[:300]}")
        trace = []
        last = None
        for j, (b, e) in enumerate(reqs):
            resp = json.loads(e["resp_text"])
            blocks, calls = wire.deserialize(resp)
            msg = G.Msg("assistant", [G.Block(x["type"], x.get("text")) for x in blocks] or "", {"source": node.id},
                        [G.Call(c["id"], c["name"], c["arguments"]) for c in calls])
            last = msg
            if j > 0 or calls:
                trace.append(msg.clone())
                for c in calls if j < len(reqs) - 1 else []:
                    trace.append(G.Msg("tool", "(result)", {"tool_name": c["name"], "source": node.id},
                                       tool_call_id=c["id"]))
        out = last.clone()
        if len(reqs) > 1 or last.tool_calls:
            out.metadata = dict(out.metadata)
            out.metadata["context_trace"] = [t.to_dict() for t in trace]
        return [out]

    wo = G.WorldOrder(starts)

    def trace(ev, nid):
        wo.trace(ev, nid)
        if ev == "start":
            ran.append(nid)

    sched = G.Scheduler(G.Graph(design), agent, order=wo, trace=trace)
    task = next(w["prompt"] for w in world if w["kind"] == "start")
    sched.run(task)
    if ran != starts:
        n = next((j for j, (a, b) in enumerate(zip(ran, starts)) if a != b), min(len(ran), len(starts)))
        problems.append(f"node order differs at {n}: copy {ran[n:n+4]} vs ChatDev {starts[n:n+4]} "
                        f"({len(ran)} vs {len(starts)} nodes)")
    if k["exec"] != len(execs):
        problems.append(f"{len(execs) - k['exec']} recorded agent execution(s) not reached")
    for p in problems:
        print(p)
    print(f"PORT OK ({k['exec']} agent executions, {len(ran)} nodes)" if not problems else "PORT FAILED")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
