"""The host values of a GenericAgent step (AgentLab 0.4.2, AGENT_4o's flags after set_benchmark(miniwob)): what
MainPrompt writes from the observation and the history into the step message's main part, for step.yaml's
placeholders. Ported from agentlab/agents/dynamic_prompting.py (Error, FocusedElement, History, HistoryStep;
Apache License 2.0, Copyright 2024 ServiceNow).

The history's per-step text is here, not in the file (NOTES.md gap 3): Fausth fills a placeholder with one value and
has no repetition over a list.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

try:
    from fausth.harness import fill_from
except ImportError:  # the static check runs in AgentLab's Python
    sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "fausth" / "engines" / "py" / "fausth").is_dir()) / "fausth" / "engines" / "py"))
    from fausth.harness import fill_from

STEP = "\n## step {i}\n\n<action>\n{action}\n</action>\n"   # History._prompt + HistoryStep._prompt (actions only)


class AgentLabCrash(Exception):
    """Where AgentLab's own code raises while it builds the prompt (the experiment ends with that error)."""


def error_text(error: str) -> str:
    """dp.Error(limit_logs=True): a Playwright call log cut to its first 10 lines."""
    sep = "Call log:"
    if sep in error:
        try:
            error, logs = error.split(sep)
        except ValueError as e:   # two call logs: AgentLab's own unpacking fails
            raise AgentLabCrash(f"ValueError: {e}") from None
        logs = "\n".join(logs.split("\n")[:10])
        error = error + f"\n{sep}\n{logs}"
    return error


def values(*, goal: list[dict[str, Any]], html: str, axtree: str, focused: str, error: str,
           actions: list[str]) -> dict[str, str]:
    if len(goal) != 1 or goal[0].get("type") != "text":
        raise NotImplementedError("a goal of other than one text part (MiniWoB's goals are one)")
    return {
        "GOAL": goal[0]["text"],
        "HTML": html,
        "AXTREE": axtree,
        "FOCUSED": f"bid={repr(focused)}" if focused else "None",
        "ERROR": error_text(error) if error else "",
        "HISTORY": "".join(STEP.format(i=i, action=a) for i, a in enumerate(actions)),
    }


def fill(text: str, vals: dict[str, str]) -> str:
    return fill_from(text, vals)
