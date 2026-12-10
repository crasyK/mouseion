"""R&D-Agent 1.0.0's data science loop (`rdagent data_science --competition <task> --loop-n <n>`), ported for the copy:
the scenario, the trace, the proposal (DSProposalV2ExpGen behind ParallelMultiTraceExpGen), the pipeline coder
(CoSTEER with its knowledge base V2 and graph), the runner (DSCoSTEERRunner), the feedback (DSExperiment2Feedback)
and the loop's skip and record logic, for the settings the recordings use (coder_on_whole_pipeline, one trace,
no planner, no idea pool, no critique; NOTES.md lists what isn't rebuilt).

Everything the code environment answers comes from the world log (World): each Env.run in order (the command must
be the copy's), with its stdout, exit code, running time and the files it left; pandas' readings of scores.csv; the
data folder's description; the token counts; the wall clock at each CoSTEER time check. Every model call goes
through `llm` (run.py): one engine run per chat call, embeddings through the host.

Ported from R&D-Agent (rdagent 1.0.0, MIT License, Copyright (c) Microsoft Corporation).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import math
import re
import uuid
from pathlib import Path
from typing import Any

import rd_text as rt

PIPELINE_TARGET = "Dict[str, str | List[str] | Dict[str, str]]"
WEIGHTS = {"alignment_score": 0.2, "impact_score": 0.4, "novelty_score": 0.2, "feasibility_score": 0.1,
           "risk_reward_balance_score": 0.1}
# DSExperimentPlan()["exp_gen"] (no planner): what the proposal templates read as `plan`
EXP_GEN_PLAN = {"draft": False, "suggest_model_architecture": False, "suggest_model_ensemble": False}
FAILED_TOO_MANY = "This task has failed too many times, skip implementation."
VALUE_CHECK_TYPES = (r"The source dataframe and the ground truth dataframe have different rows count.|The source "
                     r"dataframe and the ground truth dataframe have different index.|Some values differ by more than "
                     r"the tolerance of 1e-6.|No sufficient correlation found when shifting up|Something wrong happens "
                     r"when naming the multi indices of the dataframe.")


# ---------------------------------------------------------------- R&D-Agent's exceptions, and the copy's

class CoderError(Exception):
    caused_by_timeout = False


class RunnerError(Exception):
    pass


class FormatError(Exception):
    pass


class LLMFailed(RuntimeError):
    """_try_create_chat_completion_or_embedding's RuntimeError after its tries (or the recording ended)."""


class NotCovered(Exception):
    """A path of R&D-Agent the copy doesn't rebuild."""


class OrderMismatch(Exception):
    """The world log doesn't answer what the copy asks (another command, another order)."""


# ---------------------------------------------------------------- the world log

class World:
    def __init__(self, path: str, tokens: str | None = None) -> None:
        self.entries = [json.loads(x) for x in Path(path).read_text("utf-8").splitlines() if x.strip()]
        self.start = next(e for e in self.entries if e["kind"] == "start")
        self.end = next((e for e in self.entries if e["kind"] == "end"), None)
        self.runs: list[dict[str, Any]] = []
        for i, e in enumerate(self.entries):
            if e["kind"] == "env_run":
                nxt = self.entries[i + 1] if i + 1 < len(self.entries) else None
                if nxt is not None and nxt["kind"] == "scores" and nxt["local_path"] == e["local_path"]:
                    e["_scores"] = nxt
                self.runs.append(e)
        self.run_i = 0
        self.descriptions = [e for e in self.entries if e["kind"] == "description"]
        self.folders = [e for e in self.entries if e["kind"] == "data_folder"]
        self.test_eval = {k: e[k] for e in self.entries if e["kind"] == "test_eval"
                          for k in ("sample_submission_name", "enabled") if k in e}
        self.steps = [e for e in self.entries if e["kind"] == "evolve_step"]
        self.tokens: dict[str, int] = {}
        for e in self.entries:
            if e["kind"] == "tokens":
                self.tokens[e["sha256"]] = e["tokens"]
        if tokens:   # a supplement for a world log made before the launcher logged the counts (NOTES.md)
            for x in Path(tokens).read_text("utf-8").splitlines():
                if x.strip():
                    e = json.loads(x)
                    self.tokens.setdefault(e["sha256"], e["tokens"])
        self.embeds = [e for e in self.entries if e["kind"] == "embed"]
        self.ranks = [e for e in self.entries if e["kind"] == "rank"]
        self.picks = [e for e in self.entries if e["kind"] == "rank_pick"]
        self.desc_i = self.folder_i = self.step_i = self.embed_i = self.rank_i = self.pick_i = 0

    def env_run(self, entry: str, timeout: Any) -> dict[str, Any]:
        if self.run_i >= len(self.runs):
            raise OrderMismatch(f"the copy runs {entry!r}; the world log holds no more runs")
        e = self.runs[self.run_i]
        self.run_i += 1
        if e["entry_arg"] != entry:
            raise OrderMismatch(f"the copy runs {entry!r}; the world log's run {self.run_i} is {e['entry_arg']!r}")
        if e.get("timeout") != timeout:
            raise OrderMismatch(f"{entry!r}: timeout {e.get('timeout')!r} in the world log, the copy's {timeout!r}")
        return e

    def description(self, fallback: Any) -> str:
        if self.desc_i < len(self.descriptions):
            e = self.descriptions[self.desc_i]
            self.desc_i += 1
            return e["text"]
        if self.descriptions:
            raise OrderMismatch("the copy reads the description again; the world log holds no more reads")
        return fallback()

    def data_folder(self) -> str:
        if self.folder_i >= len(self.folders):
            raise OrderMismatch("the copy describes the data folder; the world log holds no more descriptions")
        e = self.folders[self.folder_i]
        self.folder_i += 1
        return e["text"]

    def evolve_step(self, developer: str, step: int) -> dict[str, Any] | None:
        if not self.steps:
            return None                     # an early log (the smoke) has no evolve_step entries
        if self.step_i >= len(self.steps):
            raise OrderMismatch(f"{developer} step {step}: the world log holds no more evolve steps")
        e = self.steps[self.step_i]
        self.step_i += 1
        if (e["developer"], e["step"]) != (developer, step):
            raise OrderMismatch(f"{developer} step {step}: the world log's is {e['developer']} step {e['step']}")
        return e

    def embed(self, source: list[str], target: list[str]) -> dict[str, Any] | None:
        if not self.embeds:
            return None
        if self.embed_i >= len(self.embeds):
            raise OrderMismatch("the copy compares embeddings; the world log holds no more comparisons")
        e = self.embeds[self.embed_i]
        self.embed_i += 1
        if (e["source"], e["target"]) != (source, target):
            raise OrderMismatch("the copy's embedding comparison isn't the world log's next one")
        return e

    def rank(self) -> dict[str, Any] | None:
        if self.rank_i >= len(self.ranks):
            return None
        e = self.ranks[self.rank_i]
        self.rank_i += 1
        return e

    def pick(self) -> dict[str, Any] | None:
        if self.pick_i >= len(self.picks):
            return None
        e = self.picks[self.pick_i]
        self.pick_i += 1
        return e

    def left(self) -> list[str]:
        out = []
        if self.run_i < len(self.runs):
            out.append(f"{len(self.runs) - self.run_i} run(s) from {self.runs[self.run_i]['entry_arg']!r}")
        if self.steps and self.step_i < len(self.steps):
            out.append(f"{len(self.steps) - self.step_i} evolve step(s)")
        if self.embeds and self.embed_i < len(self.embeds):
            out.append(f"{len(self.embeds) - self.embed_i} embedding comparison(s)")
        return out


# ---------------------------------------------------------------- the code environment (utils/env.py), replayed

class EnvResult:
    def __init__(self, e: dict[str, Any], loop: "Loop") -> None:
        self.e = e
        self.full_stdout: str = e["full_stdout"]
        self.exit_code: int = e["exit_code"]
        self.running_time: float = e["running_time"]
        self.loop = loop

    @property
    def stdout(self) -> str:
        return self.loop.truncated(self.full_stdout)


class Env:
    def __init__(self, timeout: Any, volumes: dict[str, str] | None = None) -> None:
        self.timeout = timeout
        self.volumes = volumes or {}


class Knowledge:
    """CoSTEERKnowledge: the task, a copy of the workspace, the feedback."""

    def __init__(self, target_task: rt.Task, implementation: rt.Workspace, feedback: Any) -> None:
        self.target_task = target_task
        self.implementation = copy.deepcopy(implementation)
        self.feedback = feedback

    def get_implementation_and_feedback_str(self) -> str:
        return (f"------------------implementation code:------------------\n{self.implementation.all_codes}\n"
                f"------------------implementation feedback:------------------\n{self.feedback!s}\n")


# ---------------------------------------------------------------- the knowledge graph (components/knowledge_management)

class Node:
    def __init__(self, content: str = "", label: str = "") -> None:
        self.content, self.label = content, label
        self.id = str(uuid.uuid3(uuid.NAMESPACE_DNS, str(content)))
        self.embedding: list[float] | None = None
        self.neighbors: list[Node] = []

    def add_neighbor(self, node: "Node") -> None:
        if node not in self.neighbors:
            self.neighbors.append(node)
        if self not in node.neighbors:
            node.neighbors.append(self)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """1 - scipy.spatial.distance.cosine(a, b) (float64; NOTES.md: summation order)."""
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return 1.0 - (1.0 - dot / (na * nb))


class Graph:
    """UndirectedGraph with its PDVectorBase: nodes by id, the vector base's rows in insertion order."""

    def __init__(self, loop: "Loop", owner: str) -> None:
        self.nodes: dict[str, Node] = {}
        self.vectors: list[Node] = []
        self.loop, self.owner = loop, owner

    def _embed(self, node: Node) -> None:
        if node.embedding is None:
            node.embedding = self.loop.llm.embed([node.content], f"{self.owner} graph: embed a {node.label} node")[0]

    def find_node(self, content: str, label: str) -> Node | None:
        for n in self.nodes.values():
            if n.content == content and n.label == label:
                return n
        return None

    def add_node(self, node: Node, neighbor: Node | None = None) -> None:
        if (t := self.nodes.get(node.id)) is not None:
            node = t
        elif (t := self.find_node(node.content, node.label)) is not None:
            node = t
        else:
            self._embed(node)
            self.vectors.append(node)
            self.nodes[node.id] = node
        if neighbor is not None:
            if (t := self.nodes.get(neighbor.id)) is not None:
                neighbor = t
            elif (t := self.find_node(neighbor.content, node.label)) is not None:   # node.label: R&D-Agent's
                neighbor = t
            else:
                self._embed(neighbor)
                self.vectors.append(neighbor)
                self.nodes[neighbor.id] = neighbor
            node.add_neighbor(neighbor)

    def add_nodes(self, node: Node, neighbors: list[Node]) -> None:
        if not neighbors:
            self.add_node(node)
        else:
            for nb in neighbors:
                self.add_node(node, neighbor=nb)

    def labelled(self, labels: list[str]) -> list[Node]:
        return [n for n in self.nodes.values() if n.label in labels]

    def get_node_by_content(self, content: str) -> Node | None:
        """semantic_search(content, similarity_threshold=0.999): the query is embedded when the base has rows."""
        if not self.vectors:
            return None
        q = self.loop.llm.embed([content], f"{self.owner} graph: embed a search")[0]
        for n in self.vectors:
            if _cosine_similarity(n.embedding, q) > 0.999:
                return self.nodes.get(n.id)
        return None

    def within_steps(self, start: Node, steps: int, labels: list[str] | None, block: bool) -> list[Node]:
        visited: list[Node] = []
        queue = [(start, 0)]
        result: list[Node] = []
        while queue:
            node, cur = queue.pop(0)
            if cur > steps:
                break
            if node not in visited:
                visited.append(node)
                result.append(node)
                for nb in sorted(self.nodes[node.id].neighbors, key=lambda x: x.content):
                    if nb not in visited and not (block and nb.label not in labels):
                        queue.append((nb, cur + 1))
        if labels:
            result = [n for n in result if n.label in labels]
        if start in result:
            result.remove(start)
        return result


class KnowledgeBase:
    """CoSTEERRAGStrategyV2 with its CoSTEERKnowledgeBaseV2 (no component nodes: none are given in the data science
    coders, so analyze_component answers [] without a model call)."""

    def __init__(self, loop: "Loop", owner: str, settings: dict[str, Any]) -> None:
        self.loop, self.owner, self.settings = loop, owner, settings
        self.graph = Graph(loop, owner)
        self.working: dict[str, list[Knowledge]] = {}
        self.errors: dict[str, list[list[Any]]] = {}
        self.success: dict[str, Knowledge] = {}
        self.node_knowledge: dict[str, Knowledge] = {}
        self.components: dict[str, list[Node]] = {}
        self.generated = 0

    def analyze_component(self, info: str) -> list[Node]:
        if self.graph.labelled(["component"]):
            raise NotCovered("component nodes in the knowledge graph (analyze_component asks the model)")
        return []

    def analyze_error(self, text: str, kind: str) -> list[Any]:
        if kind == "execution":
            m = re.search(r'File "(?P<file>.+)", line (?P<line>\d+), in (?P<function>.+)\n\s+(?P<error_line>.+)\n'
                          r'(?P<error_type>\w+): (?P<error_message>.+)', text)
            contents = ([f"ErrorType: {m.group('error_type')}\nError line: {m.group('error_line')}"] if m
                        else ["Undefined Error"])
        else:
            contents = re.findall(VALUE_CHECK_TYPES, text)
        nodes = self.graph.labelled(["error"])
        if not nodes:
            return contents
        out: list[Any] = []
        for c in contents:
            for n in nodes:
                out.append(n if c == n.content else c)
                if out[-1] in out[:-1]:
                    out.pop()
        return out

    def update_success_task(self, info: str) -> None:
        trace = self.working[info]
        record = self.errors.get(info, [])
        desc = Node(info, "task_description")
        self.graph.add_nodes(desc, self.components[info])
        for i, unit in enumerate(trace):
            nbs: list[Node] = [desc]
            if i != len(trace) - 1:
                tn = Node(unit.get_implementation_and_feedback_str(), "task_trace")
                self.node_knowledge[tn.id] = unit
                for j, err in enumerate(record[i]):
                    if isinstance(err, str):
                        q = self.graph.get_node_by_content(err)
                        if q is None:
                            new = Node(err, "error")
                            self.graph.add_node(new)
                            record[i][j] = new
                        else:
                            record[i][j] = q
                nbs.extend(record[i])
                self.graph.add_nodes(tn, nbs)
            else:
                sn = Node(unit.get_implementation_and_feedback_str(), "task_success_implement")
                self.graph.add_nodes(sn, nbs)
                self.node_knowledge[sn.id] = unit

    def generate(self, trace: list["EvoStep"]) -> None:
        if len(trace) == self.generated:
            return
        for step in trace[self.generated:]:
            for k, task in enumerate(step.tasks):
                info = task.get_task_information()
                impl = step.workspaces[k]
                fb = step.feedback[k]
                if impl is None or fb is None:
                    continue
                kn = Knowledge(task, impl, fb)
                if info not in self.success:
                    if info not in self.components:
                        self.components[info] = self.analyze_component(info)
                    self.working.setdefault(info, []).append(kn)
                    if fb.final_decision is True:
                        self.success.setdefault(info, kn)
                        self.update_success_task(info)
                    else:
                        res = (self.analyze_error(fb.return_checking, "value") if fb.return_checking
                               else self.analyze_error(fb.execution, "execution"))
                        self.errors.setdefault(info, []).append(res)
        self.generated = len(trace)

    def query(self, tasks: list[rt.Task]) -> "Queried":
        q = Queried(self.success)
        limit = self.settings["fail_task_trial_limit"]
        for task in tasks:                                   # former_trace_query
            info = task.get_task_information()
            if info not in self.success and info in self.working and len(self.working[info]) >= limit:
                q.failed.add(info)
            if info not in self.success and info not in q.failed and info in self.working:
                former = list(self.working[info])
                i = 1
                while i < len(former):
                    if not former[i].feedback.return_checking and former[i - 1].feedback.return_checking:
                        former.pop(i)
                    else:
                        i += 1
                if self.settings["v2_add_fail_attempt_to_latest_successful_execution"]:
                    raise NotCovered("v2_add_fail_attempt_to_latest_successful_execution")
                q.former[info] = (former[-self.settings["v2_query_former_trace_limit"]:], None)
            else:
                q.former[info] = ([], None)
        for task in tasks:                                   # component_query
            info = task.get_task_information()
            if info in self.success or info in q.failed:
                q.similar[info] = []
                continue
            if info not in self.components:
                self.components[info] = self.analyze_component(info)
            if self.components[info]:
                raise NotCovered("component nodes for a task")
            q.similar[info] = []
            names = list(self.success)
            sims = self.loop.distance([info], names)[0]
            order = sorted(range(len(sims)), key=lambda i: sims[i], reverse=True)
            for i in order:
                kn = self.success[names[i]]
                if kn not in q.similar[info]:
                    q.similar[info].append(kn)
            sampler = self.settings["v2_knowledge_sampler"]
            if sampler > 0 and sampler < 1.0:
                raise NotCovered("a knowledge sampler below 1 (random.uniform)")
            lim = self.settings["v2_query_component_limit"]
            gt = [k for k in q.similar[info] if k.feedback is not None
                  and getattr(k.feedback, "final_decision_based_on_gt", None) is True]
            no_gt = [k for k in q.similar[info] if k not in gt]
            n = max(min(lim // 2 + 1, len(gt)), lim - len(no_gt))
            q.similar[info] = gt[:n] + no_gt[:lim - n]
        for task in tasks:                                   # error_query (its result reaches no prompt here)
            info = task.get_task_information()
            if info in self.success or info in q.failed:
                continue
            last: list[Any] = []
            if info in self.errors and self.errors[info] and q.former[info][0]:
                idx = self.working[info].index(q.former[info][0][-1])
                last = self.errors[info][idx]
            nodes = []
            for err in last:
                if not isinstance(err, Node):
                    err = self.graph.get_node_by_content(err)
                    if err is None:
                        continue
                nodes.append(err)
            if len(nodes) > 1:
                raise NotCovered("an error matching more than one error node (graph intersection)")
            for err in nodes:
                self.graph.within_steps(err, 1, ["task_trace"], True)   # no model call; the pairs reach no prompt
        return q


class Queried:
    def __init__(self, success: dict[str, Knowledge]) -> None:
        self.success = success
        self.failed: set[str] = set()
        self.former: dict[str, tuple[list[Knowledge], Any]] = {}
        self.similar: dict[str, list[Knowledge]] = {}


class EvoStep:
    def __init__(self, tasks: list[rt.Task], workspaces: list[rt.Workspace | None], feedback: list[Any]) -> None:
        self.tasks, self.workspaces, self.feedback = tasks, workspaces, feedback


# ---------------------------------------------------------------- the trace (proposal/exp_gen/base.py, core/proposal.py)

NEW_ROOT: tuple = ()


class Trace:
    def __init__(self) -> None:
        self.hist: list[tuple[rt.Experiment, Any]] = []
        self.dag_parent: list[tuple] = []
        self.current_selection: tuple = (-1,)
        self.uncommitted: dict[int, rt.Experiment] = {}

    def is_new_tree(self, selection: tuple | None = None) -> bool:
        if selection is None:
            selection = self.current_selection
        return selection == NEW_ROOT or len(self.dag_parent) == 0

    def get_parents(self, child: int) -> list[int]:
        if self.is_new_tree((child,)):
            return []
        out: list[int] = []
        cur = child
        while True:
            out.insert(0, cur)
            p = self.dag_parent[cur]
            if not p or p[0] == cur:
                break
            cur = p[0]
        return out

    def parent_exps(self, selection: tuple | None = None) -> list[tuple[rt.Experiment, Any]]:
        if selection is None:
            selection = self.current_selection
        if self.is_new_tree(selection):
            return []
        return [self.hist[i] for i in self.get_parents(selection[0])]

    def search(self, search_type: str = "ancestors", selection: tuple | None = None) -> list[tuple]:
        return self.hist if search_type == "all" else self.parent_exps(selection)

    def leaves(self) -> list[int]:
        parents = {i for ps in self.dag_parent for i in ps}
        return sorted(set(range(len(self.hist))) - parents)

    def sota_fb(self, search_type: str = "ancestors", selection: tuple | None = None) -> tuple | None:
        for exp, fb in self.search(search_type, selection)[::-1]:
            if fb.decision:
                return exp, fb
        return None

    def sota(self, search_type: str = "ancestors", selection: tuple | None = None) -> rt.Experiment | None:
        r = self.sota_fb(search_type, selection)
        return r[0] if r is not None else None

    def last_exp_fb(self) -> tuple | None:
        s = self.search()
        return s[-1] if s else None

    def after_init(self, return_type: str) -> list[tuple]:
        sota, failed = [], []
        for exp, fb in self.search():
            if getattr(fb, "decision", False):
                sota.append((exp, fb))
                failed = []
            else:
                failed.append((exp, fb))
        return {"all": sota + failed, "failed": failed, "sota": sota}[return_type]

    def sibling_exps(self, selection: tuple) -> list[rt.Experiment]:
        ignore = [selection[0]] if selection != NEW_ROOT else []
        touched: list[int] = []
        for i in range(len(self.dag_parent)):
            touched.append(i)
            if self.dag_parent[i] == NEW_ROOT:
                continue
            for p in self.dag_parent[i]:
                touched.remove(p)
        out = []
        for _, exp in self.uncommitted.items():
            out.append(exp)
            if exp.local_selection != NEW_ROOT:
                touched.remove(exp.local_selection[0])
        for i in sorted(set(touched)):
            if i not in ignore:
                out.append(self.hist[i][0])
        return out

    def sync(self, exp: rt.Experiment, fb: Any, loop_id: int) -> None:
        if len(self.hist) == 0 or len(self.current_selection) == 0:
            self.dag_parent.append(())
        else:
            cur = self.current_selection[0]
            if cur == -1:
                cur = len(self.hist) - 1
            self.dag_parent.append((cur,))
        self.hist.append((exp, fb))
        self.uncommitted.pop(loop_id, None)


class Scheduler:
    """RoundRobinScheduler (BaseScheduler.next) for max_trace_num traces."""

    def __init__(self, max_trace_num: int) -> None:
        self.max = max_trace_num
        self.commit = 0
        self.status: dict[Any, int] = {}

    def next(self, trace: Trace) -> tuple:
        for i in range(self.commit, len(trace.dag_parent)):
            p = trace.dag_parent[i]
            if p == NEW_ROOT:
                self.status[NEW_ROOT] = self.status.get(NEW_ROOT, 0) - 1
            else:
                for x in p:
                    self.status[x] = self.status.get(x, 0) - 1
        self.commit = len(trace.hist)
        if len(trace.leaves()) + self.status.get(NEW_ROOT, 0) < self.max:
            self.status[NEW_ROOT] = self.status.get(NEW_ROOT, 0) + 1
            return NEW_ROOT
        for leaf in trace.leaves():
            if self.status.get(leaf, 0) == 0:
                self.status[leaf] = self.status.get(leaf, 0) + 1
                return (leaf,)
        raise NotCovered("no free leaf for the scheduler (it would wait for a parallel loop)")


# ---------------------------------------------------------------- the loop

class Loop:
    def __init__(self, world: World, templates: rt.Templates, llm: Any, report: Any, tasks_fallback: Any) -> None:
        self.world, self.T, self.llm, self.rep = world, templates, llm, report
        s = world.start["settings"]
        self.ds = s["DS_RD_SETTING"]
        self.rda = s["RD_AGENT_SETTINGS"]
        self.llm_settings = s["LLM_SETTINGS"]
        self.competition = self.ds["competition"] or self._argv("--competition")
        self.loop_n = int(self._argv("--loop-n"))
        self.tasks_fallback = tasks_fallback
        self._truncated: dict[str, str] = {}
        self.workspace_paths: dict[int, str] = {}
        costeer = {"fail_task_trial_limit": 20, "v2_query_component_limit": 1, "v2_query_error_limit": 1,
                   "v2_query_former_trace_limit": 3, "v2_add_fail_attempt_to_latest_successful_execution": False,
                   "v2_knowledge_sampler": 1.0}
        self.coder_kb = KnowledgeBase(self, "coder", costeer)
        self.runner_kb = KnowledgeBase(self, "runner", costeer)
        self.trace = Trace()
        self.scheduler = Scheduler(self.ds["max_trace_num"])
        self.loops_done = 0
        self.checks()

    def _argv(self, flag: str) -> str:
        argv = self.world.start["argv"]
        return argv[argv.index(flag) + 1]

    def checks(self) -> None:
        d = self.ds
        want = {"coder_on_whole_pipeline": True, "enable_knowledge_base": False, "enable_planner": False,
                "enable_hypo_critique_rewrite": False, "llm_select_hypothesis": False, "enable_research_rag": False,
                "enable_draft_before_first_sota": False, "enable_model_dump": False, "enable_doc_dev": False,
                "enable_notebook_conversion": False, "enable_mcp_documentation_search": False,
                "if_using_mle_data": False, "sample_data_by_LLM": True, "enable_inject_diverse": False,
                "ensemble_time_upper_bound": False, "only_enable_tuning_in_merge": False,
                "hypothesis_gen": "rdagent.scenarios.data_science.proposal.exp_gen.router.ParallelMultiTraceExpGen",
                "trace_scheduler": "rdagent.scenarios.data_science.proposal.exp_gen.trace_scheduler.RoundRobinScheduler",
                "interactor": "rdagent.components.interactor.SkipInteractor",
                "summarizer": "rdagent.scenarios.data_science.dev.feedback.DSExperiment2Feedback",
                "diversity_injection_strategy":
                    "rdagent.scenarios.data_science.proposal.exp_gen.diversity_strategy.InjectUntilSOTAGainedStrategy"}
        for k, v in want.items():
            if d.get(k) != v:
                raise NotCovered(f"DS_RD_SETTING.{k} = {d.get(k)!r} (the copy rebuilds {v!r})")
        if self.rda["multi_proc_n"] != 1 or self.rda["step_semaphore"] != 1:
            raise NotCovered("parallel steps or processes")
        if self.llm_settings["use_chat_cache"] or self.llm_settings["use_embedding_cache"] \
                or self.llm_settings["use_auto_chat_cache_seed_gen"] or self.llm_settings["reasoning_think_rm"]:
            raise NotCovered("R&D-Agent's chat or embedding cache, or reasoning_think_rm")
        if self.llm_settings["chat_model_map"]:
            raise NotCovered("chat_model_map")

    # -- the code environment

    def truncated(self, full: str) -> str:
        """EnvResult._get_truncated_stdout (cached with pickle by the stdout's md5: the same text, the same answer)."""
        if full not in self._truncated:
            self._truncated[full] = rt.shrink_text(self.filter_redundant_text(full), self.rda["stdout_context_len"],
                                                   self.rda["stdout_line_len"])
        return self._truncated[full]

    def filter_redundant_text(self, stdout: str) -> str:
        """rdagent/utils filter_redundant_text: the regex trimming, then up to 3 rounds of asking the model for
        patterns while the filter prompt is past 10% of chat_token_limit tokens (shrunk to head and tail past 60%)."""
        filtered = rt.trim_redundant(stdout)
        limit = self.llm_settings["chat_token_limit"]
        system = self.T.r("utils.prompts:filter_redundant_text.system")
        for _ in range(3):
            cut = filtered
            user = None
            for __ in range(10):
                user = self.T.r("utils.prompts:filter_redundant_text.user", stdout=cut)
                n = self.token_count(system, user)
                if n < limit * 0.1:
                    return cut
                if n > limit * 0.6:
                    cut = cut[:int(limit * 0.3)] + cut[-int(limit * 0.3):]
                else:
                    break
            try:
                r = json.loads(self.llm.chat(system, user, json_mode=True, target="dict", label="stdout filter"))
            except (NotCovered, OrderMismatch):
                raise
            except Exception as ex:  # noqa: BLE001
                self.rep.add(f"  the stdout filter's call raises ({type(ex).__name__}): R&D-Agent keeps the text")
                break
            needs_sub = r.get("needs_sub", True)
            patterns = r.get("regex_patterns", [])
            new = cut
            for p in patterns if isinstance(patterns, list) else [patterns]:
                new = rt.try_regex_sub(p, new)
            if not needs_sub:
                return new
            filtered = rt.try_regex_sub(r"\s*\n\s*", new, replace_with="\n")
        return filtered

    def token_count(self, system: str, user: str) -> int | None:
        """LiteLLM's token_counter over [system, user], from the world log (sha256 of the messages' JSON)."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        text = json.dumps(messages, ensure_ascii=False)
        sha = hashlib.sha256(text.encode()).hexdigest()
        n = self.world.tokens.get(sha)
        if n is not None:
            return n
        # 3 per message, the role's and the content's tokens, 3 for the reply; a token is at least one byte, so fewer
        # bytes than the first bound means fewer tokens (NOTES.md)
        if len(system.encode()) + len(user.encode()) + 32 < self.llm_settings["chat_token_limit"] * 0.1:
            return 0
        if dump := os.environ.get("RD_DUMP_TOKENS"):   # making a token supplement for an early world log (NOTES.md)
            with open(dump, "a", encoding="utf-8") as f:
                f.write(json.dumps({"sha256": sha, "messages": messages}, ensure_ascii=False) + "\n")
            return 0
        raise NotCovered(f"a filter prompt of {len(user)} characters without its token count in the world log")

    def run(self, ws: rt.Workspace, env: Env, entry: str) -> EnvResult:
        """FBWorkspace.run: prepare, inject, Env.run(entry, workspace) (the world log answers)."""
        e = self.world.env_run(entry, env.timeout)
        key = id(ws)
        if ws.path is None:
            ws.path = e["local_path"]
        elif ws.path != e["local_path"]:
            raise OrderMismatch(f"{entry!r} ran in {e['local_path']}, the copy's workspace is {ws.path}")
        ws.last_run = e
        self.workspace_paths[key] = ws.path
        return EnvResult(e, self)

    def execute(self, ws: rt.Workspace, env: Env, entry: str) -> str:
        return self.run(ws, env, entry).stdout

    def ds_env(self, volumes: dict[str, str] | None = None, timeout: Any = None) -> Env:
        return Env(self.ds["debug_timeout"] if timeout is None else timeout, volumes)

    # -- the scenario (scenarios/data_science/scen/__init__.py)

    def init_scen(self) -> None:
        env = self.ds_env()
        if self.execute(rt.Workspace(), env, "which strace || echo MISSING").strip().endswith("MISSING"):
            raise LLMFailed("`strace` not found in the target environment.")
        if self.execute(rt.Workspace(), env, "python -m coverage --version || echo MISSING").strip().endswith("MISSING"):
            raise LLMFailed("`coverage` module not found or not runnable in the target environment.")
        self.debug_path = f"{self.ds['local_data_path']}/{self.competition}"
        self.metric_name: Any = None
        self.timeout_increase_count = 0
        self.analyse()

    def analyse(self) -> None:
        self.raw_description = self.world.description(lambda: self.tasks_fallback(self.competition))
        self.folder_description = self.world.data_folder()
        system = self.T.r("scenarios.data_science.scen.prompts:competition_description_template.system")
        user = self.T.r("scenarios.data_science.scen.prompts:competition_description_template.user",
                        competition_raw_description=self.raw_description,
                        competition_processed_data_folder_description=self.folder_description)
        r = json.loads(self.llm.chat(system, user, json_mode=True, target="Dict[str, str | int | bool]",
                                     label="competition analysis"))
        self.task_type = r.get("Task Type", "No type provided")
        self.data_type = r.get("Data Type", "No data type provided")
        self.brief_description = r.get("Brief Description", "No brief description provided")
        self.dataset_description = r.get("Dataset Description", "No dataset description provided")
        self.submission_specifications = r.get("Submission Specifications", "No submission requirements provided")
        self.model_output_channel = r.get("Submission channel number to each sample", 1)
        self.metric_description = r.get("Metric Evaluation Description", "No target description provided")
        self.metric_name = r.get("Metric Name", "custom_metric")
        self.metric_direction = r.get("Metric Direction", True)
        longer = False if not self.ds["allow_longer_timeout"] else r.get("Longer time limit required", False)
        self.coder_longer = longer if self.ds["coder_enable_llm_decide_longer_timeout"] else self.ds["allow_longer_timeout"]
        self.runner_longer = (longer if self.ds["runner_enable_llm_decide_longer_timeout"]
                              else self.ds["allow_longer_timeout"])

    def real_debug_timeout(self) -> Any:
        d = self.ds
        if not self.coder_longer:
            return d["debug_timeout"]
        return d["debug_timeout"] * min(d["coder_longer_timeout_multiplier_upper"],
                                        self.timeout_increase_count * d["coder_timeout_increase_stage"] + 1)

    def real_full_timeout(self) -> Any:
        d = self.ds
        if not self.runner_longer:
            return d["full_timeout"]
        return d["full_timeout"] * min(d["runner_longer_timeout_multiplier_upper"],
                                       self.timeout_increase_count // d["runner_timeout_increase_stage_patience"]
                                       * d["runner_timeout_increase_stage"] + 1)

    def background(self) -> str:
        return self.T.r("scenarios.data_science.scen.prompts:competition_background", task_type=self.task_type,
                        data_type=self.data_type, brief_description=self.brief_description,
                        dataset_description=self.dataset_description, model_output_channel=self.model_output_channel,
                        metric_description=self.metric_description)

    def scenario_all_desc(self, eda_output: str | None = None) -> str:
        d = self.ds
        show = d["show_hard_limit"]
        sample = d["sample_data_by_LLM"]
        return self.T.r(
            "scenarios.data_science.scen.prompts:scenario_description", background=self.background(),
            submission_specifications=self.submission_specifications, evaluation=self.metric_description,
            metric_name=self.metric_name, metric_direction=self.metric_direction, raw_description=self.raw_description,
            use_raw_description=d["use_raw_description"],
            time_limit=f"{self.real_full_timeout() / 60 / 60 : .2f} hours" if show else None,
            recommend_time_limit=f"{d['full_recommend_timeout'] / 60 / 60 : .2f} hours" if sample else None,
            eda_output=eda_output,
            debug_time_limit=f"{self.real_debug_timeout() / 60 : .2f} minutes" if show else None,
            recommend_debug_time_limit=f"{d['debug_recommend_timeout'] / 60 : .2f} minutes" if sample else None,
            runtime_environment=self.runtime_environment())

    def runtime_environment(self) -> str:
        stdout = self.execute(rt.Workspace(), self.ds_env(), "python runtime_info.py")
        m = re.search(r"\{.*\}", stdout, re.DOTALL)
        return json.dumps(json.loads(m.group()), indent=2)

    def sample_submission_name(self) -> str | None:
        if "sample_submission_name" in self.world.test_eval:
            return self.world.test_eval["sample_submission_name"]
        # an early log (the smoke) without the test_eval entry: the data folder's files
        e = self.world.folders[0]
        names = [Path(f["path"]).name for f in e.get("files", []) if "/" not in f["path"]]
        hits = [n for n in names if re.fullmatch(r".*sample_submission.*\.csv", n)]
        if len(hits) > 1:
            raise NotCovered("more than one sample submission file (glob order)")
        return hits[0] if hits else None

    def test_eval_enabled(self) -> bool:
        return bool(self.world.test_eval.get("enabled", False))

    # -- proposal (DSProposalV2ExpGen.gen behind ParallelMultiTraceExpGen.async_gen)

    def direct_exp_gen(self, loop_id: int) -> rt.Experiment:
        self.trace.current_selection = (-1,)                    # LatestCKPSelector
        sel = self.scheduler.next(self.trace)
        self.trace.current_selection = sel
        exp = self.gen(sel)
        exp.local_selection = sel
        self.trace.uncommitted[loop_id] = exp
        return exp

    def gen(self, sel: tuple) -> rt.Experiment:
        T, trace = self.T, self.trace
        component_desc = T.r("scenarios.data_science.share:component_description_in_pipeline")
        sfb = trace.sota_fb()
        sota_exp, fb_to_sota = (None, None) if sfb is None else sfb
        eda_output = None if sota_exp is None else sota_exp.experiment_workspace.file_dict.get("EDA.md")
        scenario_desc = self.scenario_all_desc(eda_output)
        sota_exp_desc = T.r("scenarios.data_science.share:describe.exp", exp=sota_exp,
                            heading="Best of previous exploration of the scenario")
        exp_fb_desc = T.r("scenarios.data_science.share:describe.trace",
                          exp_and_feedback_list=trace.after_init("all"), type="all", pipeline=True)
        failed = trace.after_init("failed")
        failed_desc = T.r("scenarios.data_science.share:describe.trace", exp_and_feedback_list=failed,
                          type="failed", pipeline=True)
        former_ui = None if not failed else failed[-1][0].user_instructions
        if former_ui is not None:
            raise NotCovered("user instructions")
        inject_diverse = False
        inject = sel == NEW_ROOT or trace.sota(selection=sel) is None     # InjectUntilSOTAGainedStrategy
        sibling = trace.sibling_exps(sel) if (self.ds["enable_cross_trace_diversity"] and inject) else None
        if sibling:
            raise NotCovered("sibling experiments (parallel traces)")
        problems = self.identify_problem(trace.parent_exps(), scenario_desc, sota_exp_desc, exp_fb_desc,
                                         inject_diverse)
        is_new_tree = trace.is_new_tree()
        hyps = self.retrying(10, "hypothesis_gen", lambda: self.hypothesis_gen(
            scenario_desc, exp_fb_desc, sota_exp_desc, problems, inject_diverse, is_new_tree))
        name, chosen = self.hypothesis_rank(hyps, problems)
        return self.task_gen(component_desc, scenario_desc, sota_exp_desc, sota_exp,
                             [chosen] if not trace.is_new_tree() else self.all_hypotheses(problems, hyps),
                             failed_desc, fb_to_sota)

    def retrying(self, n: int, what: str, f: Any) -> Any:
        """utils/workflow/misc.py wait_retry(retry_n=n): n + 1 tries; the last exception is raised."""
        for i in range(n + 1):
            try:
                return f()
            except (NotCovered, OrderMismatch):
                raise
            except Exception as e:  # noqa: BLE001
                self.rep.add(f"  {what} raises ({type(e).__name__}: {str(e)[:160]}): wait_retry tries again")
                if i == n:
                    raise

    def identify_problem(self, sub_trace: list, scenario_desc: str, sota_exp_desc: str, exp_fb_desc: str,
                         inject_diverse: bool) -> dict:
        sota_n = sum(1 for _, fb in sub_trace if fb.decision)
        failed_n = len(sub_trace) - sota_n
        weighted = (sota_n * 3 + failed_n * 2) // 2
        self.scen_prob_multiplier = max(0, 3 - weighted // 4)
        out: dict[str, Any] = {}
        fmt = self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:output_format.problem")
        if self.scen_prob_multiplier > 0:
            system = self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:scenario_problem.system",
                              problem_output_format=fmt, plan=EXP_GEN_PLAN, sibling_hypotheses=None)
            user = self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:scenario_problem.user",
                            scenario_desc=scenario_desc, sota_exp_desc=sota_exp_desc)
            p = json.loads(self.llm.chat(system, user, json_mode=True, target="Dict[str, Dict[str, str]]",
                                         label="scenario problems"))
            for k in p:
                p[k]["label"] = "SCENARIO_PROBLEM"
                out[k] = p[k]
        if self.scen_prob_multiplier < 3:
            fmt = self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:output_format.problem")
            system = self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:feedback_problem.system",
                              problem_output_format=fmt, inject_diverse=inject_diverse, sibling_hypotheses=None)
            user = self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:feedback_problem.user",
                            scenario_desc=scenario_desc, exp_and_feedback_list_desc=exp_fb_desc,
                            sota_exp_desc=sota_exp_desc)
            p = json.loads(self.llm.chat(system, user, json_mode=True, target="Dict[str, Dict[str, str]]",
                                         label="feedback problems"))
            for k in p:
                p[k]["label"] = "FEEDBACK_PROBLEM"
                out[k] = p[k]
        return out

    def hypothesis_gen(self, scenario_desc: str, exp_fb_desc: str, sota_exp_desc: str, problems: dict,
                       inject_diverse: bool, is_new_tree: bool) -> dict:
        s = ""
        for i, (name, d) in enumerate(problems.items()):
            s += f"## {i+1}. {name}\n"
            s += f"{d['problem']}\n"
            if "idea" in d:
                raise NotCovered("ideas from the idea pool")
            s += "\n\n"
        ds = self.ds
        system = self.T.r(
            "scenarios.data_science.proposal.exp_gen.prompts_v2:hypothesis_gen.system",
            hypothesis_output_format=self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:output_format."
                                              "hypothesis", pipeline=True, enable_idea_pool=False),
            pipeline=True, enable_idea_pool=False, inject_diverse=inject_diverse, plan=EXP_GEN_PLAN,
            generate_unique_hypothesis=ds["enable_generate_unique_hypothesis"] and is_new_tree,
            enable_simple_hypothesis=ds["enable_simple_hypothesis"], sibling_hypotheses=None,
            former_user_instructions_str=None)
        user = self.T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:hypothesis_gen.user",
                        scenario_desc=scenario_desc, exp_and_feedback_list_desc=exp_fb_desc,
                        sota_exp_desc=sota_exp_desc, problems=s, enable_idea_pool=False, knowledge=None)
        r = json.loads(self.llm.chat(system, user, json_mode=True,
                                     target="Dict[str, Dict[str, str | Dict[str, str | int]]]",
                                     label="hypotheses"))
        if not set(r).issubset(set(problems)):
            raise ValueError("Problem names are not fully aligned.")
        return r

    def top_scores(self, hyps: dict) -> tuple[list[str], list[float]]:
        """compute_top_scores: pandas' DataFrame(scores).sum().sort_values(ascending=False)[:5] (a stable descending
        order over the per-problem sums, added in the weights' order)."""
        scores: dict[str, list[float]] = {}
        for name in hyps:
            if "hypothesis" not in hyps[name]:
                continue
            row = []
            for k, w in WEIGHTS.items():
                ev = hyps[name]["evaluation"]
                if k not in ev:
                    row.append(0)
                else:
                    try:
                        row.append(float(ev[k]) * w)
                    except (ValueError, TypeError):
                        row.append(0)
            scores[name] = row
        sums = {n: plain_sum(r) for n, r in scores.items()}
        order = sorted(sums, key=lambda n: -sums[n])
        return order[:5], [sums[n] for n in order[:5]]

    def hypothesis_rank(self, hyps: dict, problems: dict) -> tuple[str, rt.DSHypothesis]:
        names, values = self.top_scores(hyps)
        logged = self.world.rank()
        if logged is None:
            raise NotCovered("the world log has no `rank` entry (pandas' Series.to_string for the md5 pick)")
        if logged["index"] != names or [float(v) for v in logged["values"]] != values:
            raise OrderMismatch(f"the hypothesis ranking: pandas' {logged['index']} {logged['values']}, the copy's "
                                f"{names} {[repr(v) for v in values]}")
        pool: list[int] = []
        for j, name in enumerate(names):
            if hyps[name].get("inspired", False):
                pool.extend([j] * 2)
            label = problems[name]["label"]
            if label == "SCENARIO_PROBLEM":
                pool.extend([j] * self.scen_prob_multiplier)
            elif label == "FEEDBACK_PROBLEM":
                pool.extend([j] * (3 - self.scen_prob_multiplier))
            else:
                pool.extend([j])
        idx = pool[int.from_bytes(bytes.fromhex(rt.md5_hash(logged["to_string"])), byteorder="big") % len(pool)]
        pick = self.world.pick()
        if pick is not None and pick["index"] != idx:
            raise OrderMismatch(f"the hypothesis pick: R&D-Agent's {pick['index']}, the copy's {idx}")
        name = names[idx]
        p = problems.get(name, {})
        h = hyps[name]
        return name, rt.DSHypothesis(component=h.get("component", "Model"),
                                     hypothesis=h.get("hypothesis", "Hypothesis not provided"),
                                     reason=h.get("reason", "Reason not provided"), problem_name=name,
                                     problem_desc=p.get("problem", "Problem description not provided"),
                                     problem_label=p.get("label", "FEEDBACK_PROBLEM"), appendix=h.get("appendix"))

    def all_hypotheses(self, problems: dict, hyps: dict) -> list[rt.DSHypothesis]:
        out = []
        for name, h in hyps.items():
            p = problems.get(name, {})
            out.append(rt.DSHypothesis(component=h.get("component", "Model"),
                                       hypothesis=h.get("hypothesis", "Hypothesis not provided"),
                                       reason=h.get("reason", "Reason not provided"), problem_name=name,
                                       problem_desc=p.get("problem", "Problem description not provided"),
                                       problem_label=p.get("label", "FEEDBACK_PROBLEM"), appendix=h.get("appendix")))
        return out

    def task_gen(self, component_desc: str, scenario_desc: str, sota_exp_desc: str, sota_exp: Any,
                 hypotheses: list[rt.DSHypothesis], failed_desc: str, fb_to_sota: Any) -> rt.Experiment:
        T = self.T
        system = T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:task_gen.system",
                     task_output_format=T.r("scenarios.data_science.proposal.exp_gen.prompts:output_format.pipeline"),
                     component_desc=component_desc, workflow_check=False, metric_name=self.metric_name,
                     sibling_tasks=[], fix_seed_and_data_split=self.ds["fix_seed_and_data_split"],
                     former_user_instructions_str=None)
        user = T.r("scenarios.data_science.proposal.exp_gen.prompts_v2:task_gen.user", scenario_desc=scenario_desc,
                   data_folder_info=self.folder_description, sota_exp_desc=sota_exp_desc, hypotheses=hypotheses,
                   failed_exp_and_feedback_list_desc=failed_desc,
                   eda_improvement=fb_to_sota.eda_improvement if fb_to_sota else None)
        d = json.loads(self.llm.chat(system, user, json_mode=True, target=PIPELINE_TARGET, label="task design"))
        desc = d.get("description", "Pipeline description not provided")
        task = rt.Task(hypotheses[0].component, desc)
        if isinstance(d, dict) and "packages" in d and isinstance(d["packages"], list):
            pkgs = [str(p) for p in d["packages"]]
            task.package_info = self.execute(rt.Workspace(), self.ds_env(),
                                             f"python package_info.py {' '.join(pkgs) if pkgs else ''}")
        exp = rt.Experiment([[task]], hypotheses[0])
        if sota_exp is not None:
            for k, v in sota_exp.experiment_workspace.file_dict.items():
                exp.experiment_workspace.inject(**{k: v})
        return exp

    # -- coding (PipelineCoSTEER.develop)

    def coding(self, exp: rt.Experiment) -> rt.Experiment:
        for tasks in exp.pending_tasks_list:
            exp.sub_tasks = tasks
            self.costeer(exp, "PipelineCoSTEER", self.coder_kb, self.ds["coder_max_loop"],
                         int(self.real_debug_timeout() * 4), improve=False)
            exp.sub_tasks = []
        return exp

    def costeer(self, exp: rt.Experiment, who: str, kb: KnowledgeBase, max_loop: int, max_seconds: int,
                improve: bool) -> None:
        """CoSTEER.develop over RAGEvoAgent.multistep_evolve (one sub-task: the data science coders have one)."""
        tasks = exp.sub_tasks
        ws = exp.experiment_workspace
        workspaces: list[rt.Workspace | None] = [None] * len(tasks)
        evolving: list[EvoStep] = []
        fallback = None
        last_fb = None
        for step in range(max_loop):
            q = kb.query(tasks)
            # evolve_iter
            code: list[Any] = [None] * len(tasks)
            todo = []
            for k, task in enumerate(tasks):
                info = task.get_task_information()
                if info in q.success:
                    code[k] = q.success[info].implementation.file_dict
                else:
                    skip = improve and (last_fb is None or last_fb[k] is None)
                    if info not in q.failed and not skip:
                        todo.append(k)
                    if skip:
                        code[k] = {}
            for k in todo:
                code[k] = (self.pipeline_implement(tasks[k], q, ws, None if last_fb is None else last_fb[k])
                           if who == "PipelineCoSTEER" else self.runner_implement(tasks[k], q, ws, last_fb[k]))
            for k in range(len(tasks)):
                if code[k] is None:
                    continue
                if workspaces[k] is None:
                    workspaces[k] = ws
                files = dict(code[k])
                if "__change_summary__" in files:
                    workspaces[k].change_summary = files.pop("__change_summary__")
                workspaces[k].inject(**files)
            # evaluate
            fbs = []
            for k, task in enumerate(tasks):
                ev = self.pipeline_evaluate if who == "PipelineCoSTEER" else self.runner_evaluate
                fb = ev(task, workspaces[k], q)
                fbs.append(type(fb).merge([fb]))
            evolving.append(EvoStep(tasks, list(workspaces), fbs))
            kb.generate(evolving)
            last_fb = fbs
            # develop's loop body
            if all(f.is_acceptable() for f in fbs) and (fallback is None or who == "PipelineCoSTEER"
                                                         or self.better(fallback[1], fbs)):
                fallback = (copy.deepcopy(ws), copy.deepcopy(fbs))
            w = self.world.evolve_step(who, step)
            if w is not None and w["max_seconds"] != max_seconds:
                raise OrderMismatch(f"{who}: max_seconds {w['max_seconds']} in the world log, the copy's {max_seconds}")
            stop_time = w is not None and w["elapsed"] > max_seconds
            if stop_time:
                self.rep.add(f"  {who}: {w['elapsed']:.0f} s since develop began, past {max_seconds} s: it stops "
                             "evolving")
                break
            if all(f.final_decision for f in fbs if f is not None):
                break
        if fallback is not None:
            fws, fbs = fallback
            exp.experiment_workspace = fws
            ws = fws
        failed = [f"- feedback{i + 1:02d}:\n  - execution: {f.execution}\n  - return_checking: {f.return_checking}"
                  f"\n  - code: {f.code}" for i, f in enumerate(fbs) if f is not None and not f.is_acceptable()]
        if len(failed) == len(fbs):
            e = CoderError("All tasks are failed:\n" + "\n".join(failed))
            e.caused_by_timeout = bool(stop_time)
            raise e
        exp.experiment_workspace = ws
        exp.last_fbs = fbs

    def better(self, base: list[Any], new: list[Any]) -> bool:
        """DSCoSTEERRunner.should_use_new_evo's score comparison (only reached with more than one runner loop)."""
        s1, s2 = base[0].score, new[0].score
        if s2 is None:
            return False
        if s1 is None:
            return True
        return (float(s2) > float(s1)) == self.metric_direction

    def pipeline_implement(self, task: rt.Task, q: Queried, ws: rt.Workspace, prev: Any) -> dict[str, str]:
        T = self.T
        competition_info = self.scenario_all_desc(ws.file_dict.get("EDA.md"))
        info = task.get_task_information()
        former = q.former[info]
        former = ([k for k in former[0] if k.implementation.file_dict.get("main.py") != ws.file_dict.get("main.py")],
                  former[1])
        system = T.r("components.coder.data_science.pipeline.prompts:pipeline_coder.system", task_desc=info,
                     queried_former_failed_knowledge=former[0], out_spec=T.r("utils.agent.tpl:PythonAgentOut"),
                     runtime_environment=self.runtime_environment(), package_info=task.package_info,
                     enable_model_dump=self.ds["enable_model_dump"], enable_debug_mode=self.ds["sample_data_by_LLM"],
                     spec=T.r("scenarios.data_science.share:component_spec.Pipeline", metric_name=self.metric_name,
                              enable_notebook_conversion=self.ds["enable_notebook_conversion"]))
        user = T.r("components.coder.data_science.pipeline.prompts:pipeline_coder.user",
                   competition_info=competition_info, folder_spec=self.folder_description,
                   latest_code=ws.file_dict.get("main.py"), latest_code_feedback=prev)
        for i in range(5):
            out = rt.python_agent_out(self.llm.chat(system, user, label=f"pipeline coder (try {i + 1})"))
            if out != ws.file_dict.get("main.py"):
                return {"main.py": out}
            user = user + "\nPlease avoid generating same code to former code!"
        raise CoderError("Failed to generate a new pipeline code.")

    def build_cls(self, cls: Any, system: str, user: str, update: Any, label: str) -> Any:
        """utils/agent/workflow.py build_cls_from_json_with_retry (retry_n 5)."""
        for i in range(5):
            resp = self.llm.chat(system, user, json_mode=True, label=f"{label} (try {i + 1})")
            try:
                d = json.loads(resp)
                if not isinstance(d, dict):
                    raise NotCovered(f"{label}: a JSON reply that isn't an object ({type(d).__name__})")
                if update:
                    d = update(d)
                return cls(**d)
            except NotCovered:
                raise
            except Exception as e:  # noqa: BLE001
                user = user + f"\n\nAttempt {i + 1}: The previous attempt didn't work due to: {e}"
        raise FormatError("Unable to produce a JSON response that meets the specified requirements.")

    def score_checks(self, e: dict[str, Any], *, nan: bool) -> tuple[int, str]:
        """The scores.csv checks of the pipeline evaluator (nan=True) and the runner's (pandas through the world)."""
        if not any(f["path"] == "scores.csv" for f in e.get("files", [])):
            return 1, "[Error] Metrics file (scores.csv) is not generated!"
        s = e.get("_scores")
        if s is None:
            raise OrderMismatch("a scores.csv without its pandas reading in the world log")
        text, rc = "", 0
        if "read_error" in s:
            return 1, (f"\n[Error] in checking the scores.csv file: {s['read_error']}\nscores.csv's content:\n-----\n"
                       f"{s['text']}\n-----")
        if not s["index_unique"]:
            text += "\n[Error] The file 'scores.csv' contains duplicate model names."
            rc = 1
        if "ensemble" not in s["index"]:
            text += "\n[Error] The file 'scores.csv' doesn't contain the ensemble model."
            rc = 1
        if rc != 0:
            text += f"The dataframe in file 'scores.csv' is:\n{s['str']}"
        try:
            mn = self.metric_name.lower()
        except AttributeError as ex:
            return 1, (text + f"\n[Error] in checking the scores.csv file: {ex}\nscores.csv's content:\n-----\n"
                       f"{s['text']}\n-----")
        if [c.lower() for c in s["columns"]] != [mn]:
            text += (f"\n[Error] The scores dataframe does not contain the correct column names.\nCorrect columns is: "
                     f"['{self.metric_name}']\nBut got: {s['columns_repr']}")
            rc = 1
        if nan:
            if "null_error" in s:
                raise NotCovered(f"pandas' isnull raised ({s['null_error']})")
            if s["any_null"]:
                text += f"\n[Error] The scores dataframe contains NaN values at the following locations:\n{s['nan_rows_str']}"
                rc = 1
        return rc, text

    def pipeline_evaluate(self, task: rt.Task, ws: rt.Workspace, q: Queried) -> rt.DSCoderFeedback:
        T = self.T
        info = task.get_task_information()
        if info in q.success:
            return q.success[info].feedback
        if info in q.failed:
            return rt.DSCoderFeedback(execution=FAILED_TOO_MANY, return_checking=FAILED_TOO_MANY, code=FAILED_TOO_MANY,
                                      error_message=FAILED_TOO_MANY, requires_documentation_search=None,
                                      final_decision=False)
        env = self.ds_env({self.debug_path: T.r("scenarios.data_science.share:scen.input_path")},
                          self.real_debug_timeout())
        stdout = ""
        self.execute(ws, env, "rm submission.csv scores.csv trace.log")
        result = self.run(ws, env, "strace -e trace=file -f -o trace.log python -m coverage run main.py --debug")
        main_run = result.e
        result_stdout = result.stdout
        sample_ok = True
        name = self.sample_submission_name()
        if name is not None and "trace_openat" in main_run:
            if [ln for ln in main_run["trace_openat"] if "openat" in ln and name in ln]:
                stdout += f"Code opened the sample submission file '{name}' during execution.\n Reject the implementation!\n"
                sample_ok = False
        result_stdout = rt.remove_eda_part(result_stdout)
        if result.exit_code != 0:
            stdout += (f"Code failed to run. Please check the stdout:\n Following the stdout of the debug mode run:\n"
                       f"{result_stdout.strip()}\n")
        else:
            stdout += f"Code ran successfully.\n Following the stdout of the debug mode run:\n{result_stdout.strip()}\n"
        debug_time = full_time = None
        if m := re.search(r"debug_time:\s*(\d+(?:.\d+)?)", result_stdout, re.DOTALL):
            debug_time = float(m.group(1))
        if m := re.search(r"estimated_time:\s*(\d+(?:.\d+)?)", result_stdout, re.DOTALL):
            full_time = float(m.group(1))
        if debug_time is not None and full_time is not None:
            stdout += (f"Debug mode ran in {debug_time:.2f} seconds, estimated full run time is {full_time:.2f} seconds."
                       f" The estimated time is {full_time / env.timeout * 100:.2f}% the debug time.")
        else:
            stdout += "Debug mode did not provide debug_time or estimated_time, it's a buggy implementation.\n"
        score_rc, score_text = self.score_checks(main_run, nan=True)
        sub_enabled = name is not None
        if self.test_eval_enabled():
            raise NotCovered("the test evaluation (an eval/ folder)")
        if not sub_enabled:
            sub_rc = 0
        else:
            ws.inject(**{"test/submission_format_test.py":
                         T.get("components.coder.data_science.pipeline.eval_tests.submission_format_test")})
            r = self.run(ws, env, "python test/submission_format_test.py")
            sub_rc = r.exit_code
            stdout += "\n" + r.stdout
        eda = ws.file_dict.get("EDA.md")
        similar = q.similar[info]
        system = T.r("components.coder.data_science.pipeline.prompts:pipeline_eval.system", is_sub_enabled=sub_enabled,
                     debug_mode=self.ds["sample_data_by_LLM"], enable_mcp_documentation_search=False,
                     mle_check=self.ds["sample_data_by_LLM"], queried_similar_successful_knowledge=similar)
        user = T.r("components.coder.data_science.pipeline.prompts:pipeline_eval.user",
                   scenario=self.scenario_all_desc(eda), task_desc=info, stdout=stdout.strip(),
                   spec=T.r("scenarios.data_science.share:component_spec.Pipeline", metric_name=self.metric_name,
                            enable_notebook_conversion=False),
                   code=ws.file_dict["main.py"])
        wfb = self.build_cls(rt.DSCoderFeedback, system, user, rt.DSCoderFeedback.val_and_update_init_dict,
                             "pipeline evaluation")
        if score_rc != 0 and wfb.final_decision is True:
            wfb.final_decision = False
            wfb.return_checking = add(wfb.return_checking, "\n" + score_text)
        if sub_rc != 0 and wfb.final_decision is True:
            wfb.final_decision = False
            wfb.return_checking = add(wfb.return_checking, "\nSubmission file check failed.")
        if sample_ok is False and wfb.final_decision is True:
            wfb.final_decision = False
            wfb.return_checking = add(wfb.return_checking, "\nSample submission file check failed. Code should not "
                                                           "open the sample submission file.")
        return wfb

    # -- running (DSCoSTEERRunner.develop)

    def running(self, exp: rt.Experiment) -> rt.Experiment:
        if "main.py" not in exp.experiment_workspace.file_dict:
            return exp
        bak = exp.pending_tasks_list
        exp.sub_tasks = [rt.Task("Debug running solution",
                                 "You'll be provided with the source code and the running and testing stdout. "
                                 "Please check the error messages and debug the source code if any errors occur.\n"
                                 f"Original task: {bak[0][0].get_task_information()}\n"
                                 f"Current code repo md5: {rt.md5_hash(exp.experiment_workspace.all_codes)}")]
        self.costeer(exp, "DSCoSTEERRunner", self.runner_kb, self.ds["runner_max_loop"],
                     int(self.real_full_timeout() * 1), improve=True)
        exp.sub_tasks = bak
        last = getattr(exp.experiment_workspace, "last_run", None)
        if last is None or not any(f["path"] == "scores.csv" for f in last.get("files", [])):
            raise RunnerError("Metrics file (scores.csv) is not generated")
        if "_scores" not in last or "read_error" in last["_scores"]:
            raise NotCovered("pd.read_csv(scores.csv) raising after the runner")
        exp.result = rt.ScoreFrame(last["_scores"])
        exp.running_info.running_time = exp.experiment_workspace.running_info.running_time
        return exp

    def runner_implement(self, task: rt.Task, q: Queried, ws: rt.Workspace, prev: Any) -> dict[str, str]:
        raise NotCovered("the runner's debugging step (runner_max_loop > 1)")

    def runner_evaluate(self, task: rt.Task, ws: rt.Workspace, q: Queried) -> rt.DSRunnerFeedback:
        T = self.T
        env = self.ds_env({f"{self.ds['local_data_path']}/{self.competition}":
                           T.r("scenarios.data_science.share:scen.input_path")}, self.real_full_timeout())
        self.execute(ws, env, "rm submission.csv scores.csv trace.log")
        info = task.get_task_information()
        former = q.former[info][0]
        result = self.run(ws, env, "python -m coverage run main.py")
        stdout = result.stdout
        rc = result.exit_code
        ws.running_info.running_time = result.running_time
        m = re.search(r"(.*?)=== Start of EDA part ===(.*)=== End of EDA part ===", stdout, re.DOTALL)
        eda = m.groups()[1] if m else None
        if eda is None:
            eda = "No EDA output."
        ws.inject(**{"EDA.md": eda, "stdout.txt": stdout})
        stdout = rt.remove_eda_part(stdout)
        stdout += (f"The code executed {'successfully' if rc == 0 else 'failed'}. "
                   f"{'The EDA output is removed from the stdout. ' if eda else ''}")
        score_rc, score_text = self.score_checks(result.e, nan=False)
        if self.test_eval_enabled():
            raise NotCovered("the test evaluation (an eval/ folder)")
        c1 = len(q.former[info][0]) == 0 if self.ds["only_first_loop_enable_hyperparameter_tuning"] else True
        ratio = ws.running_info.running_time / env.timeout
        c2 = ratio < self.ds["time_ratio_limit_to_enable_hyperparameter_tuning"]
        tuning = c1 and c2
        system = T.r("scenarios.data_science.dev.runner.prompts:DSCoSTEER_eval.system",
                     scenario=self.scenario_all_desc(ws.file_dict.get("EDA.md")), task_desc=info,
                     enable_hyperparameter_tuning_check=tuning)
        user = T.r("scenarios.data_science.dev.runner.prompts:DSCoSTEER_eval.user", code=ws.all_codes,
                   change_summary=ws.change_summary, stdout=rt.shrink_text(stdout),
                   time_spent=f"{ws.running_info.running_time:.2f} seconds", timeout=f"{env.timeout} seconds",
                   percent_of_timeout_used=f"{ratio * 100:.2f}%", queried_former_failed_knowledge=former)
        fb = self.build_cls(rt.DSRunnerFeedback, system, user, None, "runner evaluation")
        s = result.e.get("_scores")
        if score_rc == 0 and s is not None and isinstance(s.get("ensemble"), dict):
            fb.score = rt.NpFloat(s["ensemble"]["str"], s["ensemble"].get("round3_str"))
        else:
            fb.score = None
        fb.final_decision = fb.acceptable and (not fb.hyperparameter_tuning_decision)
        if score_rc != 0:
            fb.acceptable = fb.final_decision = False
            fb.return_checking = add(fb.return_checking, "\n" + score_text)
        return fb

    # -- feedback (DSExperiment2Feedback.generate_feedback)

    def feedback(self, exp: rt.Experiment) -> rt.HypothesisFeedback:
        T = self.T
        if exp.local_selection is not None:
            self.trace.current_selection = exp.local_selection
        sota = self.trace.sota()
        sota_desc = T.r("scenarios.data_science.share:describe.exp", exp=sota,
                        heading="SOTA of previous exploration of the scenario")
        feedback_desc = T.r("scenarios.data_science.share:describe.feedback", exp_and_feedback=self.trace.last_exp_fb(),
                            heading="Previous Trial Feedback")
        diff = (rt.generate_diff_from_dict(sota.experiment_workspace.file_dict, exp.experiment_workspace.file_dict)
                if sota is not None else [])
        cur_vs = None
        if sota is not None:
            cur, best = exp.result.loc["ensemble"].iloc[0], sota.result.loc["ensemble"].iloc[0]
            cur_vs = (f"The current score is {cur}, while the SOTA score is {best}. "
                      f"{'In this competition, higher is better.' if self.metric_direction else 'In this competition, lower is better.'}")
        system = T.r("scenarios.data_science.dev.prompts:exp_feedback.system",
                     scenario=self.scenario_all_desc(exp.experiment_workspace.file_dict.get("EDA.md")))
        user = T.r("scenarios.data_science.dev.prompts:exp_feedback.user", sota_desc=sota_desc, cur_exp=exp,
                   diff_edition=diff, feedback_desc=feedback_desc, cur_vs_sota_score=cur_vs)
        r = json.loads(self.llm.chat(system, user, json_mode=True, target="Dict[str, str | bool | int]",
                                     label="experiment feedback"))
        not_aligned = r.get("Evaluation Aligned With Task", "no") == "no"
        if not_aligned:
            exp.result = None
        return rt.HypothesisFeedback(
            observations=r.get("Observations", "No observations provided"),
            hypothesis_evaluation=r.get("Feedback for Hypothesis", "No feedback provided"),
            new_hypothesis=r.get("New Hypothesis", "No new hypothesis provided"),
            reason=r.get("Reasoning", "No reasoning provided")
            + ("\nRejected because evaluation code not aligned with task." if not_aligned else ""),
            code_change_summary=r.get("Code Change Summary", "No code change summary provided"),
            decision=False if not_aligned else rt.convert2bool(r.get("Replace Best Result", "no")),
            eda_improvement=r.get("EDA Improvement", "no"),
            acceptable=rt.convert2bool(r.get("Acceptable", "no")))

    # -- record and the loop (DataScienceRDLoop, LoopBase)

    def record(self, loop_id: int, out: dict[str, Any]) -> None:
        e = out.get("_exception")
        if e is None:
            exp = out["running"]
            if exp.local_selection is not None:
                self.trace.current_selection = exp.local_selection
            self.trace.sync(exp, out["feedback"], loop_id)
            return
        exp = out["direct_exp_gen"] if isinstance(e, CoderError) else out["coding"]
        if self.ds["allow_longer_timeout"] and isinstance(e, CoderError) and e.caused_by_timeout:
            self.timeout_increase_count += 1
        if exp.local_selection is not None:
            self.trace.current_selection = exp.local_selection
        self.trace.sync(exp, rt.ExperimentFeedback.from_exception(e), loop_id)
        if self.trace.sota() is None:
            n = self.ds["coding_fail_reanalyze_threshold"]
            if len(self.trace.hist) >= n and all(isinstance(fb.exception, (CoderError, RunnerError))
                                                 for _, fb in self.trace.hist[-n:]):
                self.rep.add(f"  loop {loop_id}: {n} failures in a row: R&D-Agent analyses the competition again")
                self.analyse()

    def run_loops(self) -> None:
        self.init_scen()
        for li in range(self.loop_n):
            out: dict[str, Any] = {}
            out["direct_exp_gen"] = self.direct_exp_gen(li)
            for name in ("coding", "running", "feedback"):
                prev = {"coding": "direct_exp_gen", "running": "coding", "feedback": "running"}[name]
                try:
                    out[name] = getattr(self, name)(out[prev])
                except (CoderError, RunnerError) as ex:
                    self.rep.add(f"  loop {li}: {name} raises {type(ex).__name__}: {str(ex)[:200]!r}: on to record")
                    out[name] = None
                    out["_exception"] = ex
                    break
            self.record(li, out)
            self.loops_done += 1


def plain_sum(xs: list[float]) -> float:
    """numpy's float64 sum of fewer than 8 values, left to right (Python 3.12+'s sum() compensates: NOTES.md)."""
    s = 0.0
    for x in xs:
        s += x
    return s


def add(a: Any, b: str) -> str:
    """`a += b` on a feedback's return_checking: None raises TypeError as in R&D-Agent."""
    if a is None:
        raise TypeError('unsupported operand type(s) for +=: \'NoneType\' and \'str\'')
    return a + b
