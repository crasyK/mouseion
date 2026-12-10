#!/usr/bin/env python3
"""Bare runner for the SWE-agent main 3ea751c rebuild: harness.yaml on Fausth's Python engine, SWE-agent's wire as
LiteLLM sends it (wire.py), its tools, parser and texts (tools.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--working-dir /app] [--key-env NAME]
                [--effort high] [--log FILE] [--no-tools]

replay checks a recording of the original SWE-agent made by Mouseion's proxy (proxy/README.md). The copy gets
SWE-agent's recorded answers and the tool results it sent, and two verdicts come out:
  - token-identical: every chat-completions request the copy sends equals SWE-agent's, JSON-normalised, and the
    report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), retries included, equals
    the recorded one. SWE-agent sends nothing but chat completions.
A recording ends with the reply whose `submit` submitted (its output never goes back to the model), with `exit`, a
third re-ask or command timeout in a row, or where a limit or a timeout ended the trial; the copy is compared as far
as it goes. Exit 0 when both verdicts hold.

live runs a task for real. The tools are stubs that refuse (tools.py): Mouseion's runners never execute model-chosen
commands. --no-tools answers every call with a fixed text and skips `bash -n` (for smoke tests; not SWE-agent's
behaviour). Never run in Mouseion's checks.

Ported from SWE-agent (MIT License, Copyright (c) 2024 John Yang, Carlos E. Jimenez, Alexander Wettig, Shunyu Yao,
Karthik Narasimhan, Ofir Press).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from mouseion_lib import chat, cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
SHELL_PREFIX = "Your bash command contained syntax errors and was NOT executed."


def load() -> dict[str, Any]:
    return load_harness(HARNESS)


def fill(text: str, values: dict[str, str]) -> str:
    """The engine's filling of `${NAME}` in a hook's `with` (spec §2.1), for the host's own uses of the template."""
    for k, v in values.items():
        text = text.replace("${" + k + "}", v)
    return text


# ---------------------------------------------------------------- what the host does for the file (gaps 2-5)

def instance_hook(inp: dict[str, Any]) -> dict[str, Any]:
    """The binding of `swe_instance` (user_prompt `instance`): instance_template, its `${WORKING_DIR}` filled by the
    engine, rendered with the task (DefaultAgent.add_instance_template_to_history)."""
    text = tools.render(inp["with"]["instance_template"], problem_statement=inp["message"])
    return decision("replace", text=text)


class Reask:
    """The binding of `swe_reask` (post_response `reask`): DefaultAgent.forward_with_handling's re-ask. Reads the reply
    as LiteLLM parsed it (`reply`, the host's); `syntax(action)` is the environment's `bash -n` and `choose(texts)`
    picks the order a Python set gave argument names in (both the host's)."""

    def __init__(self, notes: wire.Notes, syntax: Callable[[str], tuple[str, str] | None],
                 choose: Callable[[list[str]], str]) -> None:
        self.notes, self.syntax, self.choose = notes, syntax, choose
        self.reply: wire.Reply | None = None
        self.fails = 0
        self.last = ""

    def handle(self, inp: dict[str, Any]) -> dict[str, Any]:
        w, reply = inp["with"], self.reply
        assert reply is not None
        try:
            _tool, action = tools.parse_reply(reply.tool_calls)
        except tools.FormatError as e:
            text = self.choose(tools.format_error_texts(w["format_error_template"], e))
        except tools.FatalReply as e:
            self.last = f"exit_error ({e})"
            return decision("end", text=f"exit_error: {e}")
        else:
            if tools.should_block(action, w["blocklist"], w["standalone"], w["unless"]):
                text = tools.render(w["blocklist_error_template"], action=action)
            elif action.strip() == "exit":
                self.last = "exit_command"
                return decision("end", text="exit_command: `exit` as the action")
            else:
                bad = self.syntax(action.strip())
                if bad is None:
                    self.fails = 0
                    self.notes.accepted.append(reply)
                    return ALLOW
                text = tools.render(w["shell_check_error_template"], bash_stdout=bad[0], bash_stderr=bad[1])
        self.fails += 1
        self.last = text.split("\n")[0]
        if self.fails >= int(w["max_requeries"]):
            return decision("end", text="exit_format: repeated format/blocklist/bash syntax errors")
        ctx = inp["context"]
        keep: list[dict[str, Any]] = [{"keep": i} for i, m in enumerate(ctx) if not wire.is_transient(i, m)]
        # the reply's text and the error, for the next request only (`transient: request`, Fausth 0.7.3 §5.4)
        keep += [{"role": "assistant", "text": reply.content, "transient": "request"},
                 {"role": "user", "text": text, "transient": "request"}]
        return decision("retry", replace_context={"messages": keep})


# ---------------------------------------------------------------- replay

def _text(content: Any) -> str | None:
    if isinstance(content, str):
        return content
    if isinstance(content, list) and content and isinstance(content[0], dict):
        return content[0].get("text")
    return None


def working_dir_from(message: str) -> str:
    head = "<uploaded_files>\n"
    if not message.startswith(head) or "\n</uploaded_files>\n" not in message:
        raise SystemExit("the recorded first message is not SWE-agent's instance_template")
    return message[len(head):message.index("\n</uploaded_files>\n")]


def task_from(h: dict[str, Any], message: str, wd: str) -> str:
    """The task inside the recorded first message: the template rendered around a sentinel gives the text before and
    after it."""
    sentinel = "\x00TASK\x00"
    template = fill(hook_with(h, "instance")["instance_template"], {"WORKING_DIR": wd})
    before, after = tools.render(template, problem_statement=sentinel).split(sentinel)
    if not (message.startswith(before) and message.endswith(after)):
        raise SystemExit("the recorded first message is not SWE-agent's instance_template")
    return message[len(before):len(message) - len(after)]


class Replay(Host):
    """The host for a replay: SWE-agent's recorded answers and tool results, and the comparisons."""

    def __init__(self, path: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        first = self.chats[0]["body"]
        self.h = load()
        if first["messages"][0] != {"role": "system", "content": self.h["prompt"]}:
            raise SystemExit("the recorded system message is not the harness's prompt")
        recorded_user = _text(first["messages"][1]["content"]) or ""
        self.wd = working_dir_from(recorded_user)
        super().__init__(task_from(self.h, recorded_user, self.wd), {"WORKING_DIR": self.wd})
        self.cfg = wire.WireConfig(model=first["model"], effort=first.get("reasoning_effort", ""),
                                   temperature=first.get("temperature", 1.0))
        self.notes = wire.Notes()
        self.reask = Reask(self.notes, self.syntax, self.choose)
        self.report = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: {len(self.chats)}")
        self.tally = compare.Tally("SWE-agent", self.report.lines)
        # The OpenAI SDK re-sends a failed request twice, then SWE-agent's tenacity loop (20 attempts, 10-120 s apart)
        # calls LiteLLM again: every attempt is the same body (an `attempt` in the log, Fausth 0.7.3).
        self.stream = replays.Stream(self.chats, self.tally, resend_note="SWE-agent sends the same request again")
        self.ended = ""
        self.note = ""
        self.submits = 0
        self.served: list[str] = []  # the tool results served so far, in order

    def _next_last_user(self) -> str | None:
        """The last message of the next recorded request when it is a plain user string (a re-ask's error)."""
        nxt = self.stream.next_body()
        if nxt is None:
            return None
        m = nxt["messages"][-1]
        return m["content"] if m.get("role") == "user" and isinstance(m.get("content"), str) else None

    def syntax(self, command: str) -> tuple[str, str] | None:
        """SWE-ReX's `bash -n` ran in the task's container; the recording shows its verdict: the next request is a
        re-ask with the shell-check text."""
        t = self._next_last_user()
        if t is None or not t.startswith(SHELL_PREFIX):
            return None
        rest = t.split("`bash -n`:\n", 1)[1]
        return ("", rest[1:]) if rest.startswith("\n") else tuple(rest.split("\n", 1))  # type: ignore[return-value]

    def choose(self, texts: list[str]) -> str:
        t = self._next_last_user()
        return t if t in texts else texts[0]

    # -- the engine's host
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        body = wire.main_body(request, self.cfg, self.notes)
        e, attempts = self.stream.send(body, wire.dumps(body))
        reply = wire.parse_reply(e["resp_text"])
        self.reask.reply = reply
        return {**wire.to_fausth(reply), **({"attempts": attempts} if attempts else {})}

    def recorded_result(self, tool: str) -> str:
        call = self.reask.reply.tool_calls[0] if self.reask.reply else {}
        content = chat.tool_result(self.stream.next_body(), call.get("id"))
        if content is not None:
            if tool == "submit":
                self.submits += 1
            self.served.append(_text(content) or "")
            return self.served[-1]
        # The recording holds no result for this call: SWE-agent sent nothing more. Known endings:
        if tool == "submit" and self.submits >= 1:
            # the second submit printed the patch between submission marks; that output never goes back
            self.note = "the last reply's call is the second submit"
            return tools.observation(f"{tools.SUBMISSION_MARK}\n(the patch, not recorded)\n{tools.SUBMISSION_MARK}\n")
        # the hook `timeouts` (an end rule): its streak's length less this call, all served as timeouts
        streak = next(h for h in self.h["hooks"] if h["id"] == "timeouts")["when"]["min"] - 1
        if len(self.served) >= streak and all(tools.is_timeout(t) for t in self.served[-streak:]):
            self.note = "the last reply's command is taken to be the third timeout in a row"
            args = json.loads(call["function"]["arguments"])
            return tools.observation(tools.timeout_output(tools.action_of(tool, args)))
        self.ended = (f"the recording has no result for call {call.get('id')} ({tool}): SWE-agent's run ended after "
                      "this reply (a limit, the trial's timeout, or its cost check)")
        raise HostEnd(self.ended)

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "swe_instance":
            return instance_hook(input)
        if id == "swe_reask":
            answer = self.reask.handle(input)
            d = answer["result"]["decision"]
            if d != "allow":
                self.report.add(f"  re-ask {self.reask.fails}: {self.reask.last[:90]}" if d == "retry"
                                   else f"  the run ends ({answer['result']['text']})")
            return answer
        return {"ok": True, "result": self.recorded_result(id)}


def replay(path: str, opt: argparse.Namespace) -> int:
    r = Replay(path)
    rep, t = r.report, r.tally
    rep.add(f"model {r.cfg.model}, reasoning_effort {r.cfg.effort or '(none)'}; WORKING_DIR {r.wd!r} from the "
            "recorded message")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    ended = r.ended or r.stream.ended
    complete = reason == "harness_end"
    if complete:
        rep.add(f"the copy ends where SWE-agent's run does (harness_end): {end_text(log)}"
                + (f" ({r.note})" if r.note else ""))
    elif reason == "host_end":
        rep.add(f"the copy ends where the recording does: {ended}")
    else:
        t.problem(f"run stopped ({reason}){': ' + ended if ended else ''}")
    if r.stream.left():
        t.problem(f"not replayed: {r.stream.left()} chat request(s)")
    if r.stream.resent:
        rep.add(f"{r.stream.resent} request(s) re-sent after a failed answer")
    return replays.finish(rep, t, complete, r.stream.expected, r.lines, "SWE-agent", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    h = load()
    cfg = wire.WireConfig(model=cli.model_id(opt.model), effort=opt.effort)
    notes = wire.Notes()
    syntax = (lambda c: None) if opt.no_tools else tools.bash_syntax
    reask = Reask(notes, syntax, lambda texts: texts[0])
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}",
               "User-Agent": "swe-agent/1.1.0"}
    # SWE-agent: tenacity, 20 attempts, wait_random_exponential(min 10, max 120), on a connection error or a timeout
    retry = lives.Retry(tries=20, statuses={lives.NO_ANSWER}, wait=lambda n: min(120, max(10, 2 ** n)))

    class Live(Host):
        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            body = wire.dumps(wire.main_body(request, cfg, notes))
            reask.reply = wire.parse_reply(lives.post(url, body, headers, retry=retry))
            return wire.to_fausth(reask.reply)

        def _run(self, tool: str, args: Any) -> str:
            if opt.no_tools:
                return "Tools are disabled in this smoke test."
            return tools.observation(tools.run_command(tools.action_of(tool, args)))

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "swe_instance":
                return instance_hook(input)
            if id == "swe_reask":
                return reask.handle(input)
            return {"ok": True, "result": self._run(id, input)}

    return lives.finish(run(h, Live(cli.task(opt.task), {"WORKING_DIR": opt.working_dir})), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, effort="",
                    live_options=lambda p: p.add_argument("--working-dir", default="/app"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
