#!/usr/bin/env python3
"""Bare runner for the mini-swe-agent 2.4.6 rebuild: harness.yaml on Fausth's Python engine, mini-swe-agent's wire as
LiteLLM sends it (wire.py), its bash tool and templates (tools.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
                [--log FILE] [--no-tools]

replay checks a recording of the original mini-swe-agent made by Mouseion's proxy (proxy/README.md). The copy gets
mini-swe-agent's recorded answers and the tool results it sent, and two verdicts come out:
  - token-identical: every chat-completions request the copy sends equals mini-swe-agent's, JSON-normalised, and
    the report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), retries included, equals
    the recorded one. mini-swe-agent sends nothing but chat completions.
A recording ends with the reply whose command submitted (its output never goes back to the model), or where a
timeout killed the trial; the copy is compared as far as it goes. Exit 0 when both verdicts hold.

live runs a task for real. The bash tool is a stub that refuses (tools.py): Mouseion's runners never execute
model-chosen commands. --no-tools answers every call with a fixed text (for smoke tests; not mini-swe-agent's
behaviour). Never run in Mouseion's checks.

Ported from mini-swe-agent 2.4.6 (MIT, Copyright (c) 2025 Kilian A. Lieret and Carlos E. Jimenez).
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from mouseion_lib import chat, cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, hook_with, run_end  # noqa: E402,F401
from mouseion_lib.harness import load as load_harness  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
SYSINFO = re.compile(r"<system_information>\n(.*)\n</system_information>")


def load() -> dict[str, Any]:
    return load_harness(HARNESS)


# ---------------------------------------------------------------- what the host does for the file (gaps 2-4)

def instance_message(template: str, task: str, uname: dict[str, str]) -> str:
    """Gap 2: the user's message, mini's instance_template rendered as DefaultAgent.run does. The template uses only
    `task` and uname's fields; mini also passes its configs, os.environ and counters, none of which it reads."""
    return tools.render(template, task=task, **uname)


def instance_hook(inp: dict[str, Any], uname: dict[str, str]) -> dict[str, Any]:
    """The binding of `mini_instance` (the user_prompt hook `instance`): `replace` with the rendered message."""
    return decision("replace", text=instance_message(inp["with"]["instance_template"], inp["message"], uname))


def uname_from(message: str) -> dict[str, str]:
    """platform.uname()'s fields as the recorded message shows them: `{{system}} {{release}} {{version}}
    {{machine}}` (system and release have no spaces on Linux; version does)."""
    hit = SYSINFO.search(message)
    if not hit:
        raise SystemExit("no <system_information> in the recorded first message")
    system, release, rest = hit.group(1).split(" ", 2)
    version, machine = rest.rsplit(" ", 1)
    return {"system": system, "release": release, "version": version, "machine": machine}


def task_from(h: dict[str, Any], message: str, uname: dict[str, str]) -> str:
    """The task inside the recorded first message: the template rendered around a sentinel gives the text before
    and after it."""
    sentinel = "\x00TASK\x00"
    before, after = instance_message(hook_with(h, "instance")["instance_template"], sentinel, uname).split(sentinel)
    if not (message.startswith(before) and message.endswith(after)):
        raise SystemExit("the recorded first message is not mini's instance_template")
    return message[len(before):len(message) - len(after)]


class FormatCheck:
    """Gap 3: the binding of `mini_format_error`, the post_response hook `format_error`: mini's FormatError path
    (parse_toolcall_actions, DefaultAgent.run). A reply that isn't a valid set of bash calls is answered with `retry`:
    the engine drops it and adds format_error_template with the error as a user message of its own (`wrap: false`),
    then asks again; the `max_consecutive`-th in a row is answered with `end` (RepeatedFormatError, after that
    reply, no further request). The check reads the reply as LiteLLM parsed it (`reply`, the host's), the template,
    the limit and the finish reason from the hook input."""

    def __init__(self, notes: wire.Notes) -> None:
        self.notes, self.consecutive = notes, 0
        self.reply: wire.Reply | None = None  # the reply the engine was just handed
        self.limit = 0
        self.last = ""  # the first line of the last format error, for the report

    def handle(self, inp: dict[str, Any]) -> dict[str, Any]:
        w, reply = inp["with"], self.reply
        self.limit = int(w["max_consecutive"])
        err = wire.format_error(reply)
        if err is None:
            self.consecutive = 0
            self.notes.sent.append(reply.sent)
            return ALLOW
        error, has_calls = err
        text = tools.render(w["format_error_template"], error=error, actions=[], has_tool_calls=has_calls,
                            finish_reason=inp["reply"].get("finish", reply.finish_reason))
        self.consecutive += 1
        self.last = text.split("\n")[0]
        if 0 < self.limit <= self.consecutive:
            return decision("end", text="RepeatedFormatError: a third format error in a row")
        return decision("retry", text=text, wrap=False)


# ---------------------------------------------------------------- replay

class Replay(Host):
    """The host for a replay: mini's recorded answers and tool results, and the comparisons."""

    def __init__(self, path: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        first = self.chats[0]["body"]
        self.h = load()
        if first["messages"][0] != {"role": "system", "content": self.h["prompt"]}:
            raise SystemExit("the recorded system message is not the harness's prompt")
        recorded_user = first["messages"][1]["content"]
        self.uname = uname_from(recorded_user)
        super().__init__(task_from(self.h, recorded_user, self.uname))  # the user_prompt hook `instance` makes mini's message of it
        self.cfg = wire.WireConfig(model=first["model"], effort=first.get("reasoning_effort", ""))
        self.notes = wire.Notes()
        self.check = FormatCheck(self.notes)
        self.report = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: {len(self.chats)}")
        self.tally = compare.Tally("mini")
        # The OpenAI SDK re-sends a failed request twice, then mini's tenacity loop (10 attempts, 4-60 s apart) calls
        # LiteLLM again: every attempt is the same body (an `attempt` in the log, Fausth 0.7.3).
        self.stream = replays.Stream(self.chats, self.tally, resend_note="mini sends the same request again")
        self.pending = replays.Calls()   # the reply's calls, for their recorded results
        self.ended = ""
        self.submit_note = ""

    # -- the engine's host
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        body = wire.main_body(request, self.cfg, self.notes)
        e, attempts = self.stream.send(body, wire.dumps(body))
        reply = wire.parse_reply(e["resp_text"])
        self.check.reply = reply
        self.pending.reply(reply.sent.get("tool_calls") or [])
        return {**wire.to_fausth(reply), **({"attempts": attempts} if attempts else {})}

    def format_check(self, inp: dict[str, Any]) -> dict[str, Any]:
        answer = self.check.handle(inp)
        decision = answer["result"]["decision"]
        if decision != "allow":
            self.tally.lines.append(f"  format error {self.check.consecutive}/{self.check.limit}: the reply is dropped"
                               + (", mini answers with a user message" if decision == "retry" else ", mini ends the run")
                               + f" ({self.check.last[:80]}...)")
        return answer

    def recorded_result(self, tool: str, args: Any) -> str:
        c = self.pending.take(tool, args)
        content = chat.tool_result(self.stream.next_body(), c["id"])
        if content is None:
            command = args.get("command") if isinstance(args, dict) else None
            if command is not None and command.strip() == "echo " + tools.SUBMIT_LINE:
                # The submit command's output never goes back to the model, so the recording doesn't hold it; echo's
                # output is known. The post_tool hook `submitted` then ends the run (never sent).
                self.submit_note = "the last reply's call is the submit command"
                return tools.observation({"output": tools.SUBMIT_LINE + "\n", "returncode": 0, "exception_info": ""})
            self.ended = (f"the recording has no result for call {c['id']} ({command!r}): mini's run ended after "
                          "this reply")
            raise HostEnd(self.ended)
        return content

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "mini_instance":
            return instance_hook(input, self.uname)
        if id == "mini_format_error":
            return self.format_check(input)
        if id == "mini_submit":
            return submit_hook(input)
        return {"ok": True, "result": self.recorded_result(id, input)}


def submit_hook(inp: dict[str, Any]) -> dict[str, Any]:
    """Gap 4: LocalEnvironment._check_finished on the call's output: `end` (Submitted) when it submitted."""
    result = (inp.get("result") or {}).get("result")
    out = tools.output_from_observation(result) if isinstance(result, str) else None
    if out is not None and tools.submitted(out) is not None:
        return decision("end", text="Submitted: the command's output starts with the submit line")
    return ALLOW


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path)
    rep, t = r.report, r.tally
    rep.add(f"model {r.cfg.model}, reasoning_effort {r.cfg.effort or '(none)'}; host values from the recorded "
            f"message: {' '.join(r.uname.values())}")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    rep.add(*t.lines)
    ended = r.ended or r.stream.ended
    submit = f" ({r.submit_note})" if r.submit_note else ""
    complete = reason == "harness_end"
    if complete:
        # The harness ended the run (Fausth 0.7): the submit hook, or the third format error in a row.
        rep.add(f"the copy ends where mini's run does (harness_end): {end_text(log)}{submit}")
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {ended}{submit}")
    else:
        t.problem(f"run stopped ({reason}){': ' + ended if ended else ''}")
        rep.add(t.lines[-1])
    if r.stream.left():
        t.problem(f"not replayed: {r.stream.left()} chat request(s)")
        rep.add(t.lines[-1])
    if r.stream.resent:
        rep.add(f"{r.stream.resent} request(s) re-sent after a failed answer")
    return replays.finish(rep, t, complete, r.stream.expected, r.lines, "mini", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    h = load()
    u = platform.uname()
    uname = {"system": u.system, "release": u.release, "version": u.version, "machine": u.machine}
    cfg = wire.WireConfig(model=cli.model_id(opt.model), effort=opt.effort)
    notes = wire.Notes()
    check = FormatCheck(notes)
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    # mini: tenacity, 10 attempts, wait_exponential(min 4, max 60), on a connection error or a timeout
    retry = lives.Retry(tries=10, statuses={lives.NO_ANSWER}, wait=lambda n: min(60, max(4, 2 ** n)))

    class Live(Host):
        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            body = wire.dumps(wire.main_body(request, cfg, notes))
            check.reply = wire.parse_reply(lives.post(url, body, headers, retry=retry, timeout=3600))
            return wire.to_fausth(check.reply)

        def _run(self, args: Any) -> str:
            if opt.no_tools:
                return "Tools are disabled in this smoke test."
            return tools.observation(tools.run_command(args["command"]))

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "mini_instance":
                return instance_hook(input, uname)
            if id == "mini_format_error":
                return check.handle(input)
            if id == "mini_submit":
                return submit_hook(input)
            return {"ok": True, "result": self._run(input)}

    return lives.finish(run(h, Live(cli.task(opt.task))), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, effort="")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
