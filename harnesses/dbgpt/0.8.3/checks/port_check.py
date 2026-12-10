#!/usr/bin/env python3
"""The ports in tools.py against DB-GPT 0.8.3's own code, run in DB-GPT's environment (its .venv from the tag's
uv.lock) with sockets blocked:

    netjail <log> lo <DB-GPT>/.venv/bin/python -I checks/port_check.py

- the ReAct text parser (`parse_current_step`) on texts without native calls: the steps' action, thought and action
  input, or Unported where the copy doesn't port the form;
- the text terminate path (`extract_terminate_output` through `Terminate.run`): the output or the failure text;
- the summary's column split (`_split_columns_str`).
"""
from __future__ import annotations

import asyncio
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import tools  # noqa: E402
from dbgpt.agent.expand.actions.react_action import Terminate  # noqa: E402
from dbgpt.agent.util.react_parser import ReActOutputParser  # noqa: E402
from dbgpt_ext.rag.summary.rdbms_db_summary import _split_columns_str  # noqa: E402

TEXTS = [
    "", "The answer is 42.", "Thought: done\nAction: terminate",
    "Thought: The previous query already answered this.\nAction: terminate",
    'Thought: ok\nAction: terminate\nAction Input: {"output": "Surtur"}',
    'Action: terminate\nAction Input: {"result": "x"}', "Action: terminate\nAction Input: plain words",
    'Thought: a\nAction: sql_query\nAction Input: {"sql": "SELECT 1"}', "Thought: only thinking here",
    "  Thought: indented\n  Action: terminate\n  Action Input: {\"output\": \"y\"}",
    "Some text\nThought: late thought\nAction: terminate", 'Action: terminate\nAction Input: {"output": "..."}',
    'Action: terminate\nAction Input: {"output": ""}', "thought: lower case\naction: terminate",
    "Thought: one\nAction: terminate\nThought: two\nAction: sql_query",
    'Thought: x\nAction: TERMINATE\nAction Input: {"final_answer": "z"}',
    "Thought: obs\nAction: terminate\nObservation: none\nThought: again", "Action:terminate",
    "Answer: Thought: inline\nAction: terminate", "Action Input: {\"output\": \"no action\"}",
    "```\nThought: fenced\nAction: terminate\n```", "**Thought**: bold\n**Action**: terminate",
    "<sql_query>{\"sql\": \"SELECT 1\"}</sql_query>", "Action: sql_query\nArguments: {\"sql\": \"SELECT 1\"}",
]


def theirs_steps(text: str):
    return [(s.thought, s.action, s.action_input) for s in ReActOutputParser().parse_current_step(text)]


def main() -> int:
    bad = 0
    for text in TEXTS:
        try:
            mine = [(s.thought, s.action, s.action_input) for s in tools.parse_current_step(text)]
        except tools.Unported:
            print(f"  unported (as intended): {text[:50]!r}")
            continue
        theirs = theirs_steps(text)
        if mine != theirs:
            bad += 1
            print(f"  PARSE DIFFERS {text!r}: copy {mine} DB-GPT {theirs}")
            continue
        steps = tools.parse_current_step(text)
        if steps and steps[0].action and steps[0].action.lower() == "terminate":
            out = tools.act_text(text, steps[0])
            t = asyncio.run(Terminate().run(text))
            if (out.success, out.content, bool(out.terminate)) != (t.is_exe_success, t.content, bool(t.terminate)):
                bad += 1
                print(f"  TERMINATE DIFFERS {text!r}: copy {(out.success, out.content)} DB-GPT "
                      f"{(t.is_exe_success, t.content)}")
    print(f"parser and terminate: {len(TEXTS)} texts, {bad} difference(s)")
    rnd = random.Random(7)
    split_bad = 0
    for _ in range(2000):
        cols = [f'"{"c" * rnd.randint(1, 40)}" {rnd.choice(["INTEGER", "TEXT", "REAL", "VARCHAR(255)"])}'
                for _ in range(rnd.randint(0, 60))]
        if tools.split_columns(cols) != _split_columns_str(cols, 512, ",\r\n    "):
            split_bad += 1
    print(f"column split: 2000 tables, {split_bad} difference(s)")
    ok = bad == 0 and split_bad == 0
    print("ALL OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
