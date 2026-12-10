#!/usr/bin/env python3
"""Bare runner for the ChatDev 2.2.0 rebuild (OpenBMB/ChatDev v2.2.0, its ChatDev_v1 workflow): ChatDev's graph
scheduler ported into the host (graph.py: cycles, layers, edges, literal, passthrough and loop-counter nodes), each
execution of one of its nine agent nodes a run of that node's harness file (nodes/<node>.yaml) on Fausth's Python
engine, its wire (wire.py: the OpenAI Responses API) and its tools (tools.py: the uv tools ported, the file tools
from the world log).

    run.py replay <recording.jsonl> --world <mouseion-world.jsonl> [--report FILE] [--log FILE]
    run.py live --task <prompt> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of ChatDev made by Mouseion's proxy (proxy/README.md) with the world log of the same run
(runs/2026-12-10-chatdev-rec1/mouseion_chatdev.py: the task, the node starts, every tool call's arguments and return
value, every uv command's raw outcome). ChatDev runs the items of a layer in threads, so the recording is split into
threads by content (a request whose input extends an earlier one's continues that execution); each node execution
of the copy claims the thread its first request equals (else the earliest unclaimed one, so the difference shows).
Where the order of a layer's items is a race, the copy follows the world log's node starts (graph.WorldOrder).
  - token-identical: every Responses request the copy builds equals ChatDev's, JSON-normalised, and the report says
    which are also the same bytes;
  - wire-identical (by coverage): every recorded request is one the copy sends (method, path, body), each once.
Exit 0 when both verdicts hold.

live runs a task for real with every tool refusing (Mouseion never runs a live world from its runners). Never run in
Mouseion's checks.

Ported from OpenBMB/ChatDev v2.2.0 (Apache License 2.0).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import load as load_harness, run_end  # noqa: E402

import design as D  # noqa: E402
import graph as G  # noqa: E402
import tools as T  # noqa: E402
import wire  # noqa: E402

WORKFLOW = HERE / "ChatDev_v1.yaml"     # ChatDev's yaml_instance/ChatDev_v1.yaml, as released (NOTES.md)
INDEX = json.loads((HERE / "nodes" / "index.json").read_text())


class Execution:
    """One execution of an agent node: the Fausth host of its run."""

    def __init__(self, cd: "ChatDev", node: G.Node, inputs: list[G.Msg]) -> None:
        last = inputs[-1] if inputs else None
        if last is None or last.role != "user":
            raise InfraFailure(f"{node.id}: an input queue that doesn't end with a user message is not covered")
        if any(m.role not in ("user", "assistant", "system") for m in inputs):
            raise InfraFailure(f"{node.id}: a {sorted({m.role for m in inputs})} input queue is not covered")
        self.cd, self.node, self.inputs = cd, node, inputs
        self.task = [last.text_content()]
        self.responses: list[dict[str, Any]] = []     # each answer's output items, as ChatDev keeps them
        self.stream: list[Any] | None = None          # replay: the input of the previous recorded request
        self.n = 0

    # -- the engine's host
    def user(self) -> str | None:
        return self.task.pop() if self.task else None

    def history(self) -> list[dict[str, Any]]:
        return [{"role": m.role, "text": m.text_content(), **({"tool_calls": []} if m.role == "assistant" else {})}
                for m in self.inputs[:-1]]

    def interrupts(self, step: int) -> list[dict[str, str]]:
        return []

    def host_values(self) -> dict[str, str]:
        return {}

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._model(request)
        except InfraFailure as e:
            self.cd.failure = str(e)
            raise

    def _model(self, request: dict[str, Any]) -> dict[str, Any]:
        b = self.body(request)
        text = self.cd.send(self, b)
        resp = wire.response(text)
        blocks, calls = wire.deserialize(resp)
        self.responses.append({"output": resp.get("output") or [], "blocks": blocks, "calls": calls})
        out: dict[str, Any] = {"text": "".join(x.get("text") or "" for x in blocks if x["type"] == "text")}
        reasoning = [p.get("text") or "" for it in resp.get("output") or [] if it.get("type") == "reasoning"
                     for p in (it.get("content") or []) + (it.get("summary") or [])]
        if reasoning:
            out["reasoning"] = "".join(reasoning)
        if calls:
            out["tool_calls"] = [{"call_id": c["id"], "tool": c["name"], "args": parse_args(c["arguments"]),
                                  **({"raw": c["arguments"]} if reads(c["arguments"]) else {})} for c in calls]
        return out

    def call(self, id: str, input: Any) -> dict[str, Any]:
        try:
            ok, text = self.cd.tool(self.node.id, id, input)
        except T.NotCovered as e:
            self.cd.failure = f"{self.node.id}: {id}: {e} is not covered"
            raise InfraFailure(self.cd.failure) from None
        return {"ok": True, "result": text} if ok else {"ok": False, "error": text}

    # -- the wire
    def body(self, request: dict[str, Any]) -> dict[str, Any]:
        """The timeline (AgentNodeExecutor/OpenAIProvider): the system prompt and the input queue as messages, then each
        answer's output items and each tool result. The history and task are the host's messages (their blocks); the
        engine's messages after them must say the same."""
        msgs = request["messages"]
        n_in = len(self.inputs)
        if request.get("system") != (self.node.config.get("role") or ""):
            raise InfraFailure(f"{self.node.id}: the file's prompt isn't the node's role")
        head = [m.get("text") for m in msgs[:n_in]]
        if head != [m.text_content() for m in self.inputs]:
            raise InfraFailure(f"{self.node.id}: the run's first messages aren't the node's inputs")
        items: list[dict[str, Any]] = []
        if request.get("system"):
            items.append(wire.message_item("system", [{"type": "text", "text": request["system"]}]))
        items += [wire.message_item(m.role, [b.to_dict() for b in m.blocks()], m.name, m.tool_call_id)
                  for m in self.inputs]
        k = 0
        for m in msgs[n_in:]:
            if m["role"] == "assistant":
                r = self.responses[k]
                k += 1
                if [c["call_id"] for c in m.get("tool_calls") or []] != [c["id"] for c in r["calls"]]:
                    raise InfraFailure(f"{self.node.id}: a reply's calls aren't the answer's")
                items += [wire.output_item(it) for it in r["output"]]
            elif m["role"] == "tool":
                items.append(wire.tool_output_item(m["call_id"], m["text"]))
            else:
                raise InfraFailure(f"{self.node.id}: a {m['role']} message inside the tool loop is not covered")
        tools = [wire.tool_spec(t["name"], t["description"], t["input"]) for t in request.get("tools") or []]
        b = wire.body(items, self.cd.model_id, tools, request.get("params") or {})
        if (request.get("params") or {}).get("tool_choice", "auto") != "auto":
            raise InfraFailure("a tool_choice other than auto is not covered")
        return b

    def output(self) -> list[G.Msg]:
        """_handle_tool_calls/_finalize_tool_trace: the last answer, with the trace of the tool loop when it had one."""
        trace: list[G.Msg] = []
        last = None
        for j, r in enumerate(self.responses):
            msg = G.Msg("assistant", [G.Block(x["type"], x.get("text")) for x in r["blocks"]] or "",
                        {"source": self.node.id}, [G.Call(c["id"], c["name"], c["arguments"]) for c in r["calls"]])
            last = msg
            if j > 0 or r["calls"]:
                trace.append(msg.clone())
                for c in r["calls"] if j < len(self.responses) - 1 else []:
                    trace.append(G.Msg("tool", self.cd.results.get(c["id"], ""), {"tool_name": c["name"],
                                                                                  "source": self.node.id},
                                       tool_call_id=c["id"]))
        if last is None:
            raise InfraFailure(f"{self.node.id}: the run ended without an answer")
        out = last.clone()
        if len(self.responses) > 1 or last.tool_calls:
            out.metadata = dict(out.metadata)
            out.metadata["context_trace"] = [t.to_dict() for t in trace]
            out.metadata["context_trace_complete"] = not last.tool_calls
        return [out]


def parse_args(raw: str) -> dict[str, Any]:
    """_parse_tool_call_arguments: an object, or {} for an empty text, a text that isn't JSON or isn't an object."""
    if not raw:
        return {}
    try:
        v = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return v if isinstance(v, dict) else {}


def reads(raw: str) -> bool:
    """Whether the argument text is the arguments ChatDev runs the call with. A text that isn't a JSON object runs
    with {} (gap 5): the engine gets the call without its text, as a well-formed call of {}."""
    if raw == "":
        return True
    try:
        return isinstance(json.loads(raw), dict)
    except json.JSONDecodeError:
        return False


class ChatDev:
    """The graph and what the executions share."""

    def __init__(self, model_id: str, order: Any = None) -> None:
        self.design = D.load(str(WORKFLOW), env={})
        self.graph = G.Graph(self.design)
        self.model_id = model_id
        self.hs = {nid: load_harness(HERE / f) for nid, f in INDEX.items()}
        self.results: dict[str, str] = {}
        self.logs: list[Any] = []
        self.order = order
        self.ended = ""
        self.failure = ""
        self.arrange = None
        self.races = 0

    def agent(self, node: G.Node, inputs: list[G.Msg]) -> list[G.Msg]:
        ex = Execution(self, node, inputs)
        log = run(self.hs[node.id], ex)
        self.logs.append((node.id, log))
        reason = run_end(log)
        if reason not in ("stop", "harness_end"):
            end = next((e for e in reversed(log.entries) if e["type"] == "run_end"), {})
            raise HostEnd(self.ended or f"{node.id}: the run ended with {reason}: {self.failure or '(the engine)'} "
                          f"{json.dumps({k: v for k, v in end.items() if k not in ('type', 'seq')}, default=str)[:600]}")
        return ex.output()

    def run(self, task: str, trace: Any = None) -> G.Msg | None:
        sched = G.Scheduler(self.graph, self.agent, order=self.order, trace=trace, arrange=self.arrange)
        return sched.run(task)

    def send(self, ex: Execution, b: dict[str, Any]) -> str:
        raise NotImplementedError

    def tool(self, node: str, name: str, args: dict[str, Any]) -> tuple[bool, str]:
        raise NotImplementedError


# ---------------------------------------------------------------- replay

def threads_of(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The recorded Responses requests in arrival order, split into executions: a request whose input extends an
    earlier one's (the longest such) continues that execution."""
    threads: list[dict[str, Any]] = []
    for e in sorted(lines, key=lambda e: e["seq"]):
        inp = e["body"].get("input") or []
        best = None
        for t in threads:
            prev = t["lines"][-1]["body"].get("input") or []
            if len(inp) > len(prev) and inp[:len(prev)] == prev and (best is None or len(prev) > best[0]):
                best = (len(prev), t)
        if best is not None:
            best[1]["lines"].append(e)
        else:
            threads.append({"lines": [e], "claimed": False})
    return threads


class Replay(ChatDev):
    def __init__(self, path: str, opt: argparse.Namespace) -> None:
        self.world = T.World(opt.world)
        start = self.world.start
        self.wo = G.WorldOrder(self.world.node_starts)
        super().__init__(start["model"], order=self.wo)
        self.lines = recording.read_lines(path)
        self.reqs = recording.requests(self.lines, path="/v1/responses")
        others = [e for e in self.lines if recording.url_path(e) != "/v1/responses"]
        self.reqs.sort(key=lambda e: e["seq"])
        self.report = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                                     f"lines: {len(self.lines)}; Responses requests: {len(self.reqs)}; executions: "
                                     f"{len(threads_of(self.reqs))}; tool calls in the world log: {len(self.world.tools)}")
        self.tally = compare.Tally("chatdev", lines=self.report.lines)
        if others:
            self.tally.problem(f"{len(others)} recorded request(s) to other paths than /v1/responses: not covered")
        self.uv = T.Uv(start["code_workspace"], self.uv_outcome)
        self.arrange = self.arrange_queue
        self.current_uv: list[dict[str, Any]] = []
        self.ran: list[str] = []

    def send(self, ex: Execution, b: dict[str, Any]) -> str:
        """The recorded request that answers the copy's: among those not yet used that continue this execution (whose
        input extends the input of the execution's previous recorded request; for its first request, any), the one
        equal to the copy's, else the earliest (so the difference shows)."""
        prev = ex.stream
        cands = [e for e in self.reqs if not e.get("_used") and (prev is None or (
            len(e["body"].get("input") or []) > len(prev) and (e["body"].get("input") or [])[:len(prev)] == prev))]
        if not cands:
            self.ended = f"{ex.node.id}: the recording has no request that continues this execution"
            raise HostEnd(self.ended)
        e = next((e for e in cands if e["body"] == b), cands[0])
        while True:
            e["_used"] = True
            ex.n += 1
            self.tally.compare(f"{ex.node.id} request {ex.n} (seq {e['seq']})", b, wire.dumps(b), e["body"],
                               e["req_text"])
            again = self.resent(e)
            if again is None:
                break
            self.tally.lines.append(f"  no answer before the OpenAI SDK's time-out ({e.get('latency_s')} s upstream): "
                                    f"the SDK sends the same request again (seq {again['seq']})")
            e = again
        if recording.incomplete(e) or int(e.get("status") or 0) != 200:
            self.ended = (f"{ex.node.id}: status {e.get('status')} at seq {e['seq']}: ChatDev's retries and its "
                          "chat-completions fallback are not covered")
            raise HostEnd(self.ended)
        ex.stream = e["body"].get("input") or []
        return e["resp_text"]

    def arrange_queue(self, node: G.Node) -> None:
        """A queue with messages one parallel pass delivered: their order is a race the world log doesn't show, so
        take the order whose first request the recording has (unused), else leave it."""
        role = node.config.get("role") or ""
        head = [wire.message_item("system", [{"type": "text", "text": role}])] if role else []
        first = None
        for order in G.arrangements(node.input):
            items = head + [wire.message_item(m.role, [b.to_dict() for b in m.blocks()], m.name, m.tool_call_id)
                            for m in order]
            if first is None:
                first = order
            if any(not e.get("_used") and (e["body"].get("input") or []) == items for e in self.reqs):
                if order != first:
                    self.races += 1
                node.input[:] = order
                return

    def resent(self, e: dict[str, Any]) -> dict[str, Any] | None:
        """The SDK's resend of `e`: an unused request with the same bytes that reached the proxy before `e`'s answer
        was done (ChatDev's client gave up on it: the 300 s time-out, then the SDK's own retry). A later request with
        the same bytes that came after the answer is another execution, not a resend."""
        done = float(e.get("ts") or 0) + float(e.get("latency_s") or 0)
        return next((x for x in self.reqs if not x.get("_used") and x["seq"] > e["seq"]
                     and x["req_text"] == e["req_text"] and float(x.get("ts") or 0) < done), None)

    def uv_outcome(self, cmd: list, cwd: str, timeout: float, env: dict[str, str] | None) -> dict[str, Any]:
        if not self.current_uv:
            raise T.NotCovered(f"a uv command the world log doesn't have ({cmd})")
        line = self.current_uv.pop(0)
        want = {"cmd": cmd, "cwd": cwd, "timeout": timeout}
        got = {"cmd": line["cmd"], "cwd": line["cwd"], "timeout": line["timeout"]}
        if want != got:
            self.tally.problem(f"uv command differs: copy {want} vs ChatDev {got}")
        envs = line.get("env_overrides")
        if (env or None) != (envs or None) and not (env == {} and envs == {}):
            self.tally.problem(f"uv environment differs: copy {env} vs ChatDev {envs}")
        return T.raw_outcome(line)

    def tool(self, node: str, name: str, args: dict[str, Any]) -> tuple[bool, str]:
        t = self.world.take(node, name, args)
        if t is None and self.world.end is None:
            self.ended = (f"{node}: {name}: the world log ends before this call finished (the trial was stopped "
                          "while it ran)")
            raise HostEnd(self.ended)
        if t is None:
            raise T.NotCovered(f"a call with {json.dumps(args, ensure_ascii=False)[:200]} the world log doesn't have")
        logged_ok, logged = T.logged_text(t)
        if name not in T.UV_TOOLS:
            return logged_ok, logged
        self.current_uv = list(t["uv"])
        self.uv.ws.world = t
        try:
            ok, text = True, T.text_of(self.uv.call(name, args))
        except T.NotCovered:
            raise
        except Exception as e:  # noqa: BLE001  (the ported function's own errors, as ChatDev's)
            ok, text = False, str(e)
        if self.current_uv:
            self.tally.problem(f"{name}: {len(self.current_uv)} uv command(s) of the world log not run by the copy")
        if (ok, text) != (logged_ok, logged):
            self.tally.problem(f"{name} ({node}): the ported result differs from ChatDev's: copy {text[:300]!r} vs "
                               f"ChatDev {logged[:300]!r}")
        return ok, text


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <mouseion-world.jsonl> (the run's world log)")
    r = Replay(path, opt)
    rep, t, w = r.report, r.tally, r.world
    rep.add(f"task {w.start['task']!r}; model {r.model_id}; workspace {w.start['code_workspace']}")

    def trace(ev: str, nid: str) -> None:
        r.wo.trace(ev, nid)
        if ev == "start":
            r.ran.append(nid)
    final = None
    try:
        final = r.run(w.start["prompt"], trace)
        reason = "done"
    except HostEnd as e:
        reason = f"host_end: {r.ended or e}"
    except InfraFailure as e:
        reason = f"infra_failure: {e}"
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    if r.races:
        rep.add(f"queues whose order was a race of parallel nodes, settled by the recording: {r.races}")
    if r.uv.ws.links:
        rep.add(f"uv_run paths through symbolic links in the workspace (from the world log): {r.uv.ws.links}")
    world_end = w.end or {}
    if reason == "done":
        complete = True
        rep.add(f"the copy's graph ends where ChatDev's does ({len(r.ran)} nodes, {len(r.logs)} agent runs)")
        if not w.end:
            t.problem("the world log has no end line: ChatDev's run didn't finish")
        elif world_end.get("error"):
            t.problem(f"ChatDev's run ended with an error the copy doesn't predict: {world_end['error']}")
        if r.ran != w.node_starts:
            n = next((j for j, (a, b) in enumerate(zip(r.ran, w.node_starts)) if a != b),
                     min(len(r.ran), len(w.node_starts)))
            t.problem(f"node order differs at {n}: copy {r.ran[n:n + 3]} vs ChatDev {w.node_starts[n:n + 3]}")
    else:
        complete = False
        rep.add(f"the copy stops: {reason}")
        if w.end is not None and not world_end.get("error"):
            t.problem("ChatDev's run finished (the world log's end line), so the recording is whole: the copy stops "
                      "early")
    unsent = sum(1 for e in r.reqs if not e.get("_used"))
    if unsent and complete:
        t.problem(f"not replayed: {unsent} Responses request(s) of the recording")
    if w.unused() and complete:
        t.problem(f"not replayed: {w.unused()} tool call(s) of the world log")
    if w.stray_uv:
        t.problem(f"{w.stray_uv} uv line(s) of the world log belong to no tool call")
    rep.add(verdict.token(t.problems, complete, t.same_bytes, t.compared, what="Responses requests"))
    rep.add(verdict.wire_coverage(t.problems, unsent if complete else 0, complete,
                                  "by execution: the first request's body, then prefix"))
    if getattr(opt, "log", None):
        with open(opt.log, "w", encoding="utf-8") as f:
            for nid, log in r.logs:
                f.write(json.dumps({"node": nid, "log": getattr(log, "entries", None)}, ensure_ascii=False,
                                   default=str) + "\n")
    _ = final
    return rep.finish(t.problems == 0 and not (unsent and complete), getattr(opt, "report", None))


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    url = opt.base_url.rstrip("/") + "/responses"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}

    class Live(ChatDev):
        def send(self, ex: Execution, b: dict[str, Any]) -> str:
            return lives.post(url, wire.dumps(b), headers, timeout=300)

        def tool(self, node: str, name: str, args: dict[str, Any]) -> tuple[bool, str]:
            return False, "Mouseion's runner has no world: tools refuse"

    host = Live(cli.model_id(opt.model, prefix=""))
    final = host.run(opt.task)
    print(final.text_content() if final else "(no output)")
    return 0


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=replay_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
