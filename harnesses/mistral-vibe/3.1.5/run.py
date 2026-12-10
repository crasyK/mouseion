#!/usr/bin/env python3
"""Bare runner for the Mistral Vibe 3.1.5 rebuild: harness.yaml on Fausth's Python engine (0.7.2), Vibe's wire as
its app server sends it (wire.py), the prompt's host values (prompt_values.py), Vibe's compaction (compaction.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE] [--window N] [--auto-compact-threshold N]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
                [--cwd DIR] [--vibe-home DIR] [--log FILE] [--no-tools] [--window N] [--auto-compact-threshold N]

replay checks a recording of the original Vibe made by Mouseion's proxy (proxy/README.md). The copy gets Vibe's
recorded answers and the tool results it sent, and two verdicts come out:
  - token-identical: every chat-completions request the copy sends (agent requests, retries, compaction requests)
    equals Vibe's, JSON-normalised, and the report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body) equals the recorded one.
    Vibe sends nothing but chat completions in a headless run (side-calls.md).
A recording ends with Vibe's final answer (a reply without calls ends the headless run), or where a limit, an error
or Harbor's timeout ended it; the copy is compared as far as it goes. Exit 0 when both verdicts hold. --window
replays a recording made with another `max_context_length` (the static check's compaction scenarios);
--auto-compact-threshold is the model entry's `auto_compact_threshold` (both set the compaction hook's `when`).

live runs a task for real. Vibe's tools are the environment's: the runner refuses every call (tools.py), since
Mouseion's runners never execute model-chosen commands; --no-tools answers with a fixed text (smoke tests only).
Never run in Mouseion's checks.

Ported from Mistral Vibe 3.1.5 (Apache-2.0, Copyright 2025 Mistral AI); changes: rewritten as a Fausth host.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402

import compaction  # noqa: E402
import prompt_values  # noqa: E402
import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
ENVELOPE = '{"result":{"type":"error","error":{"name":"InvalidToolCall","message":"'
SCHEMA_PREFIX = ENVELOPE + "tool arguments do not satisfy the declared input schema: "
ENVELOPE_END = '"}}}'
# A tool result that went out only inside a compaction's reduced view (replay only; Replay._recorded_views).
UNRECORDED = "<result not in the recording: shown only reduced after a compaction>"


def load(values: dict[str, str], window: int | None = None, threshold: int | None = None) -> dict[str, Any]:
    """harness.yaml with the host's values. The compaction hook's trigger is the window less 60,000 tokens (the
    file's `when`) for a window of 110,000 to 316,000 tokens and no configured threshold; otherwise it is set at load
    to Vibe's threshold (completion_profile/bounds.py: the configured `auto_compact_threshold` within the window's
    bounds, else the default, which follows other rules outside that range)."""
    window = window or int(hook_with(load_harness(HARNESS, values), "compaction")["window"])
    when = None
    if threshold is not None or not 110_000 <= window <= 316_000:
        when = {"compaction": {"count": "tokens", "min": compaction.threshold(window, threshold)}}
    return load_harness(HARNESS, values, when=when)


def unescape(inside: str) -> str:
    """The text a recorded envelope holds JSON-escaped (the engine escapes it again: `{reasons:json}`)."""
    return json.loads(f'"{inside}"')


# ---------------------------------------------------------------- the handlers (shared by replay and live)

class OutputLimit:
    """The binding of `vibe_output_limit` (post_response `output-limit`): output_limit_recovery.rs."""

    def __init__(self) -> None:
        self.retries = 0          # this turn's (a headless run has one turn)
        self.reply: wire.Reply | None = None

    def handle(self, inp: dict[str, Any]) -> dict[str, Any]:
        w, r = inp["with"], self.reply
        if r is None or r.finish != "length":
            return ALLOW
        if self.retries >= int(w["max_retries"]):
            return decision("end", text="output limit: no retries left (Vibe exits 3)")
        self.retries += 1
        text = w["cut_off"]
        tokens = (r.usage or {}).get("completion_tokens")
        if isinstance(tokens, int) and tokens > 0:
            text += f" after {tokens} tokens"
        text += ". "
        if r.calls:
            text += w["after_tool_call"].replace("{tool}", r.calls[-1].name)
        elif r.text.strip():
            text += w["after_answer"]
        else:
            text += w["after_reasoning"]
        return decision("retry", text=text, wrap=False)


def is_summary_request(body: dict[str, Any]) -> bool:
    """A compaction request: the standalone summarizer has no tools; the in-context one ends with Vibe's
    compaction instruction (also its cut-off retry, which is standalone)."""
    if "tools" not in body:
        return True
    return any(m.get("role") == "user" and isinstance(m.get("content"), str)
               and m["content"].startswith(compaction.PROMPT[:60]) for m in body["messages"])


def compact(context_wire: list[dict[str, Any]], tools_wire: list[dict[str, Any]], cfg: wire.WireConfig,
            tracker: compaction.Tracker, send) -> list[dict[str, Any]]:
    """One compaction as the Core runs it (compaction.py `Compaction`): the summary requests in order through
    `send(body, label) -> wire.Reply`, then the rebuilt wire messages (system first)."""
    agent_body = wire.body(context_wire, tools_wire, cfg)
    c = compaction.Compaction(context_wire, tools_wire, tracker)
    while True:
        reply = send(c.request_body(agent_body), f"compaction, {c.phase}")
        reasoning = reply.reasoning or reply.other_reasoning
        if c.phase == "in_context" and compaction.reasoning_limit_exceeded(reasoning):
            done = c.finish(reply.text, None, "length")
        else:
            done = c.finish(None if reply.text == " " else reply.text,
                            [x.name for x in reply.calls] or None, reply.finish)
        if done is not None:
            return done.messages


def to_replace_context(rebuilt: list[dict[str, Any]], context_wire: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Vibe's rebuilt context (wire messages after the system prompt) as a `replace_context` `messages` list: a
    message equal to one of the context's (the in-flight call and its results) is kept by index; any other is new
    (Vibe's are user messages: the continuation prefix, earlier user messages, the summary, reduced items)."""
    out, used = [], set()
    for m in rebuilt:
        i = next((i for i, c in enumerate(context_wire) if c == m and i not in used and m["role"] != "user"), None)
        if i is not None:
            used.add(i)
            out.append({"keep": i})
        elif m["role"] in ("user", "assistant") and set(m) == {"role", "content"}:
            out.append({"role": m["role"], "text": m["content"]})
        else:
            raise InfraFailure(f"a rebuilt {m['role']} message that is neither kept nor new text")
    return out


# ---------------------------------------------------------------- replay

class Replay(Host):
    """The host for a replay: Vibe's recorded answers and tool results, and the comparisons."""

    def __init__(self, path: str, window: int | None, threshold: int | None = None) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        first = self.chats[0]["body"]
        super().__init__(first["messages"][1]["content"], prompt_values.from_prompt(first["messages"][0]["content"]))
        self.h = load(self.values, window, threshold)
        if first["messages"][0]["content"] != self.h["prompt"]:
            raise SystemExit("the recorded system prompt is not the harness's prompt with the recorded host values")
        self.cfg = wire.WireConfig(model=first["model"], temperature=first["temperature"],
                                   effort=first["reasoning_effort"])
        self.window = window or int(hook_with(self.h, "compaction")["window"])
        self.tracker = compaction.Tracker(self.window, threshold)
        self.read = 0             # compaction decisions read from the recording (`tokens`)
        self.notes = wire.Notes()
        self.limit = OutputLimit()
        self.rep = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: {len(self.chats)}",
                       f"model {self.cfg.model}, temperature {self.cfg.temperature}, reasoning_effort {self.cfg.effort}; "
                       f"host values: CWD {self.values['CWD']}, VIBE_HOME {self.values['VIBE_HOME']}, git "
                       f"{self.values['GIT_CONTEXT'].splitlines()[0]!r}, AGENTS.md "
                       f"{'user ' if self.values['USER_AGENTS_MD'] else ''}{'project' if self.values['PROJECT_AGENTS_MD'] else ''}"
                       f"{'none' if not self.values['AGENTS_MD'] else ''}")
        self.report = self.rep.lines
        self.tally = compare.Tally("Vibe", self.report)
        self.k = 0
        self.retries = self.compactions = 0
        self.expected: list[tuple[str, str, str]] = []
        self.pending = replays.Calls(name=lambda c: c.name, arguments=lambda c: c.arguments)
        self.ended = ""

    # -- one request: the copy's body against the next recorded one; failed answers are re-sent as Vibe does
    def exchange(self, mine: dict[str, Any], label: str = "agent") -> tuple[dict[str, Any], wire.Reply, list[str]]:
        """The recorded answer to `mine`, Vibe's reading of it, and the requests Vibe sent before it (Fausth 0.7.3
        `attempts`)."""
        text = wire.dumps(mine)
        attempts: list[str] = []
        while True:
            if self.k >= len(self.chats):
                self.ended = f"the recording ends before the copy's request {self.k + 1} ({label})"
                raise HostEnd(self.ended)
            e = self.chats[self.k]
            self.k += 1
            self.expected.append(("POST", "/v1/chat/completions", text))
            self.tally.compare(f"request {self.k} (seq {e['seq']}, {label})", mine, text, e["body"], e["req_text"])
            why = None if recording.answered(e) else f"status {e.get('status')}, {e.get('error') or 'no answer'}"
            reply = wire.parse_stream(e.get("resp_text") or "", self.cfg.reasoning_field) if why is None else None
            if reply is not None:
                why = wire.retryable(reply)
            if why is None:
                return e, reply, attempts
            self.retries += 1
            attempts.append(f"seq {e['seq']}: {why}")
            self.report.append(f"  {why}: Vibe sends the same request again (or gives up where the recording ends)")

    # -- recorded tool results
    def recorded_tool_message(self, call_id: str) -> str | None:
        for e in self.chats[self.k:]:
            if is_summary_request(e["body"]):
                continue
            for m in e["body"]["messages"]:
                if m.get("role") == "tool" and m.get("tool_call_id") == call_id:
                    return m["content"]
        return None

    # -- the engine's host
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        body = wire.main_body(request, self.cfg, self.notes)
        e, reply, attempts = self.exchange(body)
        u = reply.usage or {}
        self.tracker.sent(body, u.get("prompt_tokens"), u.get("completion_tokens"), u.get("total_tokens"))
        self.limit.reply = reply
        self.pending.reply(reply.calls)
        errors: dict[str, str] = {}
        for c in reply.calls:
            content = self.recorded_tool_message(c.id)
            if content and content.startswith(ENVELOPE) and content.endswith(ENVELOPE_END):
                errors[c.id] = unescape(content[len(ENVELOPE):-len(ENVELOPE_END)])
        out = wire.to_fausth(reply, errors)
        self.notes.keep(reply, out.get("reasoning"))
        return {**out, **({"attempts": attempts} if attempts else {})}

    def reasons(self, tool: str, args: Any) -> str:
        c = self.pending.take(tool, args)  # its result never reaches a binding: the engine logs the reasons
        content = self.recorded_tool_message(c.id)
        if content is None:
            self.ended = f"the recording has no result for call {c.id}: Vibe's run ended after this reply"
            raise HostEnd(self.ended)
        if content.startswith(SCHEMA_PREFIX) and content.endswith(ENVELOPE_END):
            return unescape(content[len(SCHEMA_PREFIX):-len(ENVELOPE_END)])
        self.tally.problem(f"  call {c.id} ({tool}): Fausth's schema check rejects arguments Vibe accepted "
                           f"(Vibe's result: {content[:100]!r})")
        return wire.schema_reasons(self.h["tools"][tool]["input"], args)

    def tool_result(self, tool: str, args: Any) -> str:
        c = self.pending.take(tool, args)
        content = self.recorded_tool_message(c.id)
        if content is None:
            if self.k < len(self.chats) and is_summary_request(self.chats[self.k]["body"]):
                # The reduced path: only a shortened rendering of this result went out after the summary; the
                # compaction binding writes what Vibe wrote from the recording (compaction.py).
                return UNRECORDED
            self.ended = f"the recording has no result for call {c.id}: Vibe's run ended after this reply"
            raise HostEnd(self.ended)
        return content

    def tokens(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The host's count for the hook `compaction` (Fausth 0.7.4 §5.5): Vibe's corrected estimate of the next
        request, as ported (count source C). Only a context holding a result the recording has only in a reduced
        view (UNRECORDED) can't be counted: there the decision is read from the recording (the next request is a
        summary request, §14) and the report counts it."""
        context_wire = wire.wire_messages({"system": inp["system"], "messages": inp["context"]}, self.notes)
        next_body = wire.body(context_wire, wire.tools_of({"tools": inp["tools"]}), self.cfg)
        ported = self.tracker.corrected_tokens(next_body)
        if not any(m.get("role") == "tool" and m.get("content") == UNRECORDED for m in context_wire):
            return {"tokens": ported, "window": self.window}
        recorded = self.k < len(self.chats) and is_summary_request(self.chats[self.k]["body"])
        threshold = self.tracker.threshold
        self.read += 1
        self.report.append(f"  compaction trigger: read from the recording (Vibe {'compacted' if recorded else 'did not'}; "
                           f"a result in the context is recorded only reduced; the port's count without it: {ported:,})")
        return {"tokens": max(ported, threshold) if recorded else min(ported, threshold - 1), "window": self.window}

    def compact(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The binding of `vibe_compact` (the hook's `when` holds): compacts where Vibe did."""
        context_wire = wire.wire_messages({"system": inp["system"], "messages": inp["context"]}, self.notes)
        tools_wire = wire.tools_of({"tools": inp["tools"]})
        self.compactions += 1
        try:
            rebuilt = compact(context_wire, tools_wire, self.cfg, self.tracker,
                              send=lambda b, label: self.exchange(b, label)[1])  # summary re-sends: not logged
        except compaction.CompactionFailed as e:
            self.ended = f"the compaction failed ({e}): Vibe's turn ends with an error"
            raise HostEnd(self.ended) from None
        if any(m.get("role") == "tool" and m.get("content") == UNRECORDED for m in context_wire):
            rebuilt = self._recorded_views(rebuilt)
        messages = to_replace_context(rebuilt[1:], context_wire[1:])
        self.report.append(f"  compaction {self.compactions}: the context becomes {len(messages)} message(s) "
                           f"({sum('keep' in m for m in messages)} kept)")
        return decision("replace_context", messages=messages)

    def _recorded_views(self, rebuilt: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A result that went out only in a reduced view after the summary isn't in the recording, so neither its
        view nor the sizes that chose it can be computed: the rebuilt context is taken from the first agent
        request after the compaction, which is exactly that context (reported)."""
        after = self._recorded_after_compaction()
        if after is None:
            return rebuilt
        self.report.append("  a result the recording holds only reduced: the rebuilt context is taken from the "
                           "recording, not computed")
        return after["messages"]

    def _recorded_after_compaction(self) -> dict[str, Any] | None:
        """The first agent request after the summary requests (the reduced path's texts come from it)."""
        for e in self.chats[self.k:]:
            if not is_summary_request(e["body"]):
                return e["body"]
        return None

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "vibe_output_limit":
            answer = self.limit.handle(input)
            d = answer["result"]["decision"]
            if d != "allow":
                self.report.append(f"  output limit: the reply is discarded ({d})")
            return answer
        if id == "vibe_compact":
            return self.compact(input)
        return {"ok": True, "result": self.tool_result(id, input)}


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path, opt.window, opt.auto_compact_threshold)
    rep, t = r.rep, r.tally
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    complete = False
    if reason == "stop":
        rep.add("the copy ends where Vibe's run does: a reply without tool calls ends the headless run")
        complete = True
    elif reason == "harness_end":
        rep.add("the copy ends where Vibe's run does (harness_end): no output-limit retries left")
        complete = True
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {r.ended}")
    else:
        t.problem(f"run stopped ({reason}){': ' + r.ended if r.ended else ''}")
    if r.k < len(r.chats):
        t.problem(f"not replayed: {len(r.chats) - r.k} chat request(s)")
    if r.retries:
        rep.add(f"{r.retries} request(s) re-sent after a failed or unusable answer")
    if r.compactions:
        rep.add(f"{r.compactions} compaction(s), trigger {r.tracker.threshold:,} tokens"
                + (f"; {r.read} decision(s) read from the recording" if r.read else ""))
    return replays.finish(rep, t, complete, r.expected, r.lines, "Vibe", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    cwd = os.path.abspath(opt.cwd)
    vibe_home = os.path.abspath(opt.vibe_home or os.environ.get("VIBE_HOME") or os.path.expanduser("~/.vibe"))
    values = prompt_values.live_values(cwd, vibe_home)
    h = load(values, opt.window, opt.auto_compact_threshold)
    cfg = wire.WireConfig(model=cli.model_id(opt.model), effort=opt.effort)
    notes = wire.Notes()
    limit = OutputLimit()
    window = opt.window or int(hook_with(h, "compaction")["window"])
    tracker = compaction.Tracker(window, opt.auto_compact_threshold)
    key = os.environ.get(opt.key_env, "")
    url = opt.base_url.rstrip("/") + "/chat/completions"
    affinity = str(uuid.uuid4())

    def post(b: dict[str, Any]) -> wire.Reply:
        data = wire.dumps(b).encode("utf-8")
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                   "user-agent": "Mistral-Vibe/3.1.5", "x-affinity": affinity}
        empty = nameless = 0
        started = time.monotonic()
        attempt = 0
        while True:
            attempt += 1
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=720) as res:
                    reply = wire.parse_stream(res.read().decode("utf-8"), cfg.reasoning_field)
                why = wire.retryable(reply)
                if why is None:
                    return reply
                empty += why == "empty reply"
                nameless += why != "empty reply"
                if empty > 2 or nameless > 1:
                    raise InfraFailure(f"{cfg.model}: {why}")
            except (urllib.error.URLError, TimeoutError) as e:
                status = getattr(e, "code", None)
                if status is not None and status < 500 and status != 429:
                    raise InfraFailure(f"{cfg.model}: HTTP {status}") from None
            wait = min(0.5 * 1.5 ** (attempt - 1), 30.0)  # adapters/_retry.py, jitter left out
            if time.monotonic() - started + wait > 300:
                raise InfraFailure(f"{cfg.model}: retry budget spent")
            time.sleep(wait)

    class Live(Host):
        def tokens(self, inp: dict[str, Any]) -> dict[str, Any]:
            context_wire = wire.wire_messages({"system": inp["system"], "messages": inp["context"]}, notes)
            body = wire.body(context_wire, wire.tools_of({"tools": inp["tools"]}), cfg)
            return {"tokens": tracker.corrected_tokens(body), "window": window}

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            b = wire.main_body(request, cfg, notes)
            reply = post(b)
            u = reply.usage or {}
            tracker.sent(b, u.get("prompt_tokens"), u.get("completion_tokens"), u.get("total_tokens"))
            limit.reply = reply
            out = wire.to_fausth(reply, {})
            notes.keep(reply, out.get("reasoning"))
            return out

        def reasons(self, tool: str, args: Any) -> str:
            return wire.schema_reasons(h["tools"][tool]["input"], args)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "vibe_output_limit":
                return limit.handle(input)
            if id == "vibe_compact":
                context_wire = wire.wire_messages({"system": input["system"], "messages": input["context"]}, notes)
                tools_wire = wire.tools_of({"tools": input["tools"]})  # the hook's `when` holds
                rebuilt = compact(context_wire, tools_wire, cfg, tracker, send=lambda b, label: post(b))
                return decision("replace_context", messages=to_replace_context(rebuilt[1:], context_wire[1:]))
            return {"ok": True, "result": tools.run(id, input, opt.no_tools)}

    return lives.finish(run(h, Live(cli.task(opt.task), values)), opt.log)


def main(argv: list[str]) -> int:
    def window_options(p: argparse.ArgumentParser) -> None:
        p.add_argument("--window", type=int)
        p.add_argument("--auto-compact-threshold", type=int)

    def live_options(p: argparse.ArgumentParser) -> None:
        p.add_argument("--cwd", default=".")
        p.add_argument("--vibe-home")
        window_options(p)
    return cli.main(argv, __doc__, replay, live, effort="high", live_options=live_options,
                    replay_options=window_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
