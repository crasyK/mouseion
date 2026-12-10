"""ChatDev 2.2.0's workflow runtime, ported for the rebuild's host: the graph of a workflow file (nodes, edges, cycles),
its scheduler (layers, cycles inside cycles, loop counters), and how messages travel along edges into each node's
input queue. Fausth has no graph of agents; this is the part of ChatDev the harness files can't hold (NOTES.md gap 1).

Ported from OpenBMB/ChatDev v2.2.0 (Apache License 2.0, Copyright the ChatDev authors): workflow/graph.py
(GraphExecutor._execute_node, _restore_context_trace, the pseudo edge), workflow/graph_manager.py (edges, start
nodes), workflow/cycle_manager.py (CycleDetector, CycleManager), workflow/topology_builder.py, workflow/executor/
cycle_executor.py, entity/configs/node/node.py (Node, EdgeLink: inputs, triggers, context windows),
runtime/edge/conditions/{base,keyword_manager}.py, runtime/node/executor/{literal,passthrough,loop_counter}_executor.py
and entity/messages.py (Message, MessageBlock). Only what ChatDev_v1.yaml uses: agent, literal, passthrough and
loop_counter nodes; `true` and keyword conditions; no processors, dynamic edges, subgraphs, memory or thinking.

ChatDev runs the items of a layer in threads. This port runs them one after another, in an order the host chooses
(`order`): the replay takes it from the world log's node lines (the order ChatDev's threads started them), so the
port follows what happened where ChatDev's own order is a race.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable

# ---------------------------------------------------------------- messages (entity/messages.py)


@dataclass
class Block:
    """MessageBlock: only text blocks occur in this workflow (type "text")."""
    type: str = "text"
    text: str | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> str:
        if self.type == "text" and self.text:
            return self.text
        if self.text:
            return self.text
        if "text" in self.data:
            return str(self.data["text"])
        return f"[{self.type} block]"

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"type": self.type}
        if self.text is not None:
            d["text"] = self.text
        if self.data:
            d["data"] = self.data
        return d


@dataclass
class Call:
    """ToolCallPayload."""
    id: str
    function_name: str
    arguments: str
    type: str = "function"

    def to_openai_dict(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "function": {"name": self.function_name, "arguments": self.arguments}}


@dataclass
class Msg:
    """Message: content is a str or a list of Blocks."""
    role: str
    content: Any
    metadata: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[Call] = field(default_factory=list)
    keep: bool = False
    preserve_role: bool = False
    tool_call_id: str | None = None
    name: str | None = None
    # the rebuild's own: the Responses output items this assistant message came from (the wire sends them back)
    raw_items: list[dict[str, Any]] | None = None
    # the rebuild's own: which parallel layer pass delivered it (its place among that pass's messages is a race)
    batch: int | None = None

    def blocks(self) -> list[Block]:
        if self.content is None:
            return []
        if isinstance(self.content, str):
            return [Block("text", self.content)]
        return list(self.content)

    def text_content(self) -> str:
        if self.content is None:
            return ""
        if isinstance(self.content, str):
            return self.content
        return "\n".join(d for d in (b.describe() for b in self.blocks()) if d)

    def clone(self) -> "Msg":
        content = self.content if isinstance(self.content, (str, type(None))) else [copy.deepcopy(b) for b in self.content]
        return Msg(self.role, content, dict(self.metadata), list(self.tool_calls), self.keep, self.preserve_role,
                   self.tool_call_id, self.name, self.raw_items)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"role": self.role}
        d["content"] = [b.to_dict() for b in self.content] if isinstance(self.content, list) else self.content
        if self.name:
            d["name"] = self.name
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.metadata:
            d["metadata"] = self.metadata
        if self.tool_calls:
            d["tool_calls"] = [c.to_openai_dict() for c in self.tool_calls]
        if self.keep:
            d["keep"] = self.keep
        if self.preserve_role:
            d["preserve_role"] = self.preserve_role
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Msg":
        content = d.get("content")
        if isinstance(content, list):
            content = [Block(b.get("type") or "text", b.get("text"), b.get("data") or {}) if isinstance(b, dict)
                       else b for b in content]
        calls = [Call(c.get("id", ""), (c.get("function") or {}).get("name", ""),
                      (c.get("function") or {}).get("arguments", ""), c.get("type", "function"))
                 for c in d.get("tool_calls") or [] if isinstance(c, dict)]
        return cls(d["role"], content, d.get("metadata") or {}, calls, bool(d.get("keep", False)),
                   bool(d.get("preserve_role", False)), d.get("tool_call_id"), d.get("name"))


# ---------------------------------------------------------------- nodes and edges (entity/configs/node/node.py)


@dataclass(eq=False)
class Edge:
    target: "Node"
    trigger: bool = True
    carry_data: bool = True
    keep_message: bool = False
    clear_context: bool = False
    clear_kept_context: bool = False
    condition: Callable[[str], bool] = lambda text: True
    triggered: bool = False


@dataclass(eq=False)
class Node:
    id: str
    type: str
    config: dict[str, Any]
    context_window: int = 0
    input: list[Msg] = field(default_factory=list)
    output: list[Msg] = field(default_factory=list)
    start_triggered: bool = False
    predecessors: list["Node"] = field(default_factory=list)
    successors: list["Node"] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)

    def find_edge(self, node_id: str) -> Edge | None:
        return next((e for e in self.edges if e.target.id == node_id), None)

    def is_triggered(self) -> bool:
        if self.start_triggered:
            return True
        return any(e.target is self and e.trigger and e.triggered for p in self.predecessors for e in p.edges)

    def reset_triggers(self) -> None:
        self.start_triggered = False
        for p in self.predecessors:
            for e in p.edges:
                if e.target is self:
                    e.triggered = False

    def clear_input(self, *, preserve_kept: bool = False, context_window: int = 0) -> None:
        if not preserve_kept:
            self.input = []
            return
        if context_window < 0:
            return
        if context_window == 0:
            self.input = [m for m in self.input if m.keep]
            return
        keep_count = sum(1 for m in self.input if m.keep)
        allowed = max(0, context_window - keep_count)
        drop = max(0, sum(1 for m in self.input if not m.keep) - allowed)
        out = []
        for m in self.input:
            if m.keep:
                out.append(m)
            elif drop > 0:
                drop -= 1
            else:
                out.append(m)
        self.input = out

    def clear_inputs_by_flag(self, *, drop_non_keep: bool, drop_keep: bool) -> None:
        if not drop_non_keep and not drop_keep:
            return
        self.input = [m for m in self.input if not ((m.keep and drop_keep) or (not m.keep and drop_non_keep))]


def condition_of(raw: Any) -> Callable[[str], bool]:
    """'true' or a keyword condition (runtime/edge/conditions/keyword_manager.py)."""
    if raw in (None, True, "true"):
        return lambda text: True
    if isinstance(raw, dict) and raw.get("type") == "keyword":
        c = raw.get("config") or {}
        cs = bool(c.get("case_sensitive", True))
        any_kw = list(c.get("any") or [])
        none_kw = list(c.get("none") or [])
        if c.get("regex"):
            raise ValueError("regex keyword conditions are not ported")
        p_any = any_kw if cs else [k.lower() for k in any_kw]
        p_none = none_kw if cs else [k.lower() for k in none_kw]

        def evaluate(text: str) -> bool:
            hay = text if cs else text.lower()
            for k in p_none:
                if k and k in hay:
                    return False
            for k in p_any:
                if k and k in hay:
                    return True
            return not any_kw
        return evaluate
    raise ValueError(f"condition {raw!r} is not ported")


# ---------------------------------------------------------------- the graph (workflow/graph_manager.py)


class Graph:
    def __init__(self, design: dict[str, Any]) -> None:
        g = design["graph"]
        self.nodes: dict[str, Node] = {}
        for nd in g["nodes"]:
            if nd["id"] in self.nodes:
                continue
            self.nodes[nd["id"]] = Node(nd["id"], nd["type"], nd.get("config") or {}, int(nd.get("context_window", 0) or 0))
        for ed in g["edges"]:
            src, dst = self.nodes.get(ed["from"]), self.nodes.get(ed["to"])
            if src is None or dst is None:
                continue
            if ed.get("process") or ed.get("dynamic"):
                raise ValueError("edge processors and dynamic edges are not ported")
            if dst not in src.successors:
                src.successors.append(dst)
            link = Edge(dst, bool(ed.get("trigger", True)), bool(ed.get("carry_data", True)),
                        bool(ed.get("keep_message", False)), bool(ed.get("clear_context", False)),
                        bool(ed.get("clear_kept_context", False)), condition_of(ed.get("condition", "true")))
            old = src.find_edge(dst.id)
            if old is not None:
                old.trigger, old.carry_data, old.keep_message = link.trigger, link.carry_data, link.keep_message
                old.clear_context, old.clear_kept_context, old.condition = (link.clear_context, link.clear_kept_context,
                                                                           link.condition)
            else:
                src.edges.append(link)
            if src not in dst.predecessors:
                dst.predecessors.append(src)
        self.start = list(g.get("start") or [])
        if not self.start:
            raise ValueError("no start node")
        self.end = list(g.get("end") or [])
        self.cycles = detect_cycles(self.nodes)
        self.cycle_entry: dict[int, str | None] = {i: None for i in range(len(self.cycles))}
        if self.cycles:
            self.order = topological_super(self.nodes, [(n.id, e.target.id) for n in self.nodes.values() for e in n.edges],
                                           self.cycles)
        else:
            self.order = dag_layers(self.nodes)


def detect_cycles(nodes: dict[str, Node]) -> list[set[str]]:
    """CycleDetector: Tarjan over the nodes in their order, successors in edge order; SCCs of more than one node or
    with a self-loop."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    cycles: list[set[str]] = []
    counter = [0]

    def strong(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        node = nodes.get(v)
        if node is None:
            return
        for e in node.edges:
            w = e.target.id
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp: set[str] = set()
            while True:
                w = stack.pop()
                on.discard(w)
                comp.add(w)
                if w == v:
                    break
            if len(comp) > 1 or any(e.target.id == v for e in node.edges):
                cycles.append(comp)

    for v in nodes:
        if v not in index:
            strong(v)
    return cycles


def dag_layers(nodes: dict[str, Node]) -> list[list[dict[str, Any]]]:
    deg = {i: len(n.predecessors) for i, n in nodes.items()}
    frontier = [i for i, d in deg.items() if d == 0]
    layers = []
    while frontier:
        layers.append([{"type": "node", "node_id": i} for i in frontier])
        nxt = []
        for i in frontier:
            for s in nodes[i].successors:
                deg[s.id] -= 1
                if deg[s.id] == 0:
                    nxt.append(s.id)
        frontier = nxt
    return layers


def topological_super(nodes: dict[str, Node], edges: list[tuple[str, str]], cycles: list[set[str]]
                      ) -> list[list[dict[str, Any]]]:
    supers: dict[str, set[str]] = {}
    of: dict[str, str] = {}
    for i, c in enumerate(cycles):
        supers[f"super_cycle_{i}"] = set()
        for n in c:
            of[n] = f"super_cycle_{i}"
    for n in nodes:
        if n not in of:
            supers[f"node_{n}"] = set()
            of[n] = f"node_{n}"
    for a, b in edges:
        if a not in nodes or b not in nodes:
            continue
        if of[a] != of[b]:
            supers[of[b]].add(of[a])
    deg = {s: len(p) for s, p in supers.items()}
    ready = [s for s, d in deg.items() if d == 0]
    layers = []
    while ready:
        cur, ready = ready[:], []
        items = []
        for s in cur:
            if s.startswith("super_cycle_"):
                k = int(s[len("super_cycle_"):])
                items.append({"type": "cycle", "index": k, "nodes": list(cycles[k])})
            else:
                items.append({"type": "node", "node_id": s[len("node_"):]})
            for dep in supers:
                if s in supers[dep]:
                    supers[dep].remove(s)
                    deg[dep] -= 1
                    if deg[dep] == 0:
                        ready.append(dep)
        if items:
            layers.append(items)
    return layers


# ---------------------------------------------------------------- execution (workflow/graph.py, cycle_executor.py)


class Scheduler:
    """Runs a Graph. `agent(node, inputs)` executes an agent node and returns its output messages; `order(items)`
    puts a layer's items in the order they run (ChatDev starts them together in threads)."""

    def __init__(self, graph: Graph, agent: Callable[[Node, list[Msg]], list[Msg]],
                 order: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None,
                 skip: Callable[[dict[str, Any]], bool] | None = None,
                 trace: Callable[[str, str], None] | None = None,
                 arrange: Callable[[Node], None] | None = None) -> None:
        self.g, self.agent = graph, agent
        self.arrange = arrange
        self.batch: int | None = None
        self.nbatch = 0
        self.order = order or (lambda items: items)
        self.skip_after_stop = skip or (lambda item: True)
        self.trace = trace or (lambda event, node: None)
        self.counters: dict[str, int] = {}

    # -- GraphExecutor.run
    def run(self, task: str) -> Msg | None:
        initial = [Msg("user", task, {"source": "TASK"})]
        start = set(self.g.start)
        for nid, node in self.g.nodes.items():
            node.reset_triggers()
            if nid in start:
                node.start_triggered = True
                node.clear_input()
                for m in initial:
                    node.input.append(m.clone())
        if self.g.cycles:
            for layer in self.g.order:
                for item in self._items(layer):
                    if item["type"] == "node":
                        node = self.g.nodes[item["node_id"]]
                        if node.is_triggered():
                            self.execute_node(node)
                    else:
                        self._cycle_top(item)
        else:
            for layer in self.g.order:
                for item in self._items(layer):
                    node = self.g.nodes[item["node_id"]]
                    if node.is_triggered():
                        self.execute_node(node)
        return self.final()

    def final(self) -> Msg | None:
        for nid in self.g.end:
            n = self.g.nodes.get(nid)
            if n is not None and n.output:
                return n.output[-1].clone()
        sinks = [n for n in self.g.nodes.values() if not n.successors]
        if sinks and sinks[0].output:
            return sinks[0].output[-1].clone()
        return None

    # -- CycleExecutor
    def _cycle_top(self, item: dict[str, Any]) -> None:
        k, nodes = item["index"], item["nodes"]
        initial = self._entry(k, nodes)
        if initial is None:
            return
        self._iterate(nodes, initial, 100)

    def _entry(self, k: int | None, nodes: list[str]) -> str | None:
        found = []
        for nid in nodes:
            node = self.g.nodes[nid]
            for p in node.predecessors:
                if p.id not in nodes:
                    e = p.find_edge(nid)
                    if e and e.trigger and e.triggered:
                        found.append(nid)
                        break
        if not found:
            return None   # no configured entries in this workflow (its start nodes are outside every cycle)
        if len(found) > 1:
            raise RuntimeError(f"cycle has multiple triggered entry nodes: {found}")
        return found[0]

    def _iterate(self, cycle_nodes: list[str], initial: str, max_iterations: int) -> set[str]:
        it = 0
        while it < max_iterations:
            inner = [c for c in detect_cycles(self._scoped(cycle_nodes, clear_entry=initial)) if len(c) > 1]
            layers = self._scope_layers(cycle_nodes, initial, inner, first=(it == 0))
            external = self._run_layers(layers, cycle_nodes, initial, first=(it == 0))
            if external:
                return external
            if not self._retriggered(initial, cycle_nodes):
                break
            it += 1
        return set()

    def _scoped(self, scope: list[str], clear_entry: str | None) -> dict[str, Node]:
        """_build_scoped_nodes: shallow copies keeping in-scope trigger edges (none into clear_entry)."""
        s = set(scope)
        out: dict[str, Node] = {}
        for nid in scope:
            orig = self.g.nodes[nid]
            n = copy.copy(orig)
            n.edges = [e for e in orig.edges if e.target.id in s and e.trigger and e.target.id != clear_entry]
            if nid == clear_entry:
                n.predecessors = []
            else:
                preds = []
                for p in orig.predecessors:
                    if p.id in s:
                        e = p.find_edge(nid)
                        if e and e.trigger:
                            preds.append(p)
                n.predecessors = preds
            n.successors = [x for x in orig.successors if x.id in s and x.id != clear_entry
                            and any(e.target.id == x.id and e.trigger for e in orig.edges)]
            out[nid] = n
        # Tarjan follows edge targets by id; scoped copies keep pointing at the real nodes, which is what ChatDev's
        # detector sees too (it looks successors up by `edge_link.target.id` in the scoped dict).
        return out

    def _scope_layers(self, scope: list[str], initial: str, inner: list[set[str]], first: bool
                      ) -> list[list[dict[str, Any]]]:
        sn = self._scoped(scope, None)
        if first:
            sn[initial].predecessors = []
        else:
            for nid in scope:
                if self.g.nodes[nid].is_triggered():
                    sn[nid].predecessors = []
        exclude = {initial} if first else {nid for nid in scope if self.g.nodes[nid].is_triggered()}
        edges = [(nid, e.target.id) for nid in scope for e in sn[nid].edges if e.target.id not in exclude]
        if not inner:
            return dag_layers(sn)
        return topological_super(sn, edges, inner)

    def _run_layers(self, layers: list[list[dict[str, Any]]], scope: list[str], initial: str, first: bool) -> set[str]:
        s = set(scope)
        external: set[str] = set()
        stopped = False
        for layer in layers:
            if stopped:
                break
            for item in self._items(layer):
                if stopped and self.skip_after_stop(item):
                    continue
                if item["type"] == "node":
                    nid = item["node_id"]
                    t = self._cycle_node(nid, s, force=first and nid == initial)
                    if t:
                        external |= t
                        stopped = True
                else:
                    inner_nodes = item["nodes"]
                    ini = self._entry(None, inner_nodes)
                    if ini is None:
                        continue
                    ext = self._iterate(inner_nodes, ini, 100)
                    f = {x for x in ext if x not in s}
                    if f:
                        external |= f
                        stopped = True
        if external:
            for nid in s:
                self.g.nodes[nid].reset_triggers()
        return external

    def _cycle_node(self, nid: str, scope: set[str], force: bool) -> set[str]:
        node = self.g.nodes[nid]
        if not force and not node.is_triggered():
            return set()
        for e in node.edges:
            e.triggered = False
        self.execute_node(node)
        return {e.target.id for e in node.edges if e.target.id not in scope and e.triggered}

    def _retriggered(self, initial: str, cycle_nodes: list[str]) -> bool:
        node = self.g.nodes[initial]
        for p in node.predecessors:
            if p.id in cycle_nodes:
                e = p.find_edge(initial)
                if e and e.trigger and e.triggered:
                    return True
        return False

    def _items(self, layer: list[dict[str, Any]]):
        """A layer's items in the order they run; the messages the items of a parallel layer (more than one item)
        deliver carry that pass's batch number, nested sequential layers keep it."""
        outer = self.batch
        if len(layer) > 1:
            self.nbatch += 1
            b = self.nbatch
        else:
            b = outer
        try:
            for item in self.order(layer):
                self.batch = b
                yield item
        finally:
            self.batch = outer

    # -- GraphExecutor._execute_node
    def execute_node(self, node: Node) -> None:
        if node.type == "agent" and self.arrange is not None:
            self.arrange(node)   # the host settles the race of messages delivered by one parallel pass
        inputs = node.input
        node.reset_triggers()
        self.trace("start", node.id)
        outputs = [self._ensure_source(m, node.id) for m in self.process(node, inputs)]
        self.trace("end", node.id)
        for m in outputs:
            node.output.append(m)
        first = outputs[0] if outputs else None
        restored = False
        trace = first.metadata.get("context_trace") if first is not None else None
        if node.context_window != 0 and trace:
            restored = self._restore(node, trace)
        if node.context_window != -1:
            node.clear_input(preserve_kept=True, context_window=node.context_window)
        for m in outputs:
            for e in list(node.edges):
                self._edge(e, m, node)
        if outputs and node.context_window != 0 and not restored:
            pseudo = Edge(node, trigger=False)
            for m in outputs:
                self._edge(pseudo, m, node)

    @staticmethod
    def _ensure_source(m: Msg, nid: str) -> Msg:
        c = m.clone()
        c.metadata = dict(m.metadata)
        c.metadata.setdefault("source", nid)
        return c

    def _restore(self, node: Node, trace: list[dict[str, Any]]) -> bool:
        n = 0
        for entry in trace:
            if not isinstance(entry, dict):
                continue
            m = Msg.from_dict(entry)
            if m.role not in ("user", "assistant"):
                continue
            c = m.clone()
            c.metadata = dict(c.metadata)
            c.metadata.setdefault("source", node.id)
            node.input.append(c)
            n += 1
        return n > 0

    def _edge(self, e: Edge, result: Msg, frm: Node) -> None:
        """EdgeConditionManager._process_with_condition."""
        target = e.target
        try:
            met = bool(e.condition(result.text_content()))
        except Exception:  # noqa: BLE001
            met = True
        if not met:
            return
        target.clear_inputs_by_flag(drop_non_keep=e.clear_context, drop_keep=e.clear_kept_context)
        if e.carry_data:
            p = result.clone()
            if not p.preserve_role:
                p.role = "assistant" if frm.id == target.id else "user"
            p.metadata = dict(p.metadata)
            p.metadata["source"] = frm.id
            if e.keep_message:
                p.keep = True
            p.batch = self.batch
            target.input.append(p)
        if e.trigger:
            e.triggered = True

    # -- the node executors
    def process(self, node: Node, inputs: list[Msg]) -> list[Msg]:
        t = node.type
        if t == "agent":
            return self.agent(node, inputs)
        if t == "literal":
            return [Msg(node.config.get("role", "user"), node.config.get("content", ""), {"source": node.id},
                        preserve_role=True)]
        if t == "passthrough":
            if not inputs:
                return [Msg("user", "")]
            if node.config.get("only_last_message", True):
                return [inputs[-1].clone()]
            return [m.clone() for m in inputs]
        if t == "loop_counter":
            mx = int(node.config.get("max_iterations", 10))
            self.counters[node.id] = self.counters.get(node.id, 0) + 1
            count = self.counters[node.id]
            if count < mx:
                return []
            if node.config.get("reset_on_emit", True):
                self.counters[node.id] = 0
            return [Msg("assistant", node.config.get("message") or f"Loop limit reached ({mx})",
                        {"loop_counter": {"count": count, "max": mx, "reset_on_emit": node.config.get("reset_on_emit", True)}})]
        raise ValueError(f"node type {t!r} is not ported")


class WorldOrder:
    """A Scheduler `order` that follows the node starts in ChatDev's world log: a layer's items run in the order their
    first node started after the nodes the copy has started so far (`seen`, fed by the Scheduler's trace). The order of
    the messages racing threads leave in a common successor's queue isn't in the log (ChatDev delivers a result when
    its thread's future is collected): the host settles it (`arrange`)."""

    def __init__(self, starts: list[str]):
        self.starts = starts
        self.seen = 0

    def trace(self, event: str, node_id: str) -> None:
        if event == "start":
            self.seen += 1

    def _nodes(self, item: dict[str, Any]) -> set[str]:
        return {item["node_id"]} if item["type"] == "node" else set(item.get("nodes", []))

    def __call__(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        def key(pair):
            i, item = pair
            ids = self._nodes(item)
            pos = next((j for j in range(self.seen, len(self.starts)) if self.starts[j] in ids), len(self.starts))
            return (pos, i)
        return [item for _, item in sorted(enumerate(items), key=key)]


def arrangements(msgs: list[Msg], cap: int = 120):
    """The orders a node's queue could have had: the given one first, then every order of each run of adjacent
    messages that one parallel pass delivered (same `batch`), the runs permuted independently (at most `cap`)."""
    import itertools
    groups: list[tuple[int, int]] = []
    i = 0
    while i < len(msgs):
        j = i
        while msgs[i].batch is not None and j + 1 < len(msgs) and msgs[j + 1].batch == msgs[i].batch:
            j += 1
        if j > i:
            groups.append((i, j + 1))
        i = j + 1
    yield list(msgs)
    if not groups:
        return
    n = 0
    for perms in itertools.product(*[list(itertools.permutations(msgs[a:b])) for a, b in groups]):
        out: list[Msg] = []
        last = 0
        for (a, b), p in zip(groups, perms):
            out += msgs[last:a] + list(p)
            last = b
        out += msgs[last:]
        n += 1
        if n > cap:
            return
        yield out
