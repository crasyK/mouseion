#!/usr/bin/env python3
"""Bare runner for the Trae Agent e839e55 rebuild: harness.yaml on Fausth's Python engine, Trae's Responses wire as
the OpenAI SDK 1.86.0 writes it (wire.py), Trae's step rules in the hook bindings.

    run.py replay <recording.jsonl> [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of the original Trae Agent made by Mouseion's proxy (proxy/README.md: Trae's Responses
request in `req_text`, the proxy's Response object in `resp_text`). The copy gets Trae's recorded answers and the tool
results Trae sent, and two verdicts come out:
  - token-identical: every Responses request the copy sends equals Trae's, JSON-normalised, and the report says which
    are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), retries included, equals
    the recorded one. Trae sends nothing but Responses requests (no probe, no title, nothing after its last reply).
A recording ends where Trae's run did (`task_done`, arguments json.loads rejects, 200 steps, retries used up) or where
a timeout killed the trial; the copy is compared as far as it goes. Exit 0 when both verdicts hold.

live runs a task for real. The tools are stubs that refuse (tools.py): Mouseion's runners never execute model-chosen
commands. --no-tools answers every call with a fixed text (for smoke tests; not Trae's behaviour). Never run in
Mouseion's checks.

Ported from Trae Agent (MIT, Copyright 2025 ByteDance Ltd. and/or its affiliates).
"""
from __future__ import annotations

import argparse
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
MAX_RETRIES = 10           # Harbor's max_retries: Trae's retry_with makes 1 + 10 attempts per step
SDK_RETRIES = 2            # the OpenAI SDK's default max_retries inside each attempt
# The SDK's policy inside each attempt: a connection error, a timeout, 408, 409, 429 and >= 500, twice more
SDK_RETRY = lives.Retry(tries=1 + SDK_RETRIES, statuses=lives.OPENAI_SDK, wait=lambda n: min(8.0, 0.5 * 2 ** n))
TASK_RE = re.compile(r"\[Project root path\]:\n(?P<cwd>[^\n]*)\n\n\[Problem statement\]: We're currently solving the "
                     r"following issue within our repository\. Here's the issue text:\n(?P<task>.*)\n\Z", re.S)


def load(values: dict[str, str]) -> dict[str, Any]:
    return load_harness(HARNESS, values)


def sdk_retries(status: int | None) -> bool:
    return (status or 0) in SDK_RETRY.statuses


# ---------------------------------------------------------------- Trae's state per run

class RunState:
    """What Trae's agent and client keep that decides what the model sees next."""

    def __init__(self, model: str, h: dict[str, Any]) -> None:
        self.cfg = wire.WireConfig(model=model)
        self.notes = wire.Notes()
        self.last: wire.Reply | None = None
        self.declared = {wire.normalize_name(t): t for t in h["tools"]}
        self.pending: list[str] = []   # call ids of the current reply that reach a binding, in order
        self.end_why = ""

    def take(self, reply: wire.Reply) -> None:
        """A reply was handed to the engine: the calls that will reach a tool binding are those
        under a declared name (after normalisation) whose text reads as an object."""
        self.last = reply
        self.pending = []
        for it in reply.items:
            ok, args = wire.loads_args(it["arguments"])
            if wire.normalize_name(it["name"]) in self.declared and ok and isinstance(args, dict) and wire._finite(args):
                self.pending.append(it["call_id"])

    def next_call(self) -> str:
        if not self.pending:
            raise InfraFailure("a tool binding was called with no pending call")
        return self.pending.pop(0)

    def task_hook(self, inp: dict[str, Any]) -> dict[str, Any]:
        """trae_task (user_prompt): Trae's user message, the template with the task."""
        text = inp["with"]["template"].replace("{{task}}", inp["message"])
        return decision("replace", text=text)

    def reply_hook(self, inp: dict[str, Any]) -> dict[str, Any]:
        """trae_reply (post_response): Trae's step rules, in its order (openai_client.py chat parses every call's
        arguments first; then base_agent.py _run_llm_step: task_done, the calls, or the nudge)."""
        reply, w = inp["reply"], inp["with"]
        if "failure" in reply or self.last is None:
            return ALLOW
        r = self.last
        bad = wire.unparseable(r)
        if bad:
            self.end_why = f"the arguments of {bad[0]} don't parse (json.loads raises in the step; the run ends)"
            return decision("end", text=self.end_why)
        if not r.items:
            keep = r.content != ""
            if keep:
                self.notes.replies.append(r)
            return decision("retry", text=w["nudge"], wrap=False, keep_reply=keep)
        if any(it["name"] == w["finish_tool"] for it in r.items):
            self.end_why = f"the reply calls {w['finish_tool']}"
            return decision("end", text=self.end_why)
        self.notes.replies.append(r)
        return ALLOW


# ---------------------------------------------------------------- replay

class Session:
    def __init__(self, path: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/responses")
        if not self.chats:
            raise SystemExit("no Responses request in the recording")
        self.report = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; Responses requests: {len(self.chats)}")
        self.tally = compare.Tally("Trae", self.report.lines)
        self.k = 0
        self.retries = 0
        self.expected: list[tuple[str, str, str]] = []
        self.ended = ""
        self.trae_end = ""  # why Trae's own run ended where the recording does, when the copy can tell

    def exchange(self, mine: dict[str, Any]) -> tuple[dict[str, Any] | None, wire.Reply | None, list[str]]:
        """Send `mine`: the recorded entry that answered it, Trae's reading of it and the attempts before it (Fausth
        0.7.3 `attempts`), after the retries Trae makes. A failed answer (an HTTP error, no answer, a body the SDK
        can't read) is sent again unchanged: by the SDK up to twice for a connection error, 408, 409, 429 or 5xx, then
        by Trae's retry_with up to 10 more times, each with the SDK's retries again (request-assembly.md §4). When they
        are used up the step fails and the run ends."""
        text = wire.dumps(mine)
        sdk_n = trae_n = 0
        attempts: list[str] = []
        while True:
            if self.k >= len(self.chats):
                self.ended = f"the recording ends before the copy's request {self.k + 1}"
                raise HostEnd(self.ended)
            e = self.chats[self.k]
            self.k += 1
            self.expected.append(("POST", "/v1/responses", text))
            self.tally.compare(f"request {self.k} (seq {e['seq']})", mine, text, e["body"], e["req_text"])
            status = int(e.get("status") or 0)
            why = ""
            if status == 200 and not e.get("client_disconnected"):
                try:
                    return e, wire.parse_response(e.get("resp_text") or ""), attempts
                except wire.AnswerError as err:
                    why = f"the SDK can't read the answer ({err})"
            else:
                why = f"HTTP {status}" if status else f"no answer ({e.get('error') or 'the call was abandoned'})"
            attempts.append(f"seq {e['seq']}: {why}")
            if sdk_retries(status if not why.startswith("the SDK") else 400) and sdk_n < SDK_RETRIES:
                sdk_n += 1
                who = "the SDK"
            else:
                sdk_n = 0
                trae_n += 1
                who = "Trae's retry_with"
                if trae_n > MAX_RETRIES:
                    self.trae_end = f"{why}: Trae's retries are used up and the step fails"
                    self.report.add(f"  {self.trae_end}")
                    return e, None, attempts
            if self.k >= len(self.chats):
                self.report.add(f"  {why}: {who} would send the request again, but the recording ends")
                self.ended = "the recording ends during the retries"
                raise HostEnd(self.ended)
            if compare.normalise(self.chats[self.k]["body"]) != compare.normalise(mine):
                self.report.add(f"  {why}: {who} sends the same request again, but the next recorded one differs")
            else:
                self.report.add(f"  {why}: {who} sends the request again")
            self.retries += 1

    def result_for(self, call_id: str) -> str | None:
        """Trae's function_call_output for a call: in the first later request that shows it."""
        for e in self.chats[self.k:]:
            for it in e["body"].get("input", []):
                if it.get("type") == "function_call_output" and it.get("call_id") == call_id:
                    return it["output"]
        return None


class ReplayHost(Host):
    def __init__(self, s: Session, values: dict[str, str], model: str, task: str, h: dict[str, Any]) -> None:
        super().__init__(task, values)
        self.s = s
        self.st = RunState(model, h)

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        e, reply, attempts = self.s.exchange(wire.body(request, self.st.cfg, self.st.notes))
        tried = {"attempts": attempts} if attempts else {}
        if reply is None:
            self.st.last = None
            return {"text": "", "failure": self.s.trae_end, **tried}
        self.st.take(reply)
        recorded = {it["call_id"]: self.s.result_for(it["call_id"]) or "" for it in reply.items}
        return {**wire.to_fausth(reply, recorded), **tried}

    def _recorded(self) -> str:
        cid = self.st.next_call()
        text = self.s.result_for(cid)
        return text if text is not None else "(Trae sent no further request: this result is not in the recording)"

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "trae_task":
            return self.st.task_hook(input)
        if id == "trae_reply":
            return self.st.reply_hook(input)
        return {"ok": True, "result": self._recorded()}


def replay(path: str, opt: argparse.Namespace) -> int:
    s = Session(path)
    first = s.chats[0]["body"]
    items = first.get("input") or []
    m = TASK_RE.match(items[1]["content"]) if len(items) > 1 and items[1].get("role") == "user" else None
    if not m:
        raise SystemExit("the first request's second input item is not Trae's task message")
    values = {"CWD": m.group("cwd")}
    h = load(values)
    rep = s.report
    rep.add(f"model {first['model']}; host values from the recorded task message: CWD={values['CWD']!r}")
    host = ReplayHost(s, values, first["model"], m.group("task"), h)
    log = None
    try:
        log = run(h, host)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    t = s.tally
    complete = False
    if reason == "harness_end" and s.k >= len(s.chats):
        rep.add(f"the copy ends where Trae's run does: {host.st.end_why}")
        complete = True
    elif reason == "limit" and s.k >= len(s.chats):
        rep.add("the copy ends where Trae's run does: 200 steps (max_steps)")
        complete = True
    elif reason == "infra_failure" and s.trae_end and s.k >= len(s.chats):
        rep.add(f"the copy ends where Trae's run does: {s.trae_end}")
        complete = True
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {s.ended}")
    else:
        t.problem(f"run stopped ({reason}){': ' + s.ended if s.ended else ''}")
    if s.k < len(s.chats):
        t.problem(f"not replayed: {len(s.chats) - s.k} Responses request(s)")
    if s.retries:
        rep.add(f"{s.retries} request(s) sent again after a failed answer")
    return replays.finish(rep, t, complete, s.expected, s.lines, "Trae", opt, log)


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    values = {"CWD": os.path.abspath(".")}
    key = os.environ.get(opt.key_env, "")
    url = opt.base_url.rstrip("/") + "/responses"
    headers = {"Accept": "application/json", "Content-Type": "application/json",
               "User-Agent": "OpenAI/Python 1.86.0", "Authorization": f"Bearer {key}"}
    h = load(values)

    def post(body: dict[str, Any]) -> wire.Reply | None:
        """Trae's retry_with (1 + MAX_RETRIES attempts, 3-30 s apart), each with the SDK's own retries."""
        for attempt in range(MAX_RETRIES + 1):
            try:
                return wire.parse_response(lives.post(url, wire.dumps(body), headers, retry=SDK_RETRY))
            except (InfraFailure, wire.AnswerError):
                pass
            if attempt < MAX_RETRIES:
                time.sleep(random.randint(3, 30))
        return None

    class Live(Host):
        def __init__(self) -> None:
            super().__init__(cli.task(opt.task), values)
            self.st = RunState(opt.model.split("/", 1)[-1], h)

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            reply = post(wire.body(request, self.st.cfg, self.st.notes))
            if reply is None:
                self.st.last = None
                return {"text": "", "failure": "Trae's retries are used up"}
            self.st.take(reply)
            return wire.to_fausth(reply, {it["call_id"]: self._run(it["name"], None) for it in reply.items})

        def _run(self, tool: str, args: Any) -> str:
            if opt.no_tools:
                return "Tools are disabled in this smoke test."
            return tools.run_tool(tool, args)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "trae_task":
                return self.st.task_hook(input)
            if id == "trae_reply":
                return self.st.reply_hook(input)
            self.st.next_call()
            return {"ok": True, "result": self._run(id, input)}

    return lives.finish(run(h, Live()), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
