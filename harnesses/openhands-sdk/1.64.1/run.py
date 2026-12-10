#!/usr/bin/env python3
"""Bare runner for the OpenHands Software Agent SDK 1.64.1 rebuild (what Harbor 0.27.0's `openhands-sdk` adapter runs):
harness.yaml on Fausth's Python engine, the SDK's Chat Completions wire (wire.py), its tool-call pipeline and stuck
detector (tools.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE] [--grep rg|grep|python]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
                [--log FILE] [--no-tools]

replay checks a recording of the original made by Mouseion's proxy (proxy/README.md). The copy gets the SDK's
recorded answers and the tool results it sent, and two verdicts come out:
  - token-identical: every chat-completions request the copy sends equals the SDK's, JSON-normalised, and the report
    says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), retries included, equals the
    recorded one. The SDK sends nothing but chat completions under Harbor (research/openhands-versions/side-calls.md).
Host values come from the first recorded request: DATETIME from the system message's second part, CWD from the
file_editor description, the conversation id from `prompt_cache_key`. The report lists every place where the host's
record, not the engine's request, decided a token (`stand-ins`, NOTES.md gaps 1-5). A recording ends where the SDK's
run did (a `finish` call, a reply with text, a stuck verdict, an error it doesn't retry) or where a timeout killed the
trial; the copy is compared as far as it goes. Exit 0 when both verdicts hold.

live runs a task for real. The tools are stubs that refuse (tools.run_tool): Mouseion's runners never execute
model-chosen commands. --no-tools answers every call with a fixed text (for smoke tests; not the SDK's behaviour).
Never run in Mouseion's checks.

Ported from openhands-sdk 1.64.1 (MIT License, Copyright (c) 2026 OpenHands contributors).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, InfraFailure, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from fausth.schema import compile_schema  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
RETRY_STATUS = {429, 500, 502, 503, 504}  # LLM_RETRY_EXCEPTIONS (rate limit, server errors) + no answer
# num_retries 5, waits 8 × 2^n clamped to [8, 64] s
RETRY = lives.Retry(tries=6, statuses=frozenset({lives.NO_ANSWER} | RETRY_STATUS), wait=lambda n: min(64, max(8, 8 * 2 ** n)))
DATETIME = re.compile(r"<CURRENT_DATETIME>\nThe current date and time is: (.*)\n</CURRENT_DATETIME>\Z")
CWD = re.compile(r"Your current working directory is: (.*)\nWhen exploring project structure")


def load(values: dict[str, str]) -> dict[str, Any]:
    return load_harness(HARNESS, values)


# ---------------------------------------------------------------- the SDK's rules as the hooks' bindings

class Rules:
    """One conversation's SDK state: each call's outcome (tools.outcome), the stuck detector's events, the order in
    which the engine checks the reply's calls. `results` gives a call's result text (replay: the recording's)."""

    def __init__(self, h: dict[str, Any], notes: wire.Notes, grep_variant: str = "grep",
                 validator=tools.validate) -> None:
        self.notes, self.grep, self.validator = notes, grep_variant, validator
        self.schemas = {k: compile_schema(t.get("input", {})) for k, t in h["tools"].items()}
        self.detector = tools.StuckDetector()
        self.detector.add(tools.Event("system"))
        self.reply: wire.Reply | None = None
        self.resp = 0
        self.order: list[str] = []   # engine call ids of the reply, in order
        self.cur = ""                # the engine call id being checked or run
        self.recorded_error: dict[str, str] = {}  # replay: the SDK's error texts by provider id
        self.stuck = ""

    def task(self) -> None:
        self.detector.add(tools.Event("user"))

    # post_response: the SDK's outcome for each call, and the names they run under
    def on_reply(self, inp: dict[str, Any]) -> dict[str, Any]:
        reply = self.reply
        assert reply is not None
        self.resp += 1
        calls = inp["reply"]["tool_calls"]
        self.order = [c["call_id"] for c in calls]
        if not calls:
            self.detector.add(tools.Event("agent_msg", text=reply.content or ""))
            return ALLOW
        renamed = False
        listed = []
        for k, (c, pc) in enumerate(zip(calls, reply.calls)):
            raw = pc["arguments"] if isinstance(pc["arguments"], str) else ""
            o = tools.outcome(pc["name"], raw, self.grep, self.validator)
            rec = self.recorded_error.get(pc["id"])
            if o.status != "ok" and rec is not None:
                o.error = rec  # the SDK's own text (pydantic, Python's JSON reader) where the recording has it
                o.shown_args = tools._failed_shown(raw, rec)
            self.notes.outcomes[c["call_id"]] = o
            self.notes.provider_ids[c["call_id"]] = pc["id"]
            self.detector.add(tools.action_event(o, c["call_id"], self.resp, (reply.content or "") if k == 0 else ""))
            if o.status != "ok":
                self.detector.add(tools.Event("error", c["call_id"], self.resp, o.msg_name, text=o.error or "",
                                              vtypes=o.vtypes))
            renamed = renamed or o.run_name != c["tool"]
            listed.append({"call_id": c["call_id"], "tool": o.run_name})
        if not renamed:
            return ALLOW
        return decision("modify", calls=listed)

    def _next_checked(self, tool: str) -> str:
        """pre_check fires for each listed call whose tool the file declares, in order."""
        start = self.order.index(self.cur) + 1 if self.cur in self.order else 0
        for cid in self.order[start:]:
            if self.notes.outcomes[cid].run_name in self.schemas:
                if self.notes.outcomes[cid].run_name != tool:
                    raise InfraFailure(f"pre_check for {tool}, expected {self.notes.outcomes[cid].run_name}")
                return cid
        raise InfraFailure(f"no pending call of {tool}")

    # pre_check: the argument text the SDK shows (hook oh-args), then the SDK's verdict (hook oh-reject)
    def on_args(self, inp: dict[str, Any]) -> dict[str, Any]:
        tool = inp["call"]["tool"]
        self.cur = self._next_checked(tool)
        o = self.notes.outcomes[self.cur]
        if o.status != "ok":
            # the SDK shows its marker object for text that isn't JSON; a rejected call otherwise keeps the model's
            if o.shown_args != o.raw:
                return decision("modify", args=json.loads(o.shown_args), shown="modified", args_text=o.shown_args)
            return ALLOW
        return decision("modify", args=json.loads(o.shown_args), shown="modified", args_text=o.shown_args)

    def on_reject(self, inp: dict[str, Any]) -> dict[str, Any]:
        o = self.notes.outcomes[self.cur]
        if o.status != "ok":
            return decision("reject", text=o.error or "")
        return ALLOW

    def result(self, tool: str, text: str, parts: list[str]) -> None:
        self.notes.parts[self.cur] = parts
        self.detector.add(tools.Event("obs", self.cur, self.resp, tool, text=text))

    def repeated_result(self, cid: str) -> str | None:
        """The result of the latest earlier call that the detector takes as the same action as `cid`."""
        ev = self.detector.events
        me = next((e for e in reversed(ev) if e.kind == "action" and e.call_id == cid), None)
        if me is None:
            return None
        for e in reversed(ev):
            if e.kind == "action" and e.call_id != cid and e.tool == me.tool and e.key == me.key and e.valid:
                obs = next((o for o in ev if o.kind == "obs" and o.call_id == e.call_id), None)
                return obs.text if obs else None
        return None

    def take_call(self, tool: str) -> str:
        """The engine runs the checked call next (pre_check, then the binding)."""
        return self.cur

    def on_stop(self, inp: dict[str, Any]) -> dict[str, Any]:
        if inp["message"].strip():
            return ALLOW  # a reply with text: the conversation is finished
        self.detector.add(tools.Event("env_msg", text=inp["with"]["text"]))
        return decision("continue", text=inp["with"]["text"], wrap=False)

    def on_request(self, inp: dict[str, Any]) -> dict[str, Any]:
        nudge = self.detector.nudge()
        if nudge is None:
            return ALLOW
        self.detector.add(tools.Event("env_msg", text=nudge))
        return decision("add_context", text=nudge, wrap=False)

    def on_stuck(self, inp: dict[str, Any]) -> dict[str, Any]:
        """Before each request, after the nudge check: STUCK ends the conversation before the request (`end`)."""
        why = self.detector.is_stuck()
        if not why:
            return ALLOW
        self.stuck = why
        return decision("end", text=f"the SDK's stuck detector: {why}")

    def hook(self, id: str, inp: dict[str, Any]) -> dict[str, Any] | None:
        if id == "oh_calls":
            return self.on_reply(inp)
        if id == "oh_args":
            return self.on_args(inp)
        if id == "oh_reject":
            return self.on_reject(inp)
        if id == "oh_stuck_end":
            return self.on_stuck(inp)
        if id == "oh_no_content":
            return self.on_stop(inp)
        if id == "oh_stuck":
            return self.on_request(inp)
        return None


# ---------------------------------------------------------------- replay

def _texts(content: Any) -> list[str]:
    if isinstance(content, str):
        return [content] if content else []
    return [p.get("text", "") for p in content or [] if isinstance(p, dict) and p.get("type") == "text"]


class Replay(Host):
    """The host for a replay: the SDK's recorded answers and tool results, and the comparisons."""

    def __init__(self, path: str, grep_variant: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        first = self.chats[0]["body"]
        system = _texts(first["messages"][0]["content"])
        hit = DATETIME.match(system[1]) if len(system) > 1 else None
        fe = next((t["function"]["description"] for t in first.get("tools", []) if t["function"]["name"] == "file_editor"), "")
        cwd = CWD.search(fe)
        if not hit or not cwd:
            raise SystemExit("the first request has no date block or no working directory in file_editor's description")
        users = [m for m in first["messages"] if m["role"] == "user"]
        super().__init__("".join(_texts(users[0]["content"])), {"DATETIME": hit.group(1), "CWD": cwd.group(1)})
        self.h = load(self.values)
        self.cfg = wire.WireConfig(model=first["model"], cache_key=first.get("prompt_cache_key", ""),
                                   effort=first.get("reasoning_effort"),
                                   max_tokens=first.get("max_completion_tokens", 16384))
        self.notes = wire.Notes()
        self.rules = Rules(self.h, self.notes, grep_variant)
        self.rep = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: {len(self.chats)}")
        self.report = self.rep.lines
        self.tally = compare.Tally("sdk", self.report)
        self.k = 0
        self.retries = 0
        self.expected: list[tuple[str, str, str]] = []
        self.ended = ""
        self.inferred = ""
        self.sdk_end = ""
        # every tool message of the recording, by call id: the SDK's result texts and error texts
        self.tool_msgs: dict[str, dict[str, Any]] = {}
        for e in self.chats:
            for m in e["body"]["messages"]:
                if m.get("role") == "tool":
                    self.tool_msgs.setdefault(m["tool_call_id"], m)
        headers = {k.lower(): v for k, v in (self.chats[0].get("req_headers") or {}).items()}
        self.session_header = headers.get("x-litellm-session-id")

    def exchange(self, mine: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """The recorded answer to `mine` (None: the SDK's run ends with the error) and the requests the SDK sent
        again before it (Fausth 0.7.3 `attempts`)."""
        text = wire.dumps(mine)
        attempts: list[str] = []
        while True:
            if self.k >= len(self.chats):
                self.ended = f"the recording ends before the copy's request {self.k + 1}"
                raise HostEnd(self.ended)
            e = self.chats[self.k]
            self.k += 1
            self.expected.append(("POST", "/v1/chat/completions", text))
            self.tally.compare(f"request {self.k} (seq {e['seq']})", mine, text, e["body"], e["req_text"])
            sid = {k.lower(): v for k, v in (e.get("req_headers") or {}).items()}.get("x-litellm-session-id")
            if sid is not None and sid != self.cfg.cache_key:
                self.tally.problem(f"  x-litellm-session-id {sid!r} is not the prompt_cache_key")
            if recording.answered(e):
                return e, attempts
            status = int(e.get("status") or 0)
            why = f"HTTP {status}" if status else f"no answer ({e.get('error') or 'abandoned'})"
            if status and status not in RETRY_STATUS:
                self.report.append(f"  {why}: the SDK doesn't retry this; its run ends with the error")
                self.sdk_end = why
                return None, attempts
            if self.k >= len(self.chats):
                self.report.append(f"  {why}: the SDK would retry, but the recording ends")
                self.sdk_end = why
                return None, attempts
            self.retries += 1
            attempts.append(f"seq {e['seq']}: {why}")
            self.report.append(f"  {why}: the SDK sends the same request again (tenacity, up to 5 retries)")

    # -- the engine's host
    def user(self) -> str | None:
        t = super().user()
        if t is not None:
            self.rules.task()
        return t

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.inferred:
            self.ended = f"the recording ends; {self.inferred}, and no stuck verdict follows"
            raise HostEnd(self.ended)
        e, attempts = self.exchange(wire.main_body(request, self.cfg, self.notes))
        if e is None:
            raise HostEnd(f"the SDK's run ends: {self.sdk_end}")
        reply = wire.parse_reply(e["resp_text"])
        self.rules.reply = reply
        for c in reply.calls:
            m = self.tool_msgs.get(c["id"])
            if m is not None:
                text = "".join(_texts(m["content"]))
                self.rules.recorded_error[c["id"]] = text
        return {**wire.to_fausth(reply), **({"attempts": attempts} if attempts else {})}

    def call(self, id: str, input: Any) -> dict[str, Any]:
        answer = self.rules.hook(id, input)
        if answer is not None:
            return answer
        cid = self.rules.take_call(id)
        pid = self.notes.provider_ids[cid]
        m = self.tool_msgs.get(pid)
        if m is None:
            guess = self.rules.repeated_result(cid) if self.k >= len(self.chats) else None
            if id == "finish":
                parts = ["(finish: its result is never sent)"]
            elif guess is not None:
                # The run ended after this call without sending its result. The SDK's run may have ended at its stuck
                # check before the next request: the copy takes the result to repeat the one an identical earlier
                # call got, and ends as far as recorded unless that verdict follows.
                self.inferred = f"call {pid}'s result, not in the recording, taken to repeat the earlier identical call's"
                parts = [guess]
            else:
                self.ended = f"the recording has no result for call {pid} ({id}): the SDK's run ended after this reply"
                raise HostEnd(self.ended)
        else:
            parts = _texts(m["content"])
        text = "".join(parts)
        self.rules.result(id, text, parts)
        return {"ok": True, "result": text}


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path, opt.grep)
    rep, t = r.rep, r.tally
    rep.add(f"model {r.cfg.model}, reasoning_effort {r.cfg.effort or '(none)'}, max_completion_tokens "
            f"{r.cfg.max_tokens}; host values from the first request: DATETIME={r.values['DATETIME']}, "
            f"CWD={r.values['CWD']}")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    complete = False
    if reason == "harness_end":
        rep.add(f"the copy ends where the SDK's run does (harness_end): {end_text(log)}")
        complete = True
    elif reason == "stop":
        rep.add("the copy ends where the SDK's run does: a reply with text finishes the conversation")
        complete = True
    elif reason == "host_end" and r.sdk_end and r.k >= len(r.chats):
        rep.add(f"the copy ends where the SDK's run does (host_end): {r.sdk_end}")
        complete = True
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {r.ended}")
    elif reason == "limit":
        rep.add("the copy ends at the step limit (500 iterations), as the SDK's run does")
        complete = True
    else:
        t.problem(f"run stopped ({reason}){': ' + r.ended if r.ended else ''}")
    if r.k < len(r.chats):
        t.problem(f"not replayed: {len(r.chats) - r.k} chat request(s)")
    if r.retries:
        rep.add(f"{r.retries} request(s) sent again after a failed answer")
    if r.notes.stand_ins:
        seen: dict[str, int] = {}
        for x in r.notes.stand_ins:
            seen[x] = seen.get(x, 0) + 1
        rep.add(f"stand-ins (the host's record, not the engine's request, decided these): {len(seen)}")
        rep.add(*[f"  {x} ({n} request{'s' if n > 1 else ''})" for x, n in list(seen.items())[:30]])
    return replays.finish(rep, t, complete, r.expected, r.lines, "sdk", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    values = {"DATETIME": datetime.datetime.now().astimezone().replace(tzinfo=None).isoformat(timespec="minutes"),
              "CWD": os.getcwd()}
    h = load(values)
    cfg = wire.WireConfig(model=cli.model_id(opt.model), cache_key=str(uuid.uuid4()), effort=opt.effort or None)
    notes = wire.Notes()
    rules = Rules(h, notes)
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}", "User-Agent": "OpenAI/Python 2.54.0",
               "HTTP-Referer": "https://docs.all-hands.dev/", "X-Title": "OpenHands", "x-litellm-session-id": cfg.cache_key}

    class Live(Host):
        def user(self) -> str | None:
            t = super().user()
            if t is not None:
                rules.task()
            return t

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            body = wire.dumps(wire.main_body(request, cfg, notes))
            reply = wire.parse_reply(lives.post(url, body, headers, retry=RETRY, timeout=300,
                                                fail=lambda why: HostEnd(f"{why}: the SDK's run ends with the error")))
            rules.reply = reply
            return wire.to_fausth(reply)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            answer = rules.hook(id, input)
            if answer is not None:
                return answer
            rules.take_call(id)
            text = "Tools are disabled in this smoke test." if opt.no_tools else tools.run_tool(id, input)
            rules.result(id, text, [text])
            return {"ok": True, "result": text}

    return lives.finish(run(h, Live(cli.task(opt.task), values)), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, key_env="LLM_API_KEY", effort="",
                    replay_options=lambda p: p.add_argument(
                        "--grep", default="grep", choices=["rg", "grep", "python"],
                        help="what the container had for an unknown `grep` call's terminal fallback (default grep)"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
