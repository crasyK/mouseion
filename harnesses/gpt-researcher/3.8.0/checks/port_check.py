#!/usr/bin/env python3
"""The runner's ports (gptr.py) against GPT-Researcher's own code, on many inputs. Runs in GPT-Researcher's Python:

    <gptr python> -I checks/port_check.py [N]

- the splitter: gptr.Splitter(1000, 100).split_text against langchain-text-splitters' RecursiveCharacterTextSplitter
  (GPT-Researcher's settings) on N generated texts (paragraphs, lines, long words, runs of spaces and newlines,
  non-ASCII, emoji, texts around the 1,000-character size) and fixed edge cases;
- the context: gptr.select_context against GPT-Researcher's select_context (keyword mode) on generated pages
  (below and above the 8,000-character threshold, more than ten pages, no keyword overlap);
- json_repair: gptr.loads against json_repair.loads where the port answers (it refuses the rest), and choose_agent's
  and the sub-queries' parse against GPT-Researcher's on typical answers.
Prints one line per part and "PORT CHECK OK" or exits non-zero.
"""
from __future__ import annotations

import asyncio
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gptr  # noqa: E402

from langchain_text_splitters import RecursiveCharacterTextSplitter  # noqa: E402
import json_repair  # noqa: E402
from gpt_researcher.context.select import select_context  # noqa: E402
from gpt_researcher.actions import agent_creator, query_processing  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 400
R = random.Random(20261210)
WORDS = ("bm25 the a k1 saturation école « Exemple » 🌿 naïve ranking function Lucene index score scores "
         "documents document's length-normalisation b=0.75 1,234 2002 — – ‘quoted’ \"double\" back\\slash x"
         ).split() + ["a" * 1200, "word" * 300]
SEPS = [" ", " ", " ", "\n", "\n\n", "  ", "\n\n\n", "\t", " \n ", ""]


def text(n_tokens: int) -> str:
    out = []
    for _ in range(n_tokens):
        out.append(R.choice(WORDS) if R.random() > 0.02 else R.choice(WORDS[-2:]))
        out.append(R.choice(SEPS))
    return "".join(out)


def fail(msg: str) -> None:
    print("FAIL:", msg)
    raise SystemExit(1)


def splitter() -> None:
    real = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
    mine = gptr.Splitter(1000, 100)
    cases = ["", " ", "\n\n", "a" * 999, "a" * 1000, "a" * 1001, ("x " * 500), ("y\n" * 700), "é" * 2500,
             ("para one.\n\n" * 150), ("🌿" * 1001), " lead and trail \n\n"]
    cases += [text(R.randint(1, 900)) for _ in range(N)]
    for i, t in enumerate(cases):
        a, b = real.split_text(t), mine.split_text(t)
        if a != b:
            fail(f"splitter case {i} ({len(t)} chars): {len(a)} vs {len(b)} chunks")
    print(f"splitter: {len(cases)} texts, chunks equal")


def pages(n: int, size: int) -> list[dict]:
    return [{"url": f"https://browsecomp-plus.invalid/doc/{R.randint(1, 99999)}", "raw_content": text(size)}
            for _ in range(n)]


def context() -> None:
    class Cfg:
        context_filter = "auto"
    k = 0
    for _ in range(max(20, N // 10)):
        ps = pages(R.randint(1, 13), R.choice([5, 50, 400, 1500]))
        q = R.choice(["bm25 saturation k1", "école naïve", "zzz qqq", "the a of", "Lucene index document's score"])
        want = asyncio.run(select_context(q, ps, Cfg(), max_results=10))
        got = gptr.select_context(q, ps)
        if want != got:
            fail(f"select_context differs for {q!r} on {len(ps)} pages")
        k += 1
    print(f"context: {k} page sets, select_context equal")


def json_parts() -> None:
    answers = ['["a", "b", "c"]', '```json\n["a", "b"]\n```', '```\n["a"]\n```', 'Sure:\n```json\n{"server": "x", '
               '"agent_role_prompt": "y"}\n```', "I would pick a finance agent.", "Search for zzzz.",
               'The queries are ["a", "b"] ok', '{"queries": ["a", " ", "b"]}', '{"query": "one"}', '"just one"',
               '', '   ["x"]   ', '{"server": "📚 Agent", "agent_role_prompt": "You are \\"x\\""}',
               '{"server": "", "agent_role_prompt": "r"}', '{"server": "s"}', '[1, 2, null]',
               '{"server": "x", "agent_role_prompt": "y"} and {"a": 1}', '["a", "b",]', "{broken",
               '<think>hm</think>\n["q1", "q2", "q3"]', '```json\n{"server": "A", "agent_role_prompt": "B"}\n```\n']
    covered = 0
    for a in answers:
        try:
            mine = gptr.loads(a)
        except gptr.NotCovered:
            continue
        covered += 1
        if mine != json_repair.loads(a):
            fail(f"json_repair differs on {a!r}: {mine!r} vs {json_repair.loads(a)!r}")

        async def theirs_agent(resp: str):
            async def fake(**k):
                return resp
            real = agent_creator.create_chat_completion
            agent_creator.create_chat_completion = fake
            try:
                return await agent_creator.choose_agent("q", type("C", (), {"smart_llm_model": "m",
                                                                            "smart_llm_provider": "openai",
                                                                            "llm_kwargs": {}})())
            finally:
                agent_creator.create_chat_completion = real
        if asyncio.run(theirs_agent(a)) != gptr.choose_agent(a):
            fail(f"choose_agent differs on {a!r}")
        if query_processing._normalize_sub_queries(json_repair.loads(a), "the query") != gptr.sub_queries(a, "the query"):
            fail(f"sub-queries differ on {a!r}")
    print(f"json: {covered} of {len(answers)} answers covered by the port, all equal to json_repair, choose_agent "
          "and the sub-queries; the rest refused")


def main() -> int:
    splitter()
    context()
    json_parts()
    print("PORT CHECK OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
