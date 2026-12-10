"""Scripted model answers for checks/odr_side.py: each request ODR makes is classified by its own text (which stage,
which researcher, which step of it) and answered as a Chat Completions endpoint would. No endpoint is called.

Scenarios:
- `main`: the run's settings. Brief; supervisor 1 calls think_tool, then three ConductResearch (A, B, C; the limit
  is 3) and a fourth one over the limit; A searches twice in one reply, reflects, then answers without calls;
  B searches, then calls ResearchComplete; C's first request fails twice with 500 (the SDK's own retries) and its
  search finds nothing; supervisor 2 delegates one more (D, hits max_react_tool_calls 5 with searches), supervisor 3
  calls ResearchComplete; the final report. Replies carry `reasoning_content` as KIT's GLM sends it.
- `clarify`: allow_clarification on; the clarification answer says no question is needed; one researcher; the
  supervisor's reply has no calls (exit by "no tool calls").
- `overflow`: the compression request is refused once with a 400 `context_length_exceeded` (ODR then drops up to
  the last AI message and asks again); the supervisor hits max_researcher_iterations; the final report request is
  refused with a token-limit 400 (no model limit known: ODR writes the error report without asking again).
- `brief_retry`: the brief's first answer isn't JSON (with_retry sends it again); a researcher's search with a bad
  argument name (the MCP server's error, ODR's "Error executing tool"). (A call of an unknown tool raises KeyError
  in researcher_tools and ends the research phase: not covered, NOTES.md gap 12.)
"""
from __future__ import annotations

import json
import re
from typing import Any

QUESTION = ("Which learning institution held a three-day event in 2002 in support of a group of people, and whose "
            "biology students went on a plant-sampling trip in 2022?")


def message(content: str | None, calls: list[tuple[str, str, dict]] | None = None, reasoning: str | None = None
            ) -> dict[str, Any]:
    m: dict[str, Any] = {"role": "assistant", "content": content}
    if reasoning is not None:
        m["reasoning_content"] = reasoning
    if calls:
        m["tool_calls"] = [{"id": cid, "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
                           for cid, name, args in calls]
    return m


def completion(msg: dict[str, Any], n: int, finish: str | None = None) -> dict[str, Any]:
    return {"id": f"chatcmpl-check-{n}", "object": "chat.completion", "created": 1796800000 + n,
            "model": "kit.glm-5.3-flash",
            "choices": [{"index": 0, "message": msg,
                         "finish_reason": finish or ("tool_calls" if msg.get("tool_calls") else "stop")}],
            "usage": {"prompt_tokens": 1000 + n, "completion_tokens": 100 + n, "total_tokens": 1100 + 2 * n}}


def classify(body: dict[str, Any]) -> tuple[str, str, int]:
    """(stage, key, n): the stage, the thread's key (a researcher's topic), the number of earlier replies in it."""
    msgs = body["messages"]
    first = msgs[0]
    text = first["content"] if isinstance(first["content"], str) else json.dumps(first["content"])
    replies = sum(1 for m in msgs if m["role"] == "assistant")
    if "response_format" in body:
        name = body["response_format"]["json_schema"]["name"]
        return ("clarify" if name == "ClarifyWithUser" else "brief"), "", 0
    if first["role"] == "system" and text.startswith("You are a research supervisor."):
        return "supervisor", "", replies
    if first["role"] == "system" and text.startswith("You are a research assistant conducting research"):
        return "researcher", msgs[1]["content"], replies
    if first["role"] == "system" and text.startswith("You are a research assistant that has conducted research"):
        return "compress", msgs[1]["content"], replies
    if text.startswith("Based on all the research conducted"):
        return "report", "", 0
    raise ValueError(f"unknown request: {text[:80]!r}")


def topic_letter(topic: str) -> str:
    m = re.match(r"Topic ([A-Z]):", topic)
    return m.group(1) if m else "?"


def topic(letter: str, what: str) -> str:
    return (f"Topic {letter}: {what} Find the institution's name, the dates, and the sources that confirm each "
            f"criterion; describe what each source says in detail so the supervisor can judge it.")


OVERFLOW = {"error": {"message": "This model's maximum context length is 1000 tokens. However, your messages resulted "
                                 "in 1200 tokens. Please reduce the length of the messages.",
                      "type": "invalid_request_error", "param": "messages", "code": "context_length_exceeded"}}
SERVER_ERROR = {"error": {"message": "Internal Server Error", "type": "server_error"}}


class Scenario:
    question = QUESTION
    configurable: dict[str, Any] = {}

    def __init__(self) -> None:
        self.n = 0
        self.seen: dict[tuple[str, str, int], int] = {}

    def delay(self, seq: int) -> float:
        return 0.0

    def answer(self, body: dict[str, Any] | None, seq: int) -> tuple[int, Any]:
        assert body is not None
        stage, key, n = classify(body)
        k = (stage, key, n)
        self.seen[k] = self.seen.get(k, 0) + 1
        out = self.reply(stage, key, n, self.seen[k], body)
        if isinstance(out, tuple):
            return out
        self.n += 1
        return 200, completion(out, seq)

    def reply(self, stage: str, key: str, n: int, attempt: int, body: dict[str, Any]) -> Any:
        raise NotImplementedError


class Main(Scenario):
    def delay(self, seq: int) -> float:
        return 0.01 * (seq % 3)

    def reply(self, stage: str, key: str, n: int, attempt: int, body: dict[str, Any]) -> Any:
        if stage == "brief":
            return message(json.dumps({"research_brief": "Identify the learning institution that held a three-day "
                                       "support event in 2002 and whose biology students sampled plants in 2022."}),
                           reasoning="The user wants one institution; I restate the criteria.")
        if stage == "supervisor":
            if n == 0:
                return message("", [("call_think_1", "think_tool", {"reflection": "Split the criteria: the 2002 "
                                     "event, the 2003 graduation, the 2022 trip."}),
                                    ("call_cr_a", "ConductResearch", {"research_topic": topic("A", "Schools that held "
                                     "a three-day support event from Thursday to Saturday in 2002.")}),
                                    ("call_cr_b", "ConductResearch", {"research_topic": topic("B", "Schools whose "
                                     "2003 graduation fell on the fourth Sunday of a month.")}),
                                    ("call_cr_c", "ConductResearch", {"research_topic": topic("C", "A 2022 article "
                                     "about biology students gathering plant samples.")}),
                                    ("call_cr_d0", "ConductResearch", {"research_topic": topic("E", "Over the limit.")})],
                               reasoning="Three researchers in parallel.")
            if n == 1:
                return message("Need one more check.", [("call_cr_d", "ConductResearch", {"research_topic": topic(
                    "D", "Confirm the institution's name across all criteria.")})])
            return message(None, [("call_done", "ResearchComplete", {})])
        if stage == "researcher":
            t = topic_letter(key)
            if t == "A":
                if n == 0:
                    m = message(None, [("call_a_s1", "search", {"query": "three-day festival 2002 school"}),
                                       ("call_a_s2", "search", {"query": "école plants Thursday"})],
                                reasoning="Two searches at once.")
                    m["tool_calls"][1]["function"]["arguments"] = '{"query":"\\u00e9cole plants Thursday"}'
                    return m
                if n == 1:
                    return message("", [("call_a_t", "think_tool", {"reflection": "Doc 101 matches the 2002 event."})])
                return message("The Example school held the 2002 festival (doc 101).",
                               reasoning="Enough for topic A.")
            if t == "B":
                if n == 0:
                    return message("Searching graduation dates.", [("call_b_s1", "search", {"query": "graduation 2003"})])
                return message(None, [("call_b_done", "ResearchComplete", {})])
            if t == "C":
                if n == 0 and attempt <= 2:
                    return 500, SERVER_ERROR
                if n == 0:
                    return message(None, [("call_c_s1", "search", {"query": "zzzz nothing matches"})])
                return message("Nothing found for topic C.")
            if t == "D":
                return message(None, [(f"call_d_s{n}", "search", {"query": f"plants biology {2018 + n}"})])
        if stage == "compress":
            return message(f"Cleaned findings for topic {topic_letter(key)}: Example school (doc 101).",
                           reasoning="Keep every statement.")
        if stage == "report":
            return message("# Answer\n\nThe Example school.\n\n### Sources\n[1] doc 101")
        raise ValueError(f"main: no answer for {stage} {key[:20]!r} {n}")


class Clarify(Scenario):
    configurable = {"allow_clarification": True, "max_concurrent_research_units": 2}

    def reply(self, stage: str, key: str, n: int, attempt: int, body: dict[str, Any]) -> Any:
        if stage == "clarify":
            return message(json.dumps({"need_clarification": False, "question": "",
                                       "verification": "I will research the institution now."}))
        if stage == "brief":
            return message(json.dumps({"research_brief": "Find the institution."}))
        if stage == "supervisor":
            if n == 0:
                return message(None, [("call_cr_1", "ConductResearch", {"research_topic": topic("A", "The 2002 "
                                       "event.")})])
            return message("I have enough to answer.")
        if stage == "researcher":
            if n == 0:
                return message(None, [("call_s", "search", {"query": "Example school festival"})])
            return message("Found doc 101.")
        if stage == "compress":
            return message("Doc 101: the Example school.")
        if stage == "report":
            return message("The Example school.")
        raise ValueError(stage)


class Overflow(Scenario):
    configurable = {"max_researcher_iterations": 1, "max_concurrent_research_units": 1}

    def reply(self, stage: str, key: str, n: int, attempt: int, body: dict[str, Any]) -> Any:
        if stage == "brief":
            return message(json.dumps({"research_brief": "Find the institution."}))
        if stage == "supervisor":
            return message(None, [(f"call_cr_{n}", "ConductResearch", {"research_topic": topic("A", f"Round {n}.")})])
        if stage == "researcher":
            if n == 0:
                return message(None, [("call_s1", "search", {"query": "festival 2002"})])
            if n == 1:
                return message(None, [("call_s2", "search", {"query": "plants 2022"})])
            return message("Done.")
        if stage == "compress":
            last_user = body["messages"][-1]
            if last_user["role"] == "user" and attempt == 1 and "Round 0" in key:
                return 400, OVERFLOW
            return message("Compressed.")
        if stage == "report":
            return 400, OVERFLOW
        raise ValueError(stage)


class BriefRetry(Scenario):
    configurable = {"max_concurrent_research_units": 1, "max_researcher_iterations": 1}

    def reply(self, stage: str, key: str, n: int, attempt: int, body: dict[str, Any]) -> Any:
        if stage == "brief":
            if attempt == 1:
                return message("The brief is: find the institution.")
            return message(json.dumps({"research_brief": "Find the institution."}))
        if stage == "supervisor":
            if n == 0:
                return message(None, [("call_cr", "ConductResearch", {"research_topic": topic("A", "Everything.")})])
            return message(None, [("call_done", "ResearchComplete", {})])
        if stage == "researcher":
            if n == 0:
                return message(None, [("call_bad", "search", {"q": "wrong argument name"})])
            return message("No results.")
        if stage == "compress":
            return message("Nothing found.")
        if stage == "report":
            return message("Unknown.")
        raise ValueError(stage)


SCENARIOS = {"main": Main, "clarify": Clarify, "overflow": Overflow, "brief_retry": BriefRetry}
