#!/usr/bin/env python3
"""Bare runner for the Open Deep Research rebuild (langchain-ai/open_deep_research 1b7d2e80db9f): five harness files on
Fausth's Python engine (harness.yaml the supervisor; brief.yaml, researcher.yaml, compress.yaml, report.yaml launched
runs, spec §13.1), ODR's routing between them in the host (the LangGraph graph's edges), its wire (wire.py) and the
MCP world's answers turned into what the model sees (world.py).

    run.py replay <recording.jsonl> --world <mouseion-world.jsonl> [--report FILE] [--log FILE]
    run.py live --task <question> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of the original ODR made by Mouseion's proxy (proxy/README.md) with the world log of the
same run (runs/2026-12-10-open-deep-research-rec1: odr_run.py's start and end lines, bcp_mcp_server.py's MCP
exchanges). Parallel researchers reach the proxy out of order, so the recording is split into threads by what ODR's
own requests say (research/open-deep-research-versions/concurrency.md): the stage (its system prompt or user prompt,
or its response_format) and, for a researcher and its compression, the research topic (the request's first user
message); within a thread by prefix (a later request extends an earlier one), so two researchers on the same topic
are two threads. Each run the copy launches claims the thread its first request matches and walks it in order
(re-sends included: the OpenAI SDK's own retries and LangChain's with_retry send the same body again). The copy runs
the researchers one after another; the order of the threads doesn't change any request.
  - token-identical: every chat-completions request the copy builds equals ODR's, JSON-normalised, and the report
    says which are also the same bytes;
  - wire-identical (by coverage): every recorded request is one the copy sends (method, path, body), each once.
    ODR sends nothing to the model endpoint but chat completions; the MCP exchanges are the world's.
Exit 0 when both verdicts hold.

live runs a question for real with the search tool refusing (Mouseion never runs a live world from its runners).
Never run in Mouseion's checks.

Ported from Open Deep Research (MIT License, Copyright (c) 2025 LangChain).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from fausth.harness import fill_host_values  # noqa: E402
from fausth.launch import final_answer, final_text, harness_binding  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, run_end, set_when  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402

import wire  # noqa: E402
import world as worlds  # noqa: E402

FILES = {s: HERE / f for s, f in (("supervisor", "harness.yaml"), ("researcher", "researcher.yaml"),
                                  ("compress", "compress.yaml"), ("brief", "brief.yaml"), ("report", "report.yaml"))}
DEFAULTS = {"max_structured_output_retries": 3, "allow_clarification": True, "max_concurrent_research_units": 5,
            "max_researcher_iterations": 6, "max_react_tool_calls": 10, "mcp_prompt": None,
            "research_model_max_tokens": 10000, "compression_model_max_tokens": 8192,
            "final_report_model_max_tokens": 10000, "summarization_model_max_tokens": 8192, "search_api": "tavily"}
# The settings the files are made for; a recording with others isn't covered (run.load refuses it).
COVERED = {"allow_clarification": False, "search_api": "none", "max_structured_output_retries": 3}
# Each file's output limit is ODR's setting for its role (the files carry the defaults; the run's configurable wins).
LIMITS = {"supervisor": "research_model_max_tokens", "researcher": "research_model_max_tokens",
          "brief": "research_model_max_tokens", "compress": "compression_model_max_tokens",
          "report": "final_report_model_max_tokens"}


def settings(configurable: dict[str, Any]) -> dict[str, Any]:
    cfg = {**DEFAULTS, **configurable}
    for k, v in COVERED.items():
        if cfg.get(k) != v:
            raise SystemExit(f"{k}={cfg.get(k)!r}: the files are made for {v!r} (not covered)")
    models = {cfg.get(k) for k in ("research_model", "compression_model", "final_report_model")}
    if len(models) != 1:
        raise SystemExit(f"one model for research, compression and the report (gap 9), not {sorted(models)}")
    return cfg


def load_all(cfg: dict[str, Any], values: dict[str, str]) -> dict[str, dict[str, Any]]:
    """The five files, the researcher's `max_react_tool_calls` set from the run's configurable. The researcher is the
    one ConductResearch's `launch` names (Fausth 0.7.8 §13.1, D4), so the supervisor's run launches exactly it. The
    supervisor's and the researcher's prompts are filled now (ODR formats them once per request from the same values);
    the files the hooks launch are filled when launched, with the brief and the findings of that moment."""
    hs = {s: load_harness(p, values if s == "supervisor" else None) for s, p in FILES.items() if s != "researcher"}
    hs["researcher"] = hs["supervisor"]["tools"]["ConductResearch"]["launch"]
    set_when(hs["researcher"], "compress_at_limit", {"count": "steps", "min": cfg["max_react_tool_calls"]})
    for s, h in hs.items():
        h["request"]["max_tokens"] = int(cfg[LIMITS[s]])
    hs["supervisor"]["tools"]["ConductResearch"]["max_per_reply"] = int(cfg["max_concurrent_research_units"])
    return hs


def get_today_str_values(cfg: dict[str, Any], date: str, question: str) -> dict[str, str]:
    return {"ODR_DATE": date, "MAX_CONCURRENT_RESEARCH_UNITS": str(cfg["max_concurrent_research_units"]),
            "MAX_RESEARCHER_ITERATIONS": str(cfg["max_researcher_iterations"]),
            "MCP_PROMPT": cfg.get("mcp_prompt") or "", "MESSAGES": f"Human: {question}"}


# ---------------------------------------------------------------- the stages

def classify(body: dict[str, Any]) -> tuple[str, str]:
    """(stage, key) of a request, from ODR's own text: the key is a researcher's (or its compression's) topic."""
    msgs = body.get("messages") or []
    if not msgs:
        return "?", ""
    first = msgs[0]
    text = first.get("content") if isinstance(first.get("content"), str) else ""
    if "response_format" in body:
        name = ((body["response_format"].get("json_schema") or {}).get("name"))
        return ("clarify" if name == "ClarifyWithUser" else "brief"), ""
    if first.get("role") == "system":
        topic = msgs[1].get("content", "") if len(msgs) > 1 and isinstance(msgs[1].get("content"), str) else ""
        if text.startswith("You are a research supervisor."):
            return "supervisor", ""
        if text.startswith("You are a research assistant conducting research"):
            return "researcher", topic
        if text.startswith("You are a research assistant that has conducted research"):
            return "compress", topic
    if text.startswith("Based on all the research conducted"):
        return "report", ""
    if text.startswith("You are tasked with summarizing the raw content of a webpage"):
        return "summarize", ""
    return "?", ""


@dataclass
class Thread:
    key: tuple[str, str]
    lines: list[dict[str, Any]] = field(default_factory=list)
    claimed: bool = False


def threads_of(chats: list[dict[str, Any]]) -> dict[tuple[str, str], list[Thread]]:
    """The recorded requests split into threads: by (stage, key), then by prefix within a key."""
    out: dict[tuple[str, str], list[Thread]] = {}
    for e in chats:
        key = classify(e["body"])
        msgs = e["body"].get("messages") or []
        cands = out.setdefault(key, [])
        home = None
        for t in cands:
            last = t.lines[-1]["body"].get("messages") or []
            n = min(len(last), len(msgs))
            if key[0] == "compress":
                if msgs[:n] == last[:n] and (len(msgs) != len(last) or msgs == last):
                    home = t
                    break
            elif msgs == last or (len(msgs) > len(last) and msgs[:len(last)] == last):
                home = t
                break
        if home is None or key[0] in ("brief", "report"):
            home = cands[0] if (cands and key[0] in ("brief", "report", "supervisor")) else None
        if home is None:
            home = Thread(key)
            cands.append(home)
        home.lines.append(e)
    return out


@dataclass
class Stage:
    name: str
    key: str = ""
    stream: replays.Stream | None = None
    fired: int = 0              # a post_response handler's firings (structured retries, compression attempts)
    failed: bool = False
    label: str = ""


# ---------------------------------------------------------------- the host

class Odr:
    """ODR's graph around the engine: the brief, the supervisor's tools, the researchers and their compressions, the
    report; `model` answers from the recording (replay) or the endpoint (live)."""

    def __init__(self, cfg: dict[str, Any], question: str, date: str) -> None:
        self.cfg, self.question = cfg, question
        self.model_id = cfg["research_model"].split(":", 1)[1]
        self.values = get_today_str_values(cfg, date, question)
        self.values.update({"RESEARCH_BRIEF": "", "FINDINGS": ""})
        self.hs = load_all(cfg, self.values)
        self.max_units = int(cfg["max_concurrent_research_units"])
        self.over_limit = self.hs["supervisor"]["texts"]["over_reply_limit"].replace("{max}", str(self.max_units))
        self.asked = False
        self.stack: list[Stage] = [Stage("supervisor", label="supervisor")]
        self.parts: dict[str, Any] = {}             # an MCP result's text → its content blocks
        self.sup_replies: list[list[dict[str, Any]]] = []   # the supervisor's replies' calls
        self.sup_results: dict[str, str] = {}       # call id → text (think_tool, ConductResearch)
        self.notes: list[str] = []
        self.died = ""
        self.exit_why = ""
        self.final_report: str | None = None
        self.last_failure_token_limit = False

    # -- Fausth host
    def user(self) -> str | None:
        if self.asked:
            return None
        self.asked = True
        return self.question

    def interrupts(self, step: int) -> list[dict[str, str]]:
        return []

    def host_values(self) -> dict[str, str]:
        self.values["FINDINGS"] = self.findings()
        return dict(self.values)

    @property
    def stage(self) -> Stage:
        return self.stack[-1]

    def findings(self) -> str:
        """get_notes_from_tool_calls: the contents of the supervisor's tool messages, in ODR's order."""
        notes = []
        for calls in self.sup_replies:
            think = [c for c in calls if c.get("tool") == "think_tool"]
            research = [c for c in calls if c.get("tool") == "ConductResearch"]
            for k, c in enumerate(think + research):
                if c.get("call_id") in self.sup_results:
                    notes.append(self.sup_results[c["call_id"]])
                elif k - len(think) >= self.max_units:   # the engine's over_reply_limit result (max_per_reply)
                    notes.append(self.over_limit)
        return "\n".join(notes)

    def body(self, request: dict[str, Any]) -> dict[str, Any]:
        st = self.stage.name
        return wire.body(request, self.model_id, parts=lambda m: self.parts.get(m.get("text")) if m.get(
            "tool") == "search" else None,
            order=wire.supervisor_order if st == "supervisor" else None)

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        b = self.body(request)
        e, attempts = self.send(b)
        status = int(e.get("status") or 0)
        if status != 200:
            return {"failure": wire.status_error(status, e.get("resp_text") or ""),
                    **({"attempts": attempts} if attempts else {})}
        m = wire.message(e["resp_text"])
        out = wire.to_fausth(m)
        if self.stage.name == "supervisor":
            self.sup_replies.append(out.get("tool_calls") or [])
        return {**out, **({"attempts": attempts} if attempts else {})}

    def send(self, b: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        raise NotImplementedError

    # -- bindings
    def call(self, id: str, input: Any) -> dict[str, Any]:
        out = self.bound(id, input)
        if self.stage.name == "supervisor" and id == "think_tool":
            self.sup_answered(id, [out])
        return out

    def sup_answered(self, tool: str, answers: list[dict[str, Any]]) -> None:
        """The supervisor's tool messages for FINDINGS: the engine runs a reply's calls in order, so these answers are
        the next calls of the reply with this tool."""
        calls = self.sup_replies[-1] if self.sup_replies else []
        todo = (c for c in calls if c.get("tool") == tool and c.get("call_id") not in self.sup_results)
        for out, c in zip(answers, todo):
            if out.get("ok"):
                self.sup_results[c["call_id"]] = out["result"]

    def launch(self, request: dict[str, Any]) -> list[Any]:
        """ConductResearch's `launch` (§13.1): each research topic a run of the researcher the file names, one after
        another (the order of the threads doesn't change any request), its host values filled from the run's (§2.1); its
        answer is its compression (`end`'s `result`)."""
        if request["id"] != "ConductResearch":
            raise InfraFailure(f"{request['id']}: no launch here")
        answers = []
        for topic in request["tasks"]:
            st = Stage("researcher", topic, label=f"researcher {topic[:40]!r}")
            self.stack.append(st)
            try:
                log = run(fill_host_values(request["harness"], self.values), _Task(self, topic))
            finally:
                self.stack.pop()
            reason = run_end(log)
            if reason in ("infra_failure", "host_end"):
                raise (HostEnd if reason == "host_end" else InfraFailure)(f"a researcher ended with {reason}")
            if reason != "harness_end" or "result" not in log.entries[-1]:
                raise InfraFailure("the researcher ended without its compression")
            answers.append(final_answer(log))
        self.sup_answered("ConductResearch", [{"ok": True, "result": a} for a in answers])
        return answers

    def bound(self, id: str, input: Any) -> dict[str, Any]:
        st = self.stage
        if id == "odr_brief":
            return self.stage_run("brief", "", input, answer=self.brief_answer)
        if id == "odr_structured":
            return self.structured(input)
        if id == "odr_exit":
            return self.exit(input)
        if id == "odr_compress":
            return self.compress(input)
        if id == "odr_compress_retry":
            return self.compress_retry(input)
        if id == "odr_report_failed":
            if "failure" in (input.get("reply") or {}):
                # final_report_generation: a token-limit error for a model outside ODR's MODEL_TOKEN_LIMITS (the kit
                # model) ends with this text; ODR's truncation for a known limit isn't built (gap 22)
                err = input["reply"]["failure"]
                self.final_report = ("Error generating final report: Token limit exceeded, however, we could not "
                                     "determine the model's maximum context length. Please update the model map in "
                                     f"deep_researcher/utils.py with this information. {err}"
                                     if self.last_failure_token_limit else f"Error generating final report: {err}")
                return decision("end", text="final_report_generation: the answer failed; ODR writes an error report")
            self.final_report = input["reply"].get("text", "")
            return ALLOW
        if id == "think_tool":
            if not isinstance(input, dict) or "reflection" not in input:
                if st.name == "supervisor":
                    self.died = "KeyError: 'reflection' (supervisor_tools reads tool_call['args']['reflection'])"
                    raise InfraFailure(self.died)
                return {"ok": True, "result": self.from_recording("think_tool", input)}
            return {"ok": True, "result": f"Reflection recorded: {input['reflection']}"}
        if id == "ResearchComplete":
            return {"ok": True, "result": ""}
        if id == "search":
            return self.search(input)
        return {"ok": False, "error": f"unknown binding {id}"}

    def from_recording(self, tool: str, args: Any) -> str:
        raise InfraFailure(f"{tool} with arguments {args!r}: not covered")

    def stage_run(self, name: str, key: str, input: Any, *, answer: Any, history: dict[str, Any] | None = None
               ) -> dict[str, Any]:
        h = input["with"]["harness"]
        if name in LIMITS:  # the included file (harness.yaml's `with`), with the run's output limit
            h = copy.deepcopy(h)
            h.setdefault("request", {})["max_tokens"] = int(self.cfg[LIMITS[name]])
        st = Stage(name, key, label=f"{name}" + (f" {key[:40]!r}" if key else ""))
        self.stack.append(st)
        try:
            bind = harness_binding(self, lambda i: i["with"]["task"], harness=lambda i: h, values=self.host_values(),
                                   answer=lambda log: answer(log, st), history=history)
            return bind(input)
        finally:
            self.stack.pop()

    def brief_answer(self, log: Any, st: Stage) -> dict[str, Any]:
        text = final_text(log)
        try:
            brief = json.loads(text)["research_brief"]
            if not isinstance(brief, str):
                raise TypeError("research_brief is not a string")
        except Exception as e:  # noqa: BLE001
            self.died = f"the brief's structured output failed {st.fired + 1} times: {type(e).__name__}"
            raise InfraFailure(self.died) from None
        self.values["RESEARCH_BRIEF"] = brief
        return decision("replace", text=brief)

    def structured(self, input: dict[str, Any]) -> dict[str, Any]:
        st, reply = self.stage, input["reply"]
        attempts = input["with"]["attempts"]
        # the engine checks the reply against the request's response_format: `output`, else `invalid_output`
        if isinstance((reply.get("output") or {}).get("research_brief"), str):
            return ALLOW
        st.fired += 1
        if st.fired < attempts:
            self.notes.append(f"  brief: the answer isn't ResearchQuestion's JSON (try {st.fired}): with_retry sends "
                              "the same request again")
            return decision("retry")
        return ALLOW   # brief_answer raises: ODR's process dies

    def exit(self, input: dict[str, Any]) -> dict[str, Any]:
        """supervisor_tools' exit check, then the final report."""
        calls = input["reply"].get("tool_calls") or []
        n = len(self.sup_replies)
        why = ""
        if n > self.cfg["max_researcher_iterations"]:
            why = f"research_iterations {n} > max_researcher_iterations {self.cfg['max_researcher_iterations']}"
        elif not calls:
            why = "a reply without tool calls"
        elif any(c.get("tool") == "ResearchComplete" for c in calls):
            why = "ResearchComplete called"
        if not why:
            return ALLOW
        self.exit_why = why
        self.notes.append(f"  supervisor ends: {why}")

        def answer(log: Any, st: Stage) -> dict[str, Any]:
            return decision("end", text=f"supervisor_tools goes to END ({why}); the final report follows")
        return self.stage_run("report", "", input, answer=answer)

    def compress(self, input: dict[str, Any]) -> dict[str, Any]:
        researcher = self.stage
        event = input.get("event")
        hist = self.hs["researcher"]["handlers"]["odr_compress"].get("history")

        def answer(log: Any, st: Stage) -> dict[str, Any]:
            result = "Error synthesizing research report: Maximum retries exceeded" if st.failed else final_text(log)
            return decision("end", result=result, text="the researcher's answer is its compression" if event == "stop"
                            else "researcher_tools goes to compress_research")
        return self.stage_run("compress", researcher.key, input, answer=answer, history=hist)

    def compress_retry(self, input: dict[str, Any]) -> dict[str, Any]:
        st, reply = self.stage, input["reply"]
        if "failure" not in reply:
            return ALLOW
        st.fired += 1
        if st.fired >= input["with"]["attempts"]:
            st.failed = True
            return decision("end", text="compress_research: 3 failed attempts")
        if self.last_failure_token_limit:
            ctx = input["context"]
            last_ai = max((i for i, m in enumerate(ctx) if m["role"] == "assistant"), default=None)
            keep = ctx if last_ai is None else ctx[:last_ai]
            self.notes.append(f"  compression of {st.key[:30]!r}: token limit; ODR drops the messages from the last "
                              "AI message on and asks again")
            return decision("retry", replace_context={"messages": [{"keep": i} for i in range(len(keep))]})
        return decision("retry")

    def search(self, args: Any) -> dict[str, Any]:
        raise NotImplementedError


class _Task:
    """A researcher's run: its topic is its only user message; everything else is the host's."""

    def __init__(self, host: Odr, task: str) -> None:
        self._host, self._task = host, [task]

    def user(self) -> str | None:
        return self._task.pop() if self._task else None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._host, name)


# ---------------------------------------------------------------- replay

class Replay(Odr):
    def __init__(self, path: str, opt: argparse.Namespace) -> None:
        self.world = worlds.World(opt.world)
        start = self.world.start
        cfg = settings(start["configurable"])
        super().__init__(cfg, start["question"], start["date"])
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        self.threads = threads_of(self.chats)
        self.report = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                                     f"lines: {len(self.lines)}; chat requests: {len(self.chats)}; threads: "
                                     f"{sum(len(v) for v in self.threads.values())}; MCP tool calls: "
                                     f"{len(self.world.calls)}")
        self.tally = compare.Tally("odr", lines=self.report.lines)
        self.taken: list[str] = []
        self.sent = 0
        self.ended = ""

    def claim(self, b: dict[str, Any]) -> replays.Stream:
        key = classify(b)
        cands = [t for t in self.threads.get(key, []) if not t.claimed]
        if not cands:   # none on this topic: the stage's next thread, so the difference is shown
            cands = [t for k, v in self.threads.items() if k[0] == key[0] for t in v if not t.claimed]
            cands.sort(key=lambda t: t.lines[0]["seq"])
        if not cands:
            self.ended = f"the recording has no (further) {key[0]} thread" + (f" for {key[1][:40]!r}" if key[1] else "")
            raise HostEnd(self.ended)
        t = next((t for t in cands if t.lines[0]["body"] == b), cands[0])
        t.claimed = True
        st = self.stage
        name = st.name

        sdk = {"n": 0}

        def answered(e: dict[str, Any]) -> bool:
            """A whole answer for this stage. The SDK sends a request up to 3 times (max_retries 2) on no answer,
            408, 409, 429 and 5xx, then raises; compression and the report hand that failure to their post_response
            hooks (ODR's own loops), the other stages' with_retry sends the same body again (all re-sends here)."""
            status = 0 if recording.incomplete(e) else int(e.get("status") or 0)
            if status == 200:
                sdk["n"] = 0
                return True
            if name not in ("compress", "report"):
                return False
            if wire.sdk_retried(status):
                sdk["n"] += 1
                if sdk["n"] < 3:
                    return False
            sdk["n"] = 0
            return True
        return replays.Stream(t.lines, self.tally, path=recording.url_path(t.lines[0]),
                              resend_note="ODR sends the same request again (the SDK's retry or with_retry)",
                              label=lambda n, e: f"{st.label} request {n} (seq {e['seq']})", answered=answered)

    def send(self, b: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        st = self.stage
        if st.stream is None:
            st.stream = self.claim(b)
        try:
            e, attempts = st.stream.send(b, wire.dumps(b))
        except HostEnd as ex:
            self.ended = self.ended or str(ex)
            raise
        self.sent += 1
        status = int(e.get("status") or 0)
        self.last_failure_token_limit = status != 200 and wire.token_limit(status, e.get("resp_text") or "")
        return e, attempts

    def search(self, args: Any) -> dict[str, Any]:
        c = self.world.take("search", args)
        if c is None:
            raise InfraFailure(f"the world log has no (further) tools/call of search with {args!r}")
        content, text = worlds.tool_result(c)
        if isinstance(content, list):
            self.parts[text] = content
        return {"ok": True, "result": text}


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <mouseion-world.jsonl> (the run's world log)")
    r = Replay(path, opt)
    rep, t = r.report, r.tally
    w = r.world
    pinned = [{"name": n, "description": x["description"]} for n, x in r.hs["researcher"]["tools"].items()
              if n == "search"]
    for tools in w.lists:
        got = [{"name": x["name"], "description": x.get("description")} for x in tools]
        if got != pinned:
            t.problem(f"the MCP server listed other tools than the file declares: {got}")
            break
    if w.failed_lists:
        t.problem(f"{w.failed_lists} tools/list request(s) failed: ODR then offers no search tool (not covered)")
    rep.add(f"settings: max_concurrent_research_units {r.cfg['max_concurrent_research_units']}, "
            f"max_researcher_iterations {r.cfg['max_researcher_iterations']}, max_react_tool_calls "
            f"{r.cfg['max_react_tool_calls']}; model {r.model_id}; date {w.start['date']!r}; "
            f"MCP tools/list answers {len(w.lists)}")
    log = None
    try:
        log = run(r.hs["supervisor"], r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    rep.add(*r.notes)
    world_end = (w.end or {}).get("error")
    if reason == "harness_end":
        complete = True
        rep.add(f"the copy ends where ODR's graph does: {end_text(log)}")
        if w.end is None:
            t.problem("the world log has no end line: ODR's run didn't finish")
        elif world_end:
            t.problem(f"ODR's run ended with an error the copy doesn't predict: {world_end}")
        elif w.end.get("final_report") != r.final_report:
            t.problem("the final report differs from the one ODR returned")
    elif reason == "infra_failure" and r.died:
        complete = bool(world_end)
        rep.add(f"the copy ends where ODR's process dies: {r.died}; ODR's world log: {world_end or '(no error)'}")
        if not world_end:
            t.problem("ODR's run didn't die here")
    elif reason in ("host_end", "infra_failure"):
        complete = False
        rep.add(f"the copy ends where the recording does: {r.ended or reason}")
        if w.end is not None:
            t.problem("ODR's run finished (the world log's end line), so the recording is whole: the copy stops early")
    else:
        complete = False
        t.problem(f"run stopped ({reason})")
    unsent = len(r.chats) - t.compared
    if unsent and complete:
        t.problem(f"not replayed: {unsent} chat request(s) of the recording")
    if w.unused() and complete:
        t.problem(f"not replayed: {w.unused()} MCP tool call(s) of the world log")
    rep.add(verdict.token(t.problems, complete, t.same_bytes, t.compared, what="chat requests"))
    rep.add(verdict.wire_coverage(t.problems, unsent if complete else 0, complete,
                                  "by thread: stage and research topic, then prefix"))
    cli.write_log(getattr(opt, "log", None), log)
    return rep.finish(t.problems == 0 and not (unsent and complete), getattr(opt, "report", None))


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    import datetime
    now = datetime.datetime.now()
    cfg = settings({"allow_clarification": False, "search_api": "none",
                    **{k: f"openai:{cli.model_id(opt.model)}" for k in
                       ("research_model", "compression_model", "final_report_model", "summarization_model")},
                    "max_concurrent_research_units": 3, "max_researcher_iterations": 3, "max_react_tool_calls": 5})
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=3, statuses={lives.NO_ANSWER, 408, 409, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: 0.5 * 2 ** n)

    class Live(Odr):
        def send(self, b: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
            text = lives.post(url, wire.dumps(b), headers, retry=retry, timeout=600)
            return {"status": 200, "resp_text": text}, []

        def search(self, args: Any) -> dict[str, Any]:
            return {"ok": True, "result": "Error executing tool: Mouseion's runner has no search world."}

    host = Live(cfg, opt.task, f"{now:%a} {now:%b} {now.day}, {now:%Y}")
    return lives.finish(run(host.hs["supervisor"], host), opt.log)


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=replay_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
