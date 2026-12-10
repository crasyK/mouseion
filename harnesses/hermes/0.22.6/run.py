#!/usr/bin/env python3
"""Bare runner for the Hermes Agent 0.22.6 rebuild: harness.yaml (with title.yaml) on Fausth's Python engine,
Hermes's wire (wire.py), the host values Hermes puts in its prompt (loader.py), stub tools (tools.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--cwd DIR]
                [--effort none|minimal|low|medium|high|xhigh|max] [--log FILE] [--no-tools]

replay checks a recording of the original Hermes made by Mouseion's proxy (proxy/README.md). The copy gets Hermes's
recorded answers and the tool results Hermes sent, and two verdicts come out:
  - token-identical: every chat-completions request the copy sends (main loop and title) equals Hermes's,
    JSON-normalised, and the report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence, probes included (method, path after /r/<id>, body), equals
    the recorded one. The probes come from Hermes's model-metadata functions and caches replayed against the
    recorded times and answers (wire.ProbeProcess), at the call sites NOTES.md lists.
A recording that ends early (a timeout killed the trial) is compared as far as it goes. Exit 0 when both hold.

live runs a task for real. Never run it with tools on a machine you care about: the tools are stubs (tools.py)
today, but the binding is where real ones go, and then the model chooses the commands. --no-tools answers every
call with a fixed text (for smoke tests; not Hermes's behaviour).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from fausth.launch import harness_binding  # noqa: E402

import loader  # noqa: E402  (puts lib/py on the path)
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, run_end  # noqa: E402
import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
PRUNED = "(the result of a call that came without an id: Hermes drops it before the next request; never sent)"


# ---------------------------------------------------------------- what Hermes does to a reply before its tools run

class ReplyCheck:
    """agent/turn_tool_validation.py and run_agent._deduplicate_tool_calls, for one session.

    Unknown names are repaired when Hermes can repair them; three replies in a row with only unknown names end the
    run; invalid JSON arguments make Hermes send the same request again, twice, before it answers them; arguments
    cut off mid-stream end the run. The host rewrites the ids (spec §7 keeps what it is handed: gap 2) and works out
    the verdict when the reply arrives; the post_response hook `reply_check` hands it to the engine (`decision`):
    `modify` (names repaired, duplicates removed), `retry`, `end` (Fausth 0.7 §5.4). The results Hermes's validation
    writes (unknown names, invalid JSON, the "Skipped" notes) are marked for the wire's key order.

    A call that came without an id (its opening delta never reached Hermes's accumulator, `wire.parse_stream`,
    gap 12) also has no name, so it is an unknown name like any other: a reply with nothing else is a strike, and
    Hermes answers it with its blank-name rejection and makes the next request (`continue`), which the engine does
    for an unknown tool too. The host hands it to the engine under the id Hermes's assistant row gives it and marks
    it pruned: Hermes takes it out of that row and drops its result before the next request (`wire.main_body`).
    """

    def __init__(self, valid: set[str]) -> None:
        self.valid, self.notes = valid, wire.Notes()
        self.strikes = self.json_retries = 0
        self.last: tuple[str, dict[str, str], str, wire.Answer] | None = None  # the verdict on the reply just handed over
        self.skipped: dict[str, str] = {}  # call id -> the text Hermes answers instead of running it
        self.taken: set[str] = set()  # call ids already in the session's history (turn_tool_validation's `taken`)
        self.given: set[str] = set()  # every call id handed to the engine (it replaces a repeated one, spec §7)

    def decision(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The binding of `hermes_reply_check`: the verdict on this reply as a post_response decision. Calls are named
        by the ids the engine logged (the hook input's reply, in the reply's order)."""
        verdict, names, why, a = self.last
        if verdict == "end":
            return decision("end", text=why)
        if verdict == "resend":
            return decision("retry")
        logged = [c["call_id"] for c in inp["reply"]["tool_calls"]]
        calls = [{"call_id": cid, "tool": names.get(c["id"], c["name"])} for c, cid in zip(a.tool_calls, logged)
                 if c["id"] not in self.notes.dropped_ids]
        if calls == [{"call_id": cid, "tool": c["name"]} for c, cid in zip(a.tool_calls, logged)]:
            return ALLOW
        return decision("modify", calls=calls)

    def check(self, a: wire.Answer) -> tuple[str, dict[str, str], str]:
        verdict, names, why = self._check(a)
        self.last = (verdict, names, why, a)
        if verdict == "ok":
            # A pruned call leaves the history before the next reply is validated, so its id is never `taken`.
            self.taken.update(c["id"] for c in a.tool_calls if c["id"] and c["id"] not in self.notes.dropped_ids
                              and c["id"] not in self.notes.pruned_ids)
            self.given.update(c["id"] for c in a.tool_calls)
            pruned = [c for c in a.tool_calls if c["id"] in self.notes.pruned_ids]
            if pruned and not why:
                strike = f" (strike {self.strikes}/3)" if self.strikes else ""
                cause = (f"{a.unfed} tool-call delta(s) arrived with text Hermes's stream reader held back and were "
                         f"never fed" if a.unfed else "the stream gave none")
                why = (f"{len(pruned)} tool call(s) without an id ({cause}): Hermes treats a blank name as unknown"
                       f"{strike}, prunes the call from the reply and drops its result before the next request")
        return verdict, names, why

    def _check(self, a: wire.Answer) -> tuple[str, dict[str, str], str]:
        # turn_tool_validation: duplicate ids renamed, then provider-minted parallel ids rewritten, before anything
        # else reads them; the ids the engine logs and the model sees are these (gap 2). A blank id is left alone by
        # both (and keeps a batch from counting as all provider-minted).
        wire.uniquify_ids(a.tool_calls, self.taken)
        wire.normalize_provider_ids(a.tool_calls)
        # A call still without an id gets the one build_assistant_message gives it (deterministic_call_id over the
        # call as received; the value never reaches the wire), kept unique among the ids the engine was given.
        blank = [(i, c) for i, c in enumerate(a.tool_calls) if not (c["id"] or "").strip()]
        for i, c in blank:
            c["id"] = wire.deterministic_call_id(c["name"], c["arguments"], i)
        if blank:
            others = {c["id"] for c in a.tool_calls if all(c is not b for _, b in blank)}
            wire.uniquify_ids([c for _, c in blank], self.given | others)
            self.notes.pruned_ids.update(c["id"] for _, c in blank)
        names: dict[str, str] = {}
        for c in a.tool_calls:
            if c["name"] not in self.valid:
                repaired = wire.repair_tool_name(c["name"], self.valid)
                if repaired:
                    names[c["id"]] = repaired

        def name(c: dict[str, Any]) -> str:
            return names.get(c["id"], c["name"])

        invalid = [c for c in a.tool_calls if name(c) not in self.valid]
        mixed = bool(invalid) and any(name(c) in self.valid for c in a.tool_calls)
        if invalid and not mixed:
            self.strikes += 1
            if self.strikes >= 3:
                return "end", names, "a third reply in a row with only unknown tool names: Hermes stops (partial)"
            self.notes.validation_ids.update(c["id"] for c in a.tool_calls)
            return "ok", names, ""
        self.strikes = 0
        self.notes.validation_ids.update(c["id"] for c in invalid)
        bad = [c for c in a.tool_calls if c["arguments"].strip() and wire.json_error(c["arguments"]) is not None
               and not (mixed and name(c) not in self.valid)]
        if bad:
            bad_names = {c["name"] for c in bad}
            if any(wire.is_cut_off(c["arguments"]) for c in a.tool_calls if c["name"] in bad_names):
                return "end", names, "tool-call arguments cut off mid-stream: Hermes refuses to run them and stops (partial)"
            self.json_retries += 1
            if self.json_retries < 3:
                return "resend", names, f"invalid JSON arguments: Hermes sends the request again ({self.json_retries}/3)"
            self.json_retries = 0
            self.notes.validation_ids.update(c["id"] for c in a.tool_calls)
            for c in a.tool_calls:
                if c not in bad:
                    self.skipped[c["id"]] = "Skipped: other tool call in this response had invalid JSON."
            return "ok", names, ""
        self.json_retries = 0
        self.notes.dropped_ids |= wire.duplicate_ids(a)
        # turn_tool_round: checked again after duplicates are removed (a no-op unless filtering left an all-provider
        # batch).
        kept = [c for c in a.tool_calls if c["id"] not in self.notes.dropped_ids]
        before = [c["id"] for c in kept]
        wire.normalize_provider_ids(kept)
        for old_id, c in zip(before, kept):
            if old_id in names:
                names[c["id"]] = names.pop(old_id)
        return "ok", names, ""


# ---------------------------------------------------------------- compaction's trigger (gap 7)

def threshold_tokens(window: int, p: float = 0.50) -> int:
    """ContextCompressor._compute_threshold_tokens with Harbor's config (no max_tokens, no caps)."""
    if window < 512_000:
        p = max(p, 0.75)
    t = int(window * p)
    if t < 64_000:
        t = 64_000
        if t > int(window * 0.85):
            t = max(int(window * p), int(window * 0.85))
    if t >= window:
        t = min(int(window * 0.85), window - 1)
    return t


def rough_tokens(text: str) -> int:
    """model_metadata's rough estimate: ASCII (len + 3) // 4; CJK characters 1 each, the rest by UTF-8 bytes."""
    if text.isascii():
        return (len(text) + 3) // 4
    cjk = sum(1 for ch in text if "぀" <= ch <= "ヿ" or "㐀" <= ch <= "鿿" or "가" <= ch <= "힯")
    rest = "".join(ch for ch in text if not ("぀" <= ch <= "ヿ" or "㐀" <= ch <= "鿿" or "가" <= ch <= "힯"))
    return cjk + (len(rest.encode("utf-8")) + 3) // 4


class Compactor:
    """The binding of `hermes_compact`: Hermes's pre-request check. Below the trigger: allow. Above it Hermes would
    compact (keep the first messages, summarise the middle with its own request, restate the task after the tail),
    which neither spec 0.6 nor this runner rebuilds yet: the binding fails, the run ends, and the report says so."""

    def __init__(self, window: int) -> None:
        self.window, self.threshold = window, threshold_tokens(window)
        self.note = ""

    def handle(self, inp: dict[str, Any]) -> dict[str, Any]:
        context, usage = inp.get("context", []), inp.get("usage")
        if usage and isinstance(usage.get("prompt_tokens"), int):
            last = max((i for i, m in enumerate(context) if m["role"] == "assistant"), default=-1)
            pressure = usage["prompt_tokens"] + int(usage.get("completion_tokens") or 0)
            pressure += sum(rough_tokens(m.get("text", "")) for m in context[last + 1:])
        else:
            pressure = sum(rough_tokens(m.get("text", "")) for m in context)
        if pressure < self.threshold:
            return ALLOW
        self.note = (f"Hermes would compact before request {inp['step'] + 1}: about {pressure} tokens against its "
                     f"trigger {self.threshold} (window {self.window}); compaction is not rebuilt (NOTES.md, gap 7)")
        return {"ok": False, "error": self.note}


def title_input(inp: dict[str, Any]) -> str:
    """The title run's task: the opening user message from the hook's context (spec Appendix A.7)."""
    first = next((m["text"] for m in inp.get("context", []) if m["role"] == "user"), "")
    return wire.title_task(first, int(inp["with"].get("max_chars", 1000)))


# ---------------------------------------------------------------- replay

def _kind(body: dict[str, Any]) -> str:
    if "response_format" in body:
        return "title"
    msgs = body.get("messages") or []
    if "tools" not in body and len(msgs) == 1 and str(msgs[0].get("content", "")).startswith(
            "You are a summarization agent creating a context checkpoint."):
        return "summary"
    return "main"


def same_args(raw: str, args: Any) -> bool:
    """Hermes's reading of a call's argument text (wire.parse_json; blank or unreadable text is `{}`)."""
    return replays.same_arguments(raw, args, loads=wire.parse_json, empty={})


def calls() -> replays.Calls:
    """A reply's calls under the names Hermes runs them as, for their results."""
    return replays.Calls(name=lambda c: c["name"], arguments=lambda c: c["arguments"], same=same_args)


class Replay(Host):
    """The host for a replay: Hermes's recorded answers and tool results, and the comparisons."""

    def __init__(self, path: str, opt: argparse.Namespace) -> None:
        self.lines = recording.read_lines(path)
        self.chats: dict[str, list[dict[str, Any]]] = {"main": [], "title": [], "summary": []}
        for e in recording.requests(self.lines, suffix="/chat/completions"):
            self.chats[_kind(e["body"])].append(e)
        if not self.chats["main"]:
            raise SystemExit("no main-loop chat-completions request in the recording")
        first = self.chats["main"][0]["body"]
        self.system = first["messages"][0]["content"]
        self.cfg = wire.WireConfig(model=first["model"], effort=first.get("reasoning_effort", ""))
        super().__init__(next(m["content"] for m in first["messages"] if m["role"] == "user"),
                         loader.values_from_prompt(self.system))
        self.h = loader.load(HARNESS, self.values)
        self.check = ReplyCheck(set(self.h["tools"]))
        self.rep = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: "
                                  + ", ".join(f"{len(v)} {k}" for k, v in self.chats.items()))
        self.report = self.rep.lines
        self.tally = compare.Tally("Hermes", self.report)
        self.k = {"main": 0, "title": 0}
        self.pending = calls()  # this reply's calls, for their recorded results
        self.ended = ""  # why the copy stopped where the recording does
        self.title: str | None = None
        self.title_pricing = 0  # the title's pricing lookup is the copy's request number this (0: none)
        self.title_launched = False
        # the wire: the requests the copy sends, in order, with the times its caches see
        self.expected: list[wire.Request] = []
        self.t0 = float(self.lines[0]["ts"])
        self.sent: dict[tuple[str, str], int] = {}  # probes sent so far per (method, path): the n-th gets the n-th answer
        self.gateway = wire.ProbeProcess(self.cfg.model, self.answer_for, self._probe_sent)
        self.compactor: Compactor | None = None
        self.lookups: list[str] = []  # the context-length lookups before the first request, by call site
        self.vision_probes = opt.vision_probes

    def _probe_sent(self, r: wire.Request, now: float) -> None:
        self.expected.append(r)
        self.sent[r[:2]] = self.sent.get(r[:2], 0) + 1

    def answer_for(self, method: str, url_path: str) -> tuple[int, str]:
        """The recorded answer to the copy's n-th such probe: the same path is answered differently over a run (the
        warm-up's keyless waterfall gets 401s, later ones the endpoint's answers). A probe the recording doesn't hold
        (not sent, as the unrecorded vision waterfall) gets the first answer; one beyond the recording, the last."""
        matches = [e for e in self.lines if e.get("method") == method and recording.url_path(e) == url_path]
        if not matches:
            return 404, ""
        n = self.sent.get((method, url_path), 0)
        e = matches[min(max(n, 1), len(matches)) - 1]
        return int(e["status"]), e.get("resp_text") or ""

    # -- the start of the gateway process (side-calls.md §1; NOTES.md, "Probes")
    def start(self) -> None:
        # The vision auto-detect at warm-up runs the server-type waterfall first. In the first recording it reached
        # nobody (no request before the first /v1/models, a negative verdict cached for 300 s): its requests went
        # out without the key, which the recorder answers 401 without recording. --vision-probes recorded counts them.
        self.gateway.detect_server_type(self.t0, recorded=self.vision_probes == "recorded")
        # Context-length lookups before the first request: the warm-up's tool listing (the tool-search gate) and
        # context warm-up, then the session's tool listing (gateway log, first recording); then, only when the
        # opening message has an "@", the inbound prepare step's, which sizes `@` reference expansion before the
        # agent exists (gateway/session_context_refs.turn_references -> inbound_references ->
        # gateway/run_inbound._inbound_model_context_length); last the compressor's. The expansion itself only
        # appends, so the "@" is in the recorded message too; rec1: constraints-scheduling__3qXP6ek
        # ("alice@example.com", which agent/context_references.REFERENCE_PATTERN doesn't take as a reference).
        sites = ["warm-up tool listing", "context warm-up", "session tool listing"]
        sites += ["@ reference expansion"] * ("@" in (self.task or "")) + ["compressor"]
        windows = [self.gateway.context_length(self.t0) for _ in sites]
        self.lookups = sites
        self.compactor = Compactor(windows[-1])

    # -- chat exchanges
    def exchange(self, kind: str, mine: dict[str, Any]) -> dict[str, Any]:
        rec = self.chats[kind]
        i = self.k[kind]
        if i >= len(rec):
            self.ended = f"the recording ends before the copy's {kind} request {i + 1}"
            raise HostEnd(self.ended)
        e = rec[i]
        self.k[kind] += 1
        text = wire.dumps(mine)
        self.expected.append(("POST", "/v1/chat/completions", text))
        label = f"{kind} request {i + 1} (seq {e['seq']})"
        self.tally.compare(label, mine, text, e["body"], e["req_text"])
        if e.get("error") or e.get("client_disconnected") or int(e["status"]) != 200:
            self.ended = f"Hermes's {label} got no answer (status {e['status']}, {e.get('error') or 'disconnected'})"
            raise HostEnd(self.ended)
        return e

    # -- the engine's host
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        e = self.exchange("main", wire.main_body(request, self.cfg, self.check.notes))
        answer = wire.parse_stream(e["resp_text"])
        self.gateway.fetch_models(float(e["ts"]) + float(e.get("latency_s") or 0))  # pricing the reply
        verdict, names, why = self.check.check(answer)
        if why:
            self.report.append(f"  {why}")
        self.pending.reply(dict(c, name=names.get(c["id"], c["name"])) for c in answer.tool_calls)
        return wire.to_fausth(answer)  # the model's names; the post_response hook repairs them

    def recorded_result(self, tool: str, args: Any) -> str:
        c = self.pending.take(tool, args, where=lambda c: c["id"] not in self.check.notes.dropped_ids)
        if c["id"] in self.check.notes.pruned_ids:  # a named call without an id: Hermes runs it, the wire never shows it
            return PRUNED
        if c["id"] in self.check.skipped:
            return self.check.skipped[c["id"]]
        nxt = self.chats["main"][self.k["main"]]["body"] if self.k["main"] < len(self.chats["main"]) else None
        msg = next((m for m in (nxt or {}).get("messages", []) if m.get("role") == "tool" and m.get("tool_call_id") == c["id"]), None)
        if msg is None:
            self.ended = f"the recording has no result for {tool} call {c['id']}: Hermes's run ended before its next request"
            raise HostEnd(self.ended)
        return msg["content"]

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "hermes_compact":
            return self.compactor.handle(input)
        if id == "hermes_reply_check":
            return self.check.decision(input)
        if id == "make_title":
            return self.make_title(input)
        return {"ok": True, "result": self.recorded_result(id, input)}

    # -- the title run (spec §13.1)
    def make_title(self, inp: dict[str, Any]) -> dict[str, Any]:
        if self.title_launched:
            return ALLOW
        self.title_launched = True
        replay = self

        class TitleHost(Host):
            def model(self, request: dict[str, Any]) -> dict[str, Any]:
                e = replay.exchange("title", wire.title_body(request, replay.cfg.model))
                # Pricing the title's usage: one /models lookup by the title's auxiliary client, without the key
                # (401 from the recorder) and outside the gateway's memo. Seen 0.1 s after the title answer arrived
                # (log-summary-date-ranges__wuPuMu7); lost when the trial is torn down before the answer arrives.
                replay.expected.append(("GET", "/v1/models", ""))
                replay.title_pricing = len(replay.expected)
                return wire.to_fausth(wire.parse_plain(e["resp_text"]))

            def call(self, id: str, input: Any) -> dict[str, Any]:
                replay.title = _title_from(input.get("message", ""))
                return ALLOW

        binding = harness_binding(TitleHost(), title_input, answer=lambda log: ALLOW)
        try:
            return binding(inp)
        except InfraFailure:
            self.report.append(f"title: {self.ended or 'the title run failed'}")
            self.ended = ""
            raise

    def finish(self, reason: str) -> None:
        """After the run. The export process (`hermes sessions export`) sends nothing to the endpoint: rec1's ten
        recordings hold no request after the title's pricing lookup, though the export ran after Hermes exited."""


def _title_from(reply: str) -> str | None:
    try:
        v = json.loads(reply)
        return v.get("title") if isinstance(v, dict) else None
    except ValueError:
        return reply.strip() or None


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path, opt)
    rep = r.report
    rep.append(f"model {r.cfg.model}, reasoning_effort {r.cfg.effort or '(none)'}; host values from the recorded "
               f"prompt: cwd {r.values['CWD']}, host {r.values['HOST']}, coding posture {'on' if r.values['CODING'] else 'off'}")
    r.start()
    rep.append(f"window {r.compactor.window} (compaction trigger {r.compactor.threshold}); {len(r.lookups)} "
               f"context-length lookups before the first request ({', '.join(r.lookups)})")
    log = None
    t = r.tally
    rep = r.rep
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {e}"
    if r.compactor.note:
        rep.add(r.compactor.note)
    complete = reason == "stop"
    if reason == "host_end":
        rep.add(f"the copy ends where the recording does: {r.ended}")
    elif reason == "harness_end":  # Hermes stopped (partial): its reply check's `end`, where the recording ends too
        rep.add(f"the copy ends where the recording does (harness_end): {end_text(log)}")
    elif not complete:
        t.problem(f"run stopped ({reason}){': ' + r.ended if r.ended else ''}")
    r.finish(reason)
    left = {k: len(v) - r.k.get(k, 0) for k, v in r.chats.items() if len(v) - r.k.get(k, 0) > 0}
    if left:
        t.problem("not replayed: " + ", ".join(f"{n} {k} request(s)" for k, n in left.items()))
    if complete and r.title is not None:
        rep.add(f"title saved by the title run: {r.title!r}")
    rep.add(verdict.token(t.problems, complete, t.same_bytes, t.compared, what="chat requests"))

    # the wire: every request in order
    recorded = recording.sequence(r.lines)
    expected = r.expected
    first = next((i for i, (a, b) in enumerate(zip(expected, recorded)) if a != b), None)
    torn_down = (first is None and len(expected) == len(recorded) + 1 and r.title_pricing == len(expected)
                 and recorded and recording.url_path(r.lines[-1]).endswith("/chat/completions")
                 and not r.lines[-1].get("auth"))
    if torn_down:
        rep.add("the recording ends with the title answer: the trial was torn down before Hermes priced it (the "
                "copy's last request, a /models lookup, is not in the recording)")
        expected = expected[:-1]
        complete = False
    if first is None and len(expected) == len(recorded):
        rep.add(f"WIRE-IDENTICAL{'' if complete else ' AS FAR AS RECORDED'} ({len(recorded)} requests: "
                + ", ".join(f"{n} {k}" for k, n in _census(recorded).items()) + ")")
        wire_ok = True
    else:
        i = first if first is not None else min(len(expected), len(recorded))
        rep.add(f"NOT WIRE-IDENTICAL: first difference at request {i + 1} of {len(recorded)} recorded, "
                f"{len(expected)} from the copy")
        for j in range(max(0, i - 3), min(max(len(expected), len(recorded)), i + 4)):
            a = _show(expected[j]) if j < len(expected) else "-"
            b = _show(recorded[j]) if j < len(recorded) else "-"
            rep.add(f"  {'>' if j == i else ' '} {j + 1:3}  copy {a:<48} Hermes {b}")
        wire_ok = False
    cli.write_log(opt.log, log)
    return rep.finish(t.problems == 0 and wire_ok, opt.report)


def _show(req: wire.Request) -> str:
    m, p, body = req
    if p.endswith("/chat/completions"):
        return f"{m} {p} ({_kind(json.loads(body)) if body else '?'}, {len(body.encode())} bytes)"
    return f"{m} {p}{' ' + body if body else ''}"


def _census(reqs: list[wire.Request]) -> dict[str, int]:
    out: dict[str, int] = {}
    for m, p, body in reqs:
        key = f"{_kind(json.loads(body))} chat" if p.endswith("/chat/completions") and body else f"{m} {p}"
        out[key] = out.get(key, 0) + 1
    return out


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    cwd = os.path.abspath(opt.cwd or os.getcwd())
    cfg = wire.WireConfig(model=opt.model, effort=opt.effort)
    values = loader.live_values(cwd, opt.model)
    harness = loader.load(HARNESS, values)
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    # Hermes: api_max_retries 3, backoff from 2 s, on any failure
    retry = lives.Retry(tries=4, statuses=frozenset(range(0, 600)), wait=lambda n: 2 * 2 ** n)
    check = ReplyCheck(set(harness["tools"]))
    compactor = Compactor(wire.CATALOG.get("glm-5.3-flash", wire.DEFAULT_FALLBACK_CONTEXT)
                          if "glm-5.3-flash" in opt.model.lower() else wire.DEFAULT_FALLBACK_CONTEXT)
    state: dict[str, Any] = {"title": None, "titled": False}

    class Live(Host):
        pending = calls()

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            body = wire.dumps(wire.main_body(request, cfg, check.notes))
            answer = wire.parse_stream(lives.post(url, body, headers, retry=retry, timeout=900))
            verdict, names, why = check.check(answer)
            self.pending.reply(dict(c, name=names.get(c["id"], c["name"])) for c in answer.tool_calls)
            return wire.to_fausth(answer)

        def _run(self, tool: str, args: Any) -> str:
            if opt.no_tools:
                return "Tools are disabled in this smoke test."
            return tools.call(tool, args)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "hermes_compact":
                return compactor.handle(input)
            if id == "hermes_reply_check":
                return check.decision(input)
            if id == "make_title":
                if state["titled"]:
                    return ALLOW
                state["titled"] = True

                class TitleHost(Host):
                    @staticmethod
                    def model(request: dict[str, Any]) -> dict[str, Any]:
                        body = wire.dumps(wire.title_body(request, opt.model))
                        return wire.to_fausth(wire.parse_plain(lives.post(url, body, headers, timeout=120,
                                                                          retry=lives.Retry(statuses=()))))

                    @staticmethod
                    def call(id: str, input: Any) -> dict[str, Any]:
                        state["title"] = _title_from(input.get("message", ""))
                        return ALLOW

                return harness_binding(TitleHost(), title_input,
                                       answer=lambda log: {"ok": True, "result": {"decision": "allow"}})(input)
            try:  # the reply's first not yet answered call to `tool` with these arguments (duplicates: the first)
                self.pending.take(id, input, where=lambda c: c["id"] not in check.notes.dropped_ids)
            except InfraFailure:
                pass
            return {"ok": True, "result": self._run(id, input)}

    log = run(harness, Live(cli.task(opt.task)))
    cli.write_log(opt.log, log)
    last = next((e for e in reversed(log.entries) if e["type"] == "assistant"), None)
    sys.stdout.write((last["text"] if last else "") + "\n")
    if state["title"]:
        sys.stderr.write(f"title: {state['title']}\n")
    return 0


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, effort="medium", effort_choices=wire.REASONING_EFFORTS,
                    replay_options=lambda p: p.add_argument(
                        "--vision-probes", choices=("unrecorded", "recorded"), default="unrecorded",
                        help="whether the recorder saw the vision auto-detect's waterfall at warm-up (see NOTES.md)"),
                    live_options=lambda p: p.add_argument("--cwd"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
