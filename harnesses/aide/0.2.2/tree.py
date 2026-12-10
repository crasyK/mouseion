"""AIDE ML 0.2.2's own logic that the host carries for the rebuild (NOTES.md gaps 1, 4-6), stdlib only, ported line
for line from aide/agent.py, aide/journal.py, aide/utils/metric.py, aide/utils/response.py, aide/backend/utils.py
and aide/interpreter.py. What needs AIDE's libraries (black, pandas) or its Python's parser is in world.py.

Ported from AIDE ML 0.2.2 (MIT License, Copyright (c) 2024 Weco AI Ltd).
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
from dataclasses import dataclass, field
from typing import Any

PACKAGES = ["numpy", "pandas", "scikit-learn", "statsmodels", "xgboost", "lightGBM", "torch", "torchvision",
            "torch-geometric", "bayesian-optimization", "timm"]   # Agent._prompt_environment, before its shuffle


# ---------------------------------------------------------------- texts (backend/utils.py, utils/response.py)

def compile_md(prompt: Any, depth: int = 1) -> str:
    """compile_prompt_to_md."""
    if isinstance(prompt, str):
        return prompt.strip() + "\n"
    if isinstance(prompt, list):
        return "\n".join([f"- {s.strip()}" for s in prompt] + ["\n"])
    out = []
    for k, v in prompt.items():
        out.append(f"{'#' * depth} {k}\n")
        out.append(compile_md(v, depth + 1))
    return "\n".join(out)


def task_desc(goal: str | None, eval_: str | None, desc_text: str | None = None) -> Any:
    """utils/config.load_task_desc: a desc_file's text, else {"Task goal": goal[, "Task evaluation": eval]}."""
    if desc_text is not None:
        return desc_text
    d = {"Task goal": goal}
    if eval_ is not None:
        d["Task evaluation"] = eval_
    return d


def trim_long_string(s: str, threshold: int = 5100, k: int = 2500) -> str:
    if len(s) > threshold:
        return f"{s[:k]}\n ... [{len(s) - 2 * k} characters truncated] ... \n{s[-k:]}"
    return s


def extract_text_up_to_code(s: str) -> str:
    if "```" not in s:
        return ""
    return s[: s.find("```")].strip()


def code_blocks(text: str) -> list[str]:
    """extract_code's candidate blocks, before its validity check and black (response.extract_code)."""
    blocks = [m[1] for m in re.findall(r"```(python)?\n*(.*?)\n*```", text, re.DOTALL)]
    if not blocks:
        m = re.findall(r"^(```(python)?)?\n?(.*?)\n?(```)?$", text, re.DOTALL)
        if m:
            blocks.append(m[0][2])
    return blocks


# ---------------------------------------------------------------- humanize 4.8.0 naturaldelta (seconds, under a day)

def naturaldelta(value: float) -> str:
    """humanize.naturaldelta(value) for 0 <= value < 1 day (months=True, minimum_unit="seconds"): the seconds are
    int()-truncated first, so 1.9 s is "a second" and 0.4 s "a moment"."""
    delta = dt.timedelta(seconds=int(value))
    seconds, days = abs(delta.seconds), abs(delta.days)
    if days:
        raise ValueError(f"naturaldelta port covers less than a day, not {value!r}")
    if seconds == 0:
        return "a moment"
    if seconds == 1:
        return "a second"
    if seconds < 60:
        return f"{seconds} seconds"
    if seconds < 120:
        return "a minute"
    if seconds < 3600:
        m = seconds // 60
        return f"{m} minute" if m == 1 else f"{m} minutes"
    if seconds < 7200:
        return "an hour"
    h = seconds // 3600
    return f"{h} hour" if h == 1 else f"{h} hours"


def time_line(exec_time: float, timeout: float, exc_type: str | None) -> str:
    """The line Interpreter.run appends to the script's output."""
    if exc_type == "TimeoutError":
        return f"TimeoutError: Execution exceeded the time limit of {naturaldelta(timeout)}"
    return f"Execution time: {naturaldelta(exec_time)} seconds (time limit is {naturaldelta(timeout)})."


# ---------------------------------------------------------------- the tree (journal.py, utils/metric.py)

class Metric:
    """MetricValue / WorstMetricValue: comparisons say which is better; two good values that disagree on
    `maximize` fail its assertion (AIDE's process dies)."""

    def __init__(self, value: Any = None, maximize: Any = None) -> None:
        self.value = float(value) if value is not None else None
        self.maximize = maximize

    def __gt__(self, other: "Metric") -> bool:
        if self.value is None:
            return False
        if other.value is None:
            return True
        assert self.maximize == other.maximize, "MetricValue: maximize differs"
        if self.value == other.value:
            return False
        comp = self.value > other.value
        return comp if self.maximize else not comp


@dataclass(eq=False)
class Node:
    code: str
    plan: str = ""
    parent: "Node | None" = None
    children: list["Node"] = field(default_factory=list)
    term_out_raw: list[str] = field(default_factory=list)
    exec_time: float | None = None
    exc_type: str | None = None
    analysis: Any = None
    metric: Metric | None = None
    is_buggy: Any = None
    step: int | None = None

    def __post_init__(self) -> None:
        if self.parent is not None:
            self.parent.children.append(self)

    @property
    def term_out(self) -> str:
        return trim_long_string("".join(self.term_out_raw))

    @property
    def is_leaf(self) -> bool:
        return not self.children

    @property
    def stage(self) -> str:
        if self.parent is None:
            return "draft"
        return "debug" if self.parent.is_buggy else "improve"

    @property
    def debug_depth(self) -> int:
        if self.stage != "debug":
            return 0
        return self.parent.debug_depth + 1  # type: ignore[union-attr]


@dataclass
class Journal:
    nodes: list[Node] = field(default_factory=list)

    def append(self, node: Node) -> None:
        node.step = len(self.nodes)
        self.nodes.append(node)

    def __len__(self) -> int:
        return len(self.nodes)

    @property
    def draft_nodes(self) -> list[Node]:
        return [n for n in self.nodes if n.parent is None]

    @property
    def buggy_nodes(self) -> list[Node]:
        return [n for n in self.nodes if n.is_buggy]

    @property
    def good_nodes(self) -> list[Node]:
        return [n for n in self.nodes if not n.is_buggy]

    def best(self, only_good: bool = True) -> Node | None:
        nodes = self.good_nodes if only_good else self.nodes
        if not nodes:
            return None
        best = nodes[0]
        for n in nodes[1:]:       # max(nodes, key=metric): the first of the best, by `>`
            if n.metric > best.metric:  # type: ignore[operator]
                best = n
        return best

    def summary(self) -> str:
        """generate_summary(include_code=False): the good nodes' plan, analysis and metric."""
        parts = [f"Design: {n.plan}\nResults: {n.analysis}\nValidation Metric: {n.metric.value}\n"  # type: ignore[union-attr]
                 for n in self.good_nodes]
        return "\n-------------------------------\n".join(parts)


@dataclass
class Settings:
    steps: int = 20
    num_drafts: int = 5
    debug_prob: float = 0.5
    max_debug_depth: int = 3


def search_policy(j: Journal, s: Settings, rng: random.Random) -> tuple[str, Node | None]:
    """Agent.search_policy plus Agent.step's operator choice: ("draft", None), ("debug", node) or ("improve",
    node). Draws from `rng` exactly where AIDE draws from the global `random`."""
    if len(j.draft_nodes) < s.num_drafts:
        return "draft", None
    if rng.random() < s.debug_prob:
        debuggable = [n for n in j.buggy_nodes if n.is_leaf and n.debug_depth <= s.max_debug_depth]
        if debuggable:
            return "debug", rng.choice(debuggable)
    if not j.good_nodes:
        return "draft", None
    node = j.best()
    return ("debug" if node.is_buggy else "improve"), node  # type: ignore[union-attr]


def packages(rng: random.Random) -> str:
    """Agent._prompt_environment's list: shuffled, each in backticks."""
    pkgs = list(PACKAGES)
    rng.shuffle(pkgs)
    return ", ".join(f"`{p}`" for p in pkgs)


def rng_from(state: list) -> random.Random:
    r = random.Random()
    r.setstate((state[0], tuple(state[1]), state[2]))
    return r


# ---------------------------------------------------------------- the review (agent.parse_exec_result)

def review(node: Node, output: Any) -> None:
    """What AIDE does with the review's answer (`output`: the decoded arguments of the first call, or the reply's
    text when there was none). Raises where AIDE's process dies (TypeError, KeyError, ...)."""
    response = output
    if not isinstance(response["metric"], float):
        response["metric"] = None
    node.analysis = response["summary"]
    node.is_buggy = response["is_bug"] or node.exc_type is not None or response["metric"] is None
    if node.is_buggy:
        node.metric = Metric(None)
    else:
        node.metric = Metric(response["metric"], maximize=not response["lower_is_better"])


def after_append(j: Journal) -> None:
    """What runs after journal.append in AIDE's loop and can fail: save_run's get_best_node(only_good=False) and the
    live view's get_best_node(); both compare metrics."""
    j.best(only_good=False)
    j.best()


def review_output(message: dict[str, Any]) -> tuple[Any, str]:
    """backend_openai.query's output for a review request: the first call's arguments decoded when it calls
    submit_review, else the message's content. Raises json.JSONDecodeError as AIDE does. The second member says
    which ("call", "content", or "other function")."""
    calls = message.get("tool_calls") or []
    if calls:
        c = calls[0]
        if c["function"]["name"] == "submit_review":
            return json.loads(c["function"]["arguments"]), "call"
        return message.get("content"), "other function"
    return message.get("content"), "content"
