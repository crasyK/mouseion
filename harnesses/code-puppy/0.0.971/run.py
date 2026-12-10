#!/usr/bin/env python3
"""Bare runner for the Code Puppy 0.0.971 rebuild (what Harbor 0.27.0's `code-puppy` adapter runs, with Mouseion's
wrapper): harness.yaml and agents/*.yaml on Fausth's Python engine, pydantic-ai's Chat Completions wire (wire.py),
Code Puppy's tool-call pipeline (tools.py), its compaction (compaction.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE] [--window N] [--protected-tokens N]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
                [--log FILE] [--no-tools] [--window N] [--protected-tokens N]

--window is the model entry's `context_length` (default 128,000), --protected-tokens puppy.cfg's
`protected_token_count` (default 50,000): they set every agent's compaction hook, its `when` (past 85 % of the
window) and its `with`.

replay checks a recording of the original made by Mouseion's proxy (proxy/README.md). The copy gets Code Puppy's
recorded answers and the tool results it sent, and two verdicts come out:
  - token-identical: every chat-completions request the copy sends equals Code Puppy's, JSON-normalised (the
    report says which are also the same bytes); a sub-agent's requests are matched by its agent id, so concurrent
    sub-agents may interleave;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), retries included, equals
    the recorded one in order.
Host values come from the recorded requests: each agent's id (`Your ID is …`), the main agent's AGENTS.md text, the
task as Code Puppy sent it (already flattened, so the cp_task hook allows it as it is). The report lists every place
where the host's record, not the engine's request, decided a token (`stand-ins`, NOTES.md). A recording ends where
Code Puppy's run did (a reply with text, an exhausted retry budget, an HTTP error it doesn't retry) or where a
timeout killed the trial; the copy is compared as far as it goes. Exit 0 when both verdicts hold.

live runs a task for real. The tools are stubs that refuse (tools.run_tool): Mouseion's runners never execute
model-chosen commands. --no-tools answers every call with a fixed text (for smoke tests; not Code Puppy's
behaviour). Never run in Mouseion's checks.

Ported from Code Puppy 0.0.971 (MIT License, Copyright (c) 2025 Mike Pfaffenberger) and pydantic-ai 2.64.0 (MIT
License, Copyright (c) Pydantic Services Inc.).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shlex
import sys
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from fausth.schema import compile_schema  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402

import compaction  # noqa: E402
import prompt_values  # noqa: E402
import tools  # noqa: E402
import wire  # noqa: E402

AGENTS = ("code-puppy", "agent-creator", "helios", "model-judge", "planning-agent", "qa-kitten", "web-retriever",
          "obsidian-agent")
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}   # the SDK's (2 retries) and Code Puppy's transport's (5)
RETRY = lives.Retry(tries=3, statuses=frozenset({lives.NO_ANSWER} | RETRY_STATUS))
SUMMARIZER = "You are a context summarization assistant. Extract the most important information from conversations."
DEPTH_LIMIT = 4


# Code Puppy's compaction settings, one for every agent (the model entry's context_length, puppy.cfg's
# protected_token_count); None keeps the file's.
SETTINGS: dict[str, int | None] = {"window": None, "protected_tokens": None}


def load(rel: str, values: dict[str, str]) -> dict[str, Any]:
    """An agent's harness file with the host's values; the settings above give its compaction hook's `when` (the
    estimate past 85 % of the window: capabilities/compaction.py's threshold 0.85) and `with` at load."""
    window = SETTINGS["window"]
    when = {"compaction": {"count": "tokens", "min": 85 * window // 100 + 1}} if window else None
    h = load_harness(HERE / rel, values, when=when)
    hook = next(x for x in h["hooks"] if x["id"] == "compaction")
    for k, v in SETTINGS.items():
        if v is not None:
            hook["with"][k] = v
    return h


def settings(opt: argparse.Namespace) -> None:
    SETTINGS["window"] = opt.window
    SETTINGS["protected_tokens"] = opt.protected_tokens


def threshold(h: dict[str, Any]) -> int:
    """The compaction's trigger: the hook's `when` (Fausth 0.7.4 §5.5), the estimate past 85 % of the window."""
    return next(x for x in h["hooks"] if x["id"] == "compaction")["when"]["min"]


def flatten(prompt: str) -> str:
    """parse_prompt_attachments' text for a prompt without attachments (command_line/attachments.py)."""
    mark = "\u0000ESCAPED_SPACE\u0000"
    masked = prompt.replace("\\ ", mark)
    try:
        tokens = shlex.split(masked, posix=True) if masked else []
    except ValueError:
        tokens = masked.split()
    text = " ".join(t.replace(mark, " ") for t in tokens).strip()
    return " ".join(text.split())


# ---------------------------------------------------------------- the rules, shared by replay and live

class Rules:
    """One agent run's Code Puppy state: each call's outcome, the reply's call order, the retry budgets."""

    def __init__(self, h: dict[str, Any], notes: wire.Notes, flatten_task: bool,
                 refused: Any = None) -> None:
        self.notes, self.flatten_task = notes, flatten_task
        self.schemas = {k: t.get("input", {}) for k, t in h["tools"].items()}
        self.checks = {k: compile_schema(s) for k, s in self.schemas.items()}  # for the report only
        # the text of a call pydantic refuses (replay: the recorded tool message; live: its error list)
        self.refused = refused or (lambda cid, o: tools.errors_text(o.errors))
        self.output_retries = 0
        self.tool_retries: dict[str, int] = {}
        self.order: list[str] = []
        self.cur = ""
        self.recorded_args: dict[str, str] = {}   # replay: a call's argument text in later requests
        self.ended = ""

    def outcome_of(self, c: dict[str, Any]) -> tools.Outcome:
        raw = c.get("raw", c.get("malformed", ""))
        rec = self.recorded_args.get(c["call_id"])
        repaired = None
        if rec is not None and not rec.startswith('{"INVALID_JSON":'):
            try:
                json.loads(raw)
            except ValueError:
                repaired = rec  # json_repair's result, as the recording shows it (NOTES.md gap 2)
        o = tools.outcome(c["tool"], raw, self.schemas, repaired)
        if o.repaired and repaired is not None:
            self.notes.stand_ins.append(f"call {c['call_id']}: json_repair's result taken from the recording")
        return o

    def on_reply(self, inp: dict[str, Any]) -> dict[str, Any]:
        reply, w = inp["reply"], inp["with"]
        calls = reply.get("tool_calls") or []
        if not calls and not reply.get("text"):
            self.output_retries += 1
            if self.output_retries > w["output_retries"]:
                self.ended = f"Exceeded maximum output retries ({w['output_retries']})"
                return decision("end", text=self.ended)
            return decision("retry", text=w["no_output"], wrap=False)
        self.order = [c["call_id"] for c in calls]
        self.cur = ""
        failed, ok = [], []
        for c in calls:
            o = self.outcome_of(c)
            self.notes.outcomes[c["call_id"]] = o
            (ok if o.status == "ok" else failed).append(c["tool"])
        for name in failed:
            if self.tool_retries.get(name, 0) >= w["tool_retries"]:
                self.ended = f"Tool {name!r} exceeded max retries count of {w['tool_retries']}"
                return decision("end", text=self.ended)
        nxt = {k: v for k, v in self.tool_retries.items() if k not in ok}
        nxt.update({name: self.tool_retries.get(name, 0) + 1 for name in failed})
        self.tool_retries = nxt
        return ALLOW

    def on_args(self, inp: dict[str, Any]) -> dict[str, Any]:
        tool = inp["call"]["tool"]
        start = self.order.index(self.cur) + 1 if self.cur in self.order else 0
        cid = next((x for x in self.order[start:] if x in self.notes.outcomes
                    and self.notes.outcomes[x].status != "unknown"), None)
        if cid is None:
            raise InfraFailure(f"pre_check for {tool} without a pending call")
        self.cur = cid
        o = self.notes.outcomes[cid]
        # the call's arguments as pydantic-ai keeps them (validated, or as parsed for a call it refuses): what it runs
        # with and what later requests show; the shown schema checks nothing (`check_arguments: none`)
        if o.status == "ok" and not self.checks[tool](o.args):
            self.notes.lax.append(cid)
        return decision("modify", args=o.args, shown="modified", args_text=o.args_text)

    def on_reject(self, inp: dict[str, Any]) -> dict[str, Any]:
        """pydantic-ai's verdict: a refused call gets its error list as the result (`reject`)."""
        o = self.notes.outcomes[self.cur]
        return ALLOW if o.status == "ok" else decision("reject", text=self.refused(self.cur, o))

    def on_task(self, inp: dict[str, Any]) -> dict[str, Any]:
        if not self.flatten_task:
            return ALLOW
        return decision("replace", text=flatten(inp["message"]))

    def note_reply(self, reply: wire.Reply) -> None:
        self.notes.note_reply(reply)


def agent_of(body: dict[str, Any]) -> str:
    """The agent a recorded request belongs to: `<name>-<id>` from its system prompt, or `summary`."""
    msgs = body.get("messages") or []
    s = msgs[0].get("content") if msgs and msgs[0].get("role") == "system" else ""
    if s == SUMMARIZER:
        return "summary"
    m = re.search(r"Your ID is `([a-z][a-z0-9-]*-[0-9a-f]{6})`\. Use this", s or "")
    return m.group(1) if m else "?"


class Session:
    """The recording: its requests, consumed as the copy sends its own, and the comparisons."""

    def __init__(self, path: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        for e in self.chats:
            e["agent"] = agent_of(e["body"])
        self.used = [False] * len(self.chats)
        self.rep = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: {len(self.chats)}")
        self.report = self.rep.lines
        self.tally = compare.Tally("Code Puppy", self.report)
        self.retries = 0
        self.tried: list[str] = []  # the requests sent again before the last answer (Fausth 0.7.3 `attempts`)
        self.sent: list[tuple[int, str]] = []        # (recorded index, the copy's body text), in the copy's order
        self.end = ""                                 # why the original's run ended, when the recording says
        self.ended = ""                               # where the recording ran out
        self.tool_msgs: dict[str, str] = {}
        self.call_args: dict[str, str] = {}
        self.images: dict[str, dict[str, Any]] = {}   # wire.Notes.images, as recorded
        for e in self.chats:
            image_call = None
            for m in e["body"].get("messages", []):
                if m.get("role") == "tool":
                    self.tool_msgs.setdefault(m["tool_call_id"], m.get("content") or "")
                    if image_call is None and (m.get("content") or "").startswith("Image loaded from: "):
                        image_call = m["tool_call_id"]
                    continue
                if image_call is not None and m.get("role") == "user" and isinstance(m.get("content"), list):
                    self.images.setdefault(image_call, m)
                image_call = None
                for c in m.get("tool_calls") or []:
                    self.call_args.setdefault(c["id"], c["function"]["arguments"])
        h = {k.lower(): v for k, v in (self.chats[0].get("req_headers") or {}).items()}
        self.headers = h

    def next_for(self, agent: str) -> int | None:
        """The first unconsumed request of `agent` (a summary request only when it is the very next one)."""
        for i, e in enumerate(self.chats):
            if self.used[i]:
                continue
            if agent == "summary":
                return i if e["agent"] == "summary" else None
            if e["agent"] == agent:
                return i
        return None

    def exchange(self, mine: dict[str, Any], agent: str) -> dict[str, Any] | None:
        text = wire.dumps(mine)
        self.tried = []
        while True:
            i = self.next_for(agent)
            if i is None:
                self.ended = f"the recording has no further request of {agent}"
                raise HostEnd(self.ended)
            e = self.chats[i]
            self.used[i] = True
            self.sent.append((i, text))
            self.tally.compare(f"request {i + 1} (seq {e.get('seq')}, {agent})", mine, text, e["body"], e["req_text"])
            if recording.answered(e):
                return e
            status = int(e.get("status") or 0)
            why = f"HTTP {status}" if status else f"no answer ({e.get('error') or 'abandoned'})"
            if status and status not in RETRY_STATUS:
                self.report.append(f"  {why}: Code Puppy doesn't retry this; its run ends with the error")
                self.end = why
                return None
            if self.next_for(agent) is None:
                self.report.append(f"  {why}: Code Puppy would retry, but the recording ends")
                self.end = why
                return None
            self.retries += 1
            self.tried.append(f"seq {e.get('seq')}: {why}")
            self.report.append(f"  {why}: Code Puppy sends the same request again (SDK / transport retry)")

    def complete(self) -> bool:
        return all(self.used)

    def attempts(self) -> dict[str, Any]:
        t, self.tried = self.tried, []
        return {"attempts": t} if t else {}


class AgentRun(Host):
    """The engine's host for one agent's run (the main agent or a sub-agent) in a replay."""

    def __init__(self, s: Session, rel: str, values: dict[str, str], task: str, agent: str, cfg: wire.WireConfig,
                 notes: wire.Notes, depth: int, chain: list[str]) -> None:
        super().__init__(task, values)
        self.s, self.agent = s, agent
        self.h = load(rel, values)
        self.cfg, self.notes, self.depth, self.chain = cfg, notes, depth, chain
        self.rules = Rules(self.h, notes, flatten_task=False,
                           refused=lambda cid, o: s.tool_msgs.get(cid) or tools.errors_text(o.errors))
        self.rules.recorded_args = s.call_args
        self.raw_summaries: dict[str, str] = {}
        self.last_text = ""
        self.end = ""

    def tokens(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The host's count (Fausth 0.7.4 §5.5), from the recording (§14): past the trigger exactly when Code Puppy's
        next request is a summary request."""
        return {"tokens": threshold(self.h) if self.s.next_for("summary") is not None else 0}

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        e = self.s.exchange(wire.main_body(request, self.cfg, self.notes), self.agent)
        if e is None:
            self.end = self.s.end
            raise HostEnd(f"Code Puppy's run ends: {self.s.end}")
        reply = wire.parse_stream(e.get("resp_text") or "")
        self.rules.note_reply(reply)
        self.last_text = reply.text
        return {**wire.to_fausth(reply), **self.s.attempts()}

    def compact(self, inp: dict[str, Any]) -> dict[str, Any]:
        i = self.s.next_for("summary")
        if i is None:
            return ALLOW
        # the main request after the summary: [system, task, summary, tail…] gives how much was kept
        nxt = next((e for j, e in enumerate(self.s.chats) if j > i and not self.s.used[j] and e["agent"] == self.agent),
                   None)
        context = inp["context"]
        if nxt is None:
            keep = 0
            self.notes.stand_ins.append("compaction: the recording ends after the summary request; nothing kept")
        else:
            tail = nxt["body"]["messages"][3:]
            keep = max(0, len(tail) - sum(m in self.s.images.values() for m in tail))  # image messages aren't the engine's
            self.notes.stand_ins.append(f"compaction: when and how much ({keep} messages kept) from the recording")
        dropped = context[:len(context) - keep] if keep else list(context)
        prev = compaction.previous_summary(context, self.raw_summaries)
        body = wire.summary_body(self.cfg, compaction.summary_prompt(dropped, self.notes, prev))
        e = self.s.exchange(body, "summary")
        if e is None:
            self.end = self.s.end
            raise HostEnd(f"Code Puppy's run ends: {self.s.end}")
        summary = wire.parse_unstreamed(e.get("resp_text") or "").strip()
        d = compaction.decision(context, keep, summary)
        self.raw_summaries[d["messages"][1]["text"]] = summary
        return {"ok": True, "result": d}

    def invoke(self, args: dict[str, Any]) -> None:
        """invoke_agent: the sub-agent's run (a launched run, §13.1), from its first recorded request on."""
        name = args.get("agent_name")
        if name not in AGENTS or self.depth + 1 > DEPTH_LIMIT:
            return
        mark = f"You are the sub-agent `{name}`, not the main agent."
        i = next((j for j, e in enumerate(self.s.chats) if not self.s.used[j]
                  and mark in (e["body"]["messages"][0].get("content") or "")), None)
        if i is None:
            return
        sid = self.s.chats[i]["agent"]
        values = {"AGENT_ID6": sid.rsplit("-", 1)[1], "SUBAGENT_DEPTH": str(self.depth + 1),
                  "SUBAGENT_CHAIN": " -> ".join(["main agent", *self.chain, name])}
        home = prompt_values.AGENTS_DIR.search(self.s.chats[i]["body"]["messages"][0]["content"])
        values["HOME"] = home.group(1) if home else "/root"  # agent-creator's prompt names it
        if args.get("session_id"):
            self.notes.stand_ins.append(f"invoke_agent {name}: session_id {args['session_id']!r} (a continued "
                                        "sub-agent session is not rebuilt; NOTES.md gap 7)")
        child = AgentRun(self.s, f"agents/{name}.yaml", values, args.get("prompt", ""), sid, self.cfg, self.notes,
                         self.depth + 1, [*self.chain, name])
        log = run(child.h, child)
        reason = run_end(log)
        self.s.report.append(f"  sub-agent {sid} ({name}) ended: {reason}")
        if reason not in ("stop", "harness_end"):
            raise HostEnd(f"the sub-agent {sid} ended with {reason}: {self.s.ended or self.s.end}")

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "cp_task":
            return self.rules.on_task(input)
        if id == "cp_compact":
            return self.compact(input)
        if id == "cp_reply":
            r = self.rules.on_reply(input)
            if r["result"]["decision"] == "end":
                self.end = self.rules.ended
            return r
        if id == "cp_args":
            return self.rules.on_args(input)
        if id == "cp_reject":
            return self.rules.on_reject(input)
        cid = self.rules.cur
        if id == "invoke_agent":
            self.invoke(input)
        text = self.s.tool_msgs.get(cid)
        if text is None:
            self.s.ended = f"the recording has no result for call {cid} ({id}): Code Puppy's run ended after this reply"
            raise HostEnd(self.s.ended)
        return {"ok": True, "result": text}


def replay(path: str, opt: argparse.Namespace) -> int:
    settings(opt)
    s = Session(path)
    first = next(e for e in s.chats if e["agent"].startswith("code-puppy-") and
                 "Sub-agent execution context" not in e["body"]["messages"][0]["content"])
    body = first["body"]
    values = prompt_values.main_values(body["messages"][0]["content"])
    cfg = wire.WireConfig(model=body["model"], max_tokens=body.get("max_completion_tokens", 19200),
                          effort=body.get("reasoning_effort"), thinking="thinking" in body)
    task = next(m["content"] for m in body["messages"] if m["role"] == "user")
    notes = wire.Notes(images=s.images)
    main = AgentRun(s, "harness.yaml", values, task, first["agent"], cfg, notes, 0, [])
    rep, t = s.rep, s.tally
    rep.add(f"model {cfg.model}, reasoning_effort {cfg.effort or '(none)'}, max_completion_tokens {cfg.max_tokens}; "
            f"agent id {values['AGENT_ID6']}; AGENTS.md: {'yes' if values['PUPPY_RULES'] else 'none'}")
    ua = s.headers.get("user-agent")
    if ua != "Code-Puppy/0.0.971":
        t.problem(f"user-agent {ua!r} is not Code-Puppy/0.0.971")
    log = None
    try:
        log = run(main.h, main)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    complete = False
    if reason == "stop":
        rep.add("the copy ends where Code Puppy's run does: a reply with text finishes the run")
        complete = True
    elif reason == "harness_end":
        rep.add(f"the copy ends where Code Puppy's run does (harness_end): {main.end}")
        complete = True
    elif reason == "host_end" and (main.end or s.end) and s.complete():
        rep.add(f"the copy ends where Code Puppy's run does (host_end): {main.end or s.end}")
        complete = True
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {s.ended or main.end or s.end}")
    else:
        t.problem(f"run stopped ({reason}){': ' + s.ended if s.ended else ''}")
    left = s.used.count(False)
    if left:
        t.problem(f"not replayed: {left} chat request(s)")
    if s.retries:
        rep.add(f"{s.retries} request(s) sent again after a failed answer")
    if notes.stand_ins:
        seen: dict[str, int] = {}
        for x in notes.stand_ins:
            seen[x] = seen.get(x, 0) + 1
        rep.add(f"stand-ins (the host's record, not the engine's request, decided these): {len(seen)}")
        rep.add(*[f"  {x} ({n}×)" for x, n in list(seen.items())[:40]])
    if notes.lax:
        rep.add(f"{len(notes.lax)} call(s) with arguments pydantic accepted and the schema doesn't: run as sent "
                "(check_arguments: none)")
    rep.add(verdict.token(t.problems, complete, t.same_bytes, t.compared, what="chat requests"))
    expected = [("POST", "/v1/chat/completions", b) for _, b in s.sent]
    wire_ok, lines = verdict.wire_sequence(expected, recording.sequence(s.lines), complete, "Code Puppy")
    rep.add(*lines[:1])  # the verdict line only, as before
    cli.write_log(opt.log, log)
    return rep.finish(t.problems == 0 and wire_ok, opt.report)


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    settings(opt)
    url = opt.base_url.rstrip("/") + "/chat/completions"
    cfg = wire.WireConfig(model=cli.model_id(opt.model), effort=opt.effort or "max")
    notes = wire.Notes()
    headers = {"accept": "application/json", "content-type": "application/json",
               "authorization": f"Bearer {os.environ.get(opt.key_env, '')}",
               "user-agent": "Code-Puppy/0.0.971", "x-stainless-lang": "python",
               "x-stainless-package-version": "3.60.0", "x-stainless-os": "Linux", "x-stainless-arch": "x64",
               "x-stainless-runtime": "CPython", "x-stainless-runtime-version": "3.13.14",
               "x-stainless-async": "async:asyncio", "x-stainless-retry-count": "0",
               "x-stainless-read-timeout": "180"}

    def post(body: dict[str, Any]) -> str:
        return lives.post(url, wire.dumps(body), headers, retry=RETRY, timeout=180,
                          fail=lambda why: HostEnd(f"{why}: Code Puppy's run ends with the error"))

    class Live(Host):
        def __init__(self, rel: str, values: dict[str, str], task: str, depth: int, chain: list[str]) -> None:
            super().__init__(task, values)
            self.h = load(rel, values)
            self.depth, self.chain = depth, chain
            self.rules = Rules(self.h, notes, flatten_task=depth == 0)
            self.raw: dict[str, str] = {}
            self.last = ""

        def tokens(self, inp: dict[str, Any]) -> dict[str, Any]:
            return {"tokens": compaction.estimate(inp["system"], inp["tools"], inp["context"])}

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            reply = wire.parse_stream(post(wire.main_body(request, cfg, notes)))
            self.rules.note_reply(reply)
            self.last = reply.text
            return wire.to_fausth(reply)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "cp_task":
                return self.rules.on_task(input)
            if id == "cp_reply":
                return self.rules.on_reply(input)
            if id == "cp_args":
                return self.rules.on_args(input)
            if id == "cp_reject":
                return self.rules.on_reject(input)
            if id == "cp_compact":
                w, ctx = input["with"], input["context"]
                keep = compaction.tail_for(ctx, min(w["protected_tokens"], int(0.75 * w["window"])))
                prev = compaction.previous_summary(ctx, self.raw)
                body = wire.summary_body(cfg, compaction.summary_prompt(ctx[:len(ctx) - keep], notes, prev))
                summary = wire.parse_unstreamed(post(body)).strip()
                d = compaction.decision(ctx, keep, summary)
                self.raw[d["messages"][1]["text"]] = summary
                return {"ok": True, "result": d}
            if id == "invoke_agent" and not opt.no_tools:
                name = input.get("agent_name")
                if name in AGENTS and self.depth < DEPTH_LIMIT:
                    vals = {"AGENT_ID6": uuid.uuid4().hex[:6], "SUBAGENT_DEPTH": str(self.depth + 1),
                            "SUBAGENT_CHAIN": " -> ".join(["main agent", *self.chain, name]), "HOME": str(Path.home())}
                    child = Live(f"agents/{name}.yaml", vals, input.get("prompt", ""), self.depth + 1,
                                 [*self.chain, name])
                    run(child.h, child)
                    return {"ok": True, "result": tools.to_json({
                        "response": child.last, "agent_name": name,
                        "session_id": f"{name}-session-{secrets.token_hex(3)}",
                        "model_name": opt.model, "error": None})}
            text = "Tools are disabled in this smoke test." if opt.no_tools else tools.run_tool(id, input)
            return {"ok": True, "result": text}

    values = {"AGENT_ID6": uuid.uuid4().hex[:6], "PUPPY_RULES": prompt_values.puppy_rules(str(Path.home()), os.getcwd())}
    main = Live("harness.yaml", values, cli.task(opt.task), 0, [])
    return lives.finish(run(main.h, main), opt.log)


def main(argv: list[str]) -> int:
    def window_options(p: argparse.ArgumentParser) -> None:
        p.add_argument("--window", type=int)
        p.add_argument("--protected-tokens", type=int)
    return cli.main(argv, __doc__, replay, live, key_env="CODE_PUPPY_API_KEY", effort="high",
                    live_options=window_options, replay_options=window_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
