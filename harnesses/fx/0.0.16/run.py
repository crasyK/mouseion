#!/usr/bin/env python3
"""Bare runner for the fx 0.0.16 rebuild: harness.yaml on Fausth's Python engine, fx's Chat Completions wire as its Zig
writer produces it (wire.py), fx's argument repairs and run-end rules (tools.py).

    run.py replay <recording.jsonl> [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of the original fx made by Mouseion's proxy (proxy/README.md). The copy gets fx's recorded
answers and the tool results fx sent, and two verdicts come out:
  - token-identical: every chat-completions request the copy sends (main and subagent) equals fx's, JSON-normalised,
    and the report says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), retries included, equals
    the recorded one. fx sends nothing but chat completions (no probe, no title, nothing after its last reply).
A recording ends with fx's final reply, where fx's run ended (a stream error, an HTTP 4xx, one of its loop stops), or
where a timeout killed the trial; the copy is compared as far as it goes. Exit 0 when both verdicts hold.

live runs a task for real. The tools are stubs that refuse (tools.py): Mouseion's runners never execute model-chosen
commands. --no-tools answers every call with a fixed text (for smoke tests; not fx's behaviour). Never run in
Mouseion's checks.

Ported from fx 0.0.16 (Apache-2.0, Copyright 2025 Vercel, Inc.).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import re
import subprocess
import sys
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

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
CHILD = HERE / "subagent-run.yaml"
RETRY_STATUS = {408, 429} | set(range(500, 600))  # fx retries these (5xx, 429: seen); other 4xx end its run
# fx's policy: 10 tries on these and on no answer, retryDelayNs apart
RETRY = lives.Retry(tries=10, statuses=frozenset({lives.NO_ANSWER} | RETRY_STATUS),
                    wait=lambda n: 0.25 if n == 0 else min(30, 2 ** (n - 1)))


def load(path: Path, values: dict[str, str]) -> dict[str, Any]:
    return load_harness(path, values)


# ---------------------------------------------------------------- host values

TURN_KEYS = ("workspace_root", "current_directory", "operating_system", "shell_path", "date_utc", "home_directory")


def values_from_turn_context(text: str) -> dict[str, str]:
    """The host values as fx wrote them into the recorded turn context (system message 5)."""
    m = re.match(r"<fx-turn-context>\n(.*)\n</fx-turn-context>\n", text, re.S)
    if not m:
        raise SystemExit("no <fx-turn-context> block in the recorded system message 5")
    lines = m.group(1).split("\n")
    head = dict(line.split(": ", 1) for line in lines[:6])
    if tuple(head) != TURN_KEYS:
        raise SystemExit(f"unexpected turn context lines: {list(head)}")
    os_name, kernel = head["operating_system"].split(" ", 1)
    return {"WORKSPACE_ROOT": head["workspace_root"], "CWD": head["current_directory"], "OS": os_name,
            "KERNEL_RELEASE": kernel, "SHELL_PATH": head["shell_path"], "DATE_UTC": head["date_utc"],
            "HOME": head["home_directory"], **git_values(lines[6:])}


def git_values(lines: list[str]) -> dict[str, str]:
    """The git lines as the file's host values: GIT_BRANCH for its line block (§2.1), GIT_STATE the rest."""
    branch = lines[0][len("git_branch: "):] if lines and lines[0].startswith("git_branch: ") else ""
    rest = lines[1:] if branch else lines
    if not rest:
        raise SystemExit("no git_worktree line in the turn context")
    return {"GIT_BRANCH": branch, "GIT_STATE": "\n".join(rest)}


def values_from_machine(cwd: str) -> dict[str, str]:
    """live: the values fx would write on this machine (git: branch when cwd is in a repository; worktree unknown)."""
    u = platform.uname()
    try:
        branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd, capture_output=True, text=True,
                                timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        branch = ""
    return {"WORKSPACE_ROOT": cwd, "CWD": cwd, "OS": u.system, "KERNEL_RELEASE": u.release,
            "SHELL_PATH": os.environ.get("SHELL") or "/bin/bash",
            "DATE_UTC": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"),
            "HOME": os.environ.get("HOME", "(unknown)"),
            "GIT_BRANCH": branch if branch and branch != "HEAD" else "", "GIT_STATE": "git_worktree: unknown"}


# ---------------------------------------------------------------- one Fausth run's fx state (parent or child)

class RunState:
    """What fx's orchestrator keeps per turn that decides what the model sees next."""

    def __init__(self, model: str) -> None:
        self.cfg = wire.WireConfig(model=model)
        self.notes = wire.Notes()
        self.last: wire.Reply | None = None  # the reply the engine was just handed
        self.silent = 0                       # silent_tool_steps
        self.injected = False                 # continuation_injected
        self.batch = tools.BatchRules()
        self.shown: dict[str, str] = {}       # call id -> argument text fx shows (repaired calls)
        self.notice = ""                      # a loop stop fx printed

    def reply_hook(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The binding of `fx_reply` (post_response): fx's continuation after silent tool steps; everything else is
        allowed, and the reply's provider fields are kept for later requests."""
        reply, w = inp["reply"], inp["with"]
        if "failure" in reply:
            return ALLOW
        calls = reply.get("tool_calls") or []
        replay = self.last.replay if self.last else None
        if calls:
            self.silent = 0 if reply.get("text") else self.silent + 1
            self.batch.begin(calls)
            self.notes.replays.append(replay)
            return ALLOW
        has_content = reply.get("text", "").strip(" \t\r\n") != ""
        if not self.injected and self.silent >= int(w["silent_steps"]) and not has_content:
            self.injected = True
            keep = replay is not None  # fx keeps the reply only when it carried provider state
            if keep:
                self.notes.replays.append(replay)
            return decision("retry", text=w["prompt"], wrap=False, keep_reply=keep)
        self.notes.replays.append(replay)
        return ALLOW

    def args_hook(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The binding of `fx_args` (pre_check on every tool): fx's repair rules (tools.repair), in replay too, so a
        repair the copy doesn't make the way fx does shows as a difference. `modify` with the repaired arguments and
        the text fx's writer gives them (`shown: modified`); `allow` when fx keeps the call as sent."""
        call = inp["call"]
        if "malformed" in call:
            return ALLOW
        fixed = tools.repair(call["tool"], call["args"])
        if fixed is None:
            return ALLOW
        args, text = fixed
        return decision("modify", args=args, shown="modified", args_text=text)

    def loop_stop_hook(self, inp: dict[str, Any]) -> dict[str, Any]:
        """The binding of `fx_loop_stop` (pre_request): after a batch, fx's loop stops (three batches of malformed
        arguments in a row, or a failed shell call repeating one of the previous batch) end the run before the next
        request (`end`, Fausth 0.7.3)."""
        stop = self.batch.finish()
        if not stop:
            return ALLOW
        self.notice = stop
        return decision("end", text=stop)

    def stored_text(self, call: dict[str, str]) -> str:
        """The arguments fx stores for a call (its repaired text, else the text as sent)."""
        try:
            args = json.loads(call["arguments"])
        except ValueError:
            return "{}"
        fixed = tools.repair(call["name"], args)
        return fixed[1] if fixed else call["arguments"]


# ---------------------------------------------------------------- replay

class Session:
    """The recording and the comparisons, shared by the parent run and its subagent runs."""

    def __init__(self, path: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        self.report = verdict.Report(f"recording: {path}", f"lines: {len(self.lines)}; chat requests: {len(self.chats)}")
        self.tally = compare.Tally("fx", self.report.lines)
        self.k = 0
        self.retries = 0
        self.expected: list[tuple[str, str, str]] = []
        self.ended = ""
        self.fx_end = ""  # why fx's own run ended where the recording does, when the copy can tell

    def compare(self, mine: dict[str, Any], e: dict[str, Any], who: str) -> None:
        text = wire.dumps(mine)
        self.expected.append(("POST", "/v1/chat/completions", text))
        self.tally.compare(f"request {self.chats.index(e) + 1} (seq {e['seq']}, {who})", mine, text, e["body"],
                           e["req_text"])

    def exchange(self, mine: dict[str, Any], who: str) -> tuple[dict[str, Any], str, list[str]]:
        """Send `mine`: the recorded entry that answered it (retries consumed), how fx read it ("" for a completion,
        or why fx's run ends there) and the requests sent before it (Fausth 0.7.3 `attempts`). After a failed answer fx sends the same body again (HTTP 429/5xx, an abandoned
        call, a provider error in the stream), or the same with a recovery prompt after a stream that broke with
        output (NOTES.md gap 9); other failures end its run (HTTP 4xx, an incomplete or truncated stream)."""
        attempts: list[str] = []
        while True:
            if self.k >= len(self.chats):
                self.ended = f"the recording ends before the copy's request {self.k + 1}"
                raise HostEnd(self.ended)
            e = self.chats[self.k]
            self.k += 1
            self.compare(mine, e, who)
            status = int(e.get("status") or 0)
            if status == 200 and not e.get("client_disconnected"):
                _, err, _ = wire.parse_stream(e.get("resp_text") or "")
                if err is None:
                    return e, "", attempts
                why = f"fx's stream reducer rejects the answer ({err})"
            elif status:
                why = f"HTTP {status}"
            else:
                why = f"no answer ({e.get('error') or 'the call was abandoned'})"
            nxt = self.chats[self.k]["body"] if self.k < len(self.chats) else None
            again = None
            if nxt is not None:
                if compare.normalise(nxt) == compare.normalise(mine):
                    again = mine
                else:
                    for p in wire.RECOVERY_PROMPTS:
                        cand = wire.with_recovery_prompt(mine, p)
                        if compare.normalise(nxt) == compare.normalise(cand):
                            again = cand
                            break
            if again is None:
                rule = ("fx ends its run on it" if status not in RETRY_STATUS else
                        "fx would send the request again, but the recording ends")
                self.report.add(f"  {why}: {rule}")
                return e, why, attempts
            if status and status != 200 and status not in RETRY_STATUS:
                self.tally.problem(f"  {why}: fx sent the request again, though its rule ends the run on this status")
            self.retries += 1
            attempts.append(f"seq {e['seq']}: {why}")
            self.report.add(f"  {why}: fx sends the request again"
                               + (" with its recovery prompt" if again is not mine else ""))
            mine = again

    def result_for(self, call_id: str) -> str | None:
        """fx's tool message for a call: in the first later request that shows it (fx's wire id, §7: kept for
        KIT's portable ids)."""
        for e in self.chats[self.k:]:
            for m in e["body"]["messages"]:
                if m.get("role") == "tool" and m.get("tool_call_id") == call_id:
                    return m["content"]
        return None


class ReplayHost(Host):
    """The engine's host for one run (the parent, or a subagent's child run) in a replay."""

    def __init__(self, s: Session, values: dict[str, str], model: str, task: str | None, who: str) -> None:
        super().__init__(task, values)  # the values the engine fills the hooks' `with` strings with (§2.1)
        self.s, self.who = s, who
        self.st = RunState(model)

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        body = wire.main_body(request, self.st.cfg, self.st.notes)
        e, why, attempts = self.s.exchange(body, self.who)
        tried = {"attempts": attempts} if attempts else {}
        if why:
            self.s.fx_end = why
            self.st.last = None
            return {"text": "", "failure": why, **tried}
        reply, err, _part = wire.parse_stream(e["resp_text"])
        assert reply is not None and err is None
        self.st.last = reply
        malformed = {}
        for c in reply.calls:
            text = self.s.result_for(c["id"])
            malformed[c["id"]] = text if text is not None else tools.malformed_text(c["name"], c["arguments"])
        return {**wire.to_fausth(reply, malformed), **tried}

    def recorded(self, call_id: str, tool: str, args: Any) -> str:
        text = self.s.result_for(call_id)
        if text is None:
            # fx's run ended after this batch (or the trial was cut): the result never went back to the model. A shell
            # call repeating a failed one of the previous batch is taken to have failed again: fx's loop stop.
            if tool == "shell" and tools.failure_digest(self.st.shown.get(call_id, "")) in self.st.batch.previous:
                self.st.batch.stop_after_batch = True
                self.s.report.add(f"  {call_id}: not in the recording; it repeats a failed shell call of the previous "
                                     "batch, so fx's repeated-failure stop is taken to follow it")
            return "(fx sent no further request: this result is not in the recording)"
        return text

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "fx_reply":
            return self.st.reply_hook(input)
        if id == "fx_args":
            self._call_id_for(input["call"])
            return self.st.args_hook(input)
        if id == "fx_loop_stop":
            answer = self.st.loop_stop_hook(input)
            if answer["result"]["decision"] == "end" and self.s.k >= len(self.s.chats):
                self.s.fx_end = f"fx's loop stop after the batch ({self.st.notice})"
            return answer
        cid = self._take_call(id, input)
        if id == "subagent" and spawns(input):
            child = ReplayHost(self.s, self.values, input.get("model") or self.st.cfg.model, input["task"],
                               f"subagent {cid}")
            log = run(load(CHILD, self.values), child)
            end = run_end(log)
            last = next((e.get("text", "") for e in reversed(log.entries) if e["type"] == "assistant"), "")
            mine = tools.dumps({"ok": True, "result": last, "error_code": None})
            text = self.recorded(cid, id, input)
            self.s.report.add(f"  subagent {cid}: child run ended ({end}); "
                                 + ("its answer as fx wrote it" if text == mine else "fx's answer differs from the child's last text"))
            return {"ok": True, "result": text}
        text = self.recorded(cid, id, input)
        if id == "shell":
            self.st.batch.shell_result(self.st.shown.get(cid, ""), text)
        return {"ok": True, "result": text}

    # Which of the reply's calls the engine is on: the hook fx-args (pre_check on every declared tool) is the first
    # thing the engine does with each call it checks, in the reply's order; unknown tools never reach it.
    def _calls(self) -> list[dict[str, str]]:
        if getattr(self, "_for", None) is not self.st.last:
            self._for, self._cur = self.st.last, -1
        return [] if self.st.last is None else self.st.last.calls

    def _call_id_for(self, call: dict[str, Any]) -> str:
        calls = self._calls()
        for i in range(self._cur + 1, len(calls)):
            if calls[i]["name"] == call["tool"]:
                self._cur = i
                cid = calls[i]["id"]
                self.st.shown[cid] = self.st.stored_text(calls[i])
                return cid
        raise InfraFailure(f"no pending call of {call['tool']}")

    def _take_call(self, tool: str, args: Any) -> str:
        calls = self._calls()
        if 0 <= self._cur < len(calls) and calls[self._cur]["name"] == tool:
            return calls[self._cur]["id"]
        raise InfraFailure(f"no checked call of {tool}")


def spawns(args: Any) -> bool:
    """A `subagent` call fx runs as a temporary child: action `run` with a task (core/subagent/). `message` (persistent
    children) is not rebuilt (NOTES.md gap 11)."""
    return (isinstance(args, dict) and args.get("action") == "run" and isinstance(args.get("task"), str)
            and 0 < len(args["task"]) <= 65536)


def replay(path: str, opt: argparse.Namespace) -> int:
    s = Session(path)
    first = s.chats[0]["body"]
    msgs = first["messages"]
    values = values_from_turn_context(msgs[4]["content"])
    users = [m for m in msgs if m["role"] == "user"]
    if not users:
        raise SystemExit("no user message in the first request")
    task = users[0]["content"]
    h = load(HARNESS, values)
    rep, t = s.report, s.tally
    rep.add(f"model {first['model']}; host values from the recorded turn context: "
            + ", ".join(f"{k}={v!r}" for k, v in values.items() if k not in ("GIT_BRANCH", "GIT_STATE"))
            + f", git branch {values['GIT_BRANCH']!r}, git state {values['GIT_STATE']!r}")
    host = ReplayHost(s, values, first["model"], task, "main")
    log = None
    try:
        log = run(h, host)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    if reason == "harness_end" and not host.st.notice:  # an end rule of the file (fx-malformed-stop)
        host.st.notice = end_text(log)
        if s.k >= len(s.chats):
            s.fx_end = f"fx's loop stop after the batch ({host.st.notice})"
    complete = False
    if reason == "stop":
        rep.add("the copy ends where fx's run does: fx's final reply")
        complete = True
    elif reason in ("infra_failure", "host_end", "harness_end") and s.fx_end and s.k >= len(s.chats):
        rep.add(f"the copy ends where fx's run does ({reason}): {s.fx_end}")
        complete = True
    elif reason in ("host_end", "harness_end"):
        rep.add(f"the copy ends where the recording does: {s.ended or host.st.notice}")
    else:
        t.problem(f"run stopped ({reason}){': ' + s.ended if s.ended else ''}")
    if s.k < len(s.chats):
        t.problem(f"not replayed: {len(s.chats) - s.k} chat request(s)")
    if s.retries:
        rep.add(f"{s.retries} request(s) sent again after a failed answer")
    return replays.finish(rep, t, complete, s.expected, s.lines, "fx", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    values = values_from_machine(os.getcwd())
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"authorization": f"Bearer {os.environ.get(opt.key_env, '')}", "user-agent": "fx/0.0.16",
               "connection": "close", "content-type": "application/json", "accept": "text/event-stream"}

    class Failed(Exception):
        pass

    class Live(Host):
        def __init__(self, model: str, t: str) -> None:
            super().__init__(t, values)
            self.st = RunState(model)

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            try:
                text = lives.post(url, wire.dumps(wire.main_body(request, self.st.cfg, self.st.notes)), headers,
                                  retry=RETRY, timeout=3600, fail=Failed)
            except Failed as e:
                if not str(e).startswith("HTTP "):
                    raise InfraFailure(str(e)) from None
                return {"text": "", "failure": str(e)}
            reply, err, _ = wire.parse_stream(text)
            if err is not None:
                return {"text": "", "failure": str(err)}
            self.st.last = reply
            return wire.to_fausth(reply, {c["id"]: tools.malformed_text(c["name"], c["arguments"]) for c in reply.calls})

        def _run(self, tool: str, args: Any) -> str:
            if opt.no_tools:
                return "Tools are disabled in this smoke test."
            return tools.run_tool(tool, args)

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if id == "fx_reply":
                return self.st.reply_hook(input)
            if id == "fx_args":
                return self.st.args_hook(input)
            if id == "fx_loop_stop":
                return self.st.loop_stop_hook(input)
            if id == "subagent" and spawns(input) and not opt.no_tools:
                child = Live(input.get("model") or self.st.cfg.model, input["task"])
                log = run(load(CHILD, values), child)
                last = next((e.get("text", "") for e in reversed(log.entries) if e["type"] == "assistant"), "")
                return {"ok": True, "result": tools.dumps({"ok": True, "result": last, "error_code": None})}
            return {"ok": True, "result": self._run(id, input)}

    return lives.finish(run(load(HARNESS, values), Live(cli.model_id(opt.model), cli.task(opt.task))), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, key_env="AI_GATEWAY_API_KEY")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
