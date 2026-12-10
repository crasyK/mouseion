#!/usr/bin/env python3
"""Bare runner for the Vanna 2.0.2 rebuild: harness.yaml on Fausth's Python engine, Vanna's wire as OpenAILlmService
sends it through the OpenAI SDK (wire.py), its four tools rebuilt from the world's raw answers (tools.py).

    run.py replay <recording.jsonl> [--world <world log>] [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of the original Vanna made by Mouseion's proxy (proxy/README.md) with the world log its
launcher wrote (runs/2026-12-10-vanna-rec1/mouseion_vanna.py; default: <recording>.world.jsonl next to the
recording). The copy gets Vanna's recorded answers and sqlite3's recorded answers; it rebuilds every tool message
itself (the CSV, the file names, the memory search, the argument check). Two verdicts come out:
  - token-identical: every chat-completions request the copy sends equals Vanna's, JSON-normalised, and the report
    says which are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), the SDK's resends
    included, equals the recorded one. Vanna sends nothing but chat completions.
A task with two questions is two Fausth runs (one per conversation) over the same recording, a session of runs
(spec §13.3: each run's `run_start` logs the session's id, the recording's name, and its position), with the tools'
state (files, memory) carried from the first to the second as Vanna's process carries it. Exit 0 when both verdicts hold.

live runs a task for real. The tools are stubs that refuse (Mouseion's runners never execute model-chosen SQL on
this machine); --no-tools answers every call with a fixed text (for smoke tests; not Vanna's behaviour). Never run in
Mouseion's checks.

Ported from Vanna 2.0.2 (MIT License, Copyright (c) 2024 Vanna.AI).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402
from mouseion_lib.harness import load as load_harness, run_end  # noqa: E402

import tools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"


def load(day: str) -> dict[str, Any]:
    return load_harness(HARNESS, {"DATE": day})


def result(r: tools.Result) -> dict[str, Any]:
    return {"ok": True, "result": r.content()} if r.success else {"ok": False, "error": r.content()}


# ---------------------------------------------------------------- replay

class Session:
    """What lives across the questions of one recording: the request stream, the tools' state, the world log."""

    def __init__(self, path: str, world_path: str) -> None:
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        entries = [json.loads(x) for x in Path(world_path).read_text().splitlines() if x.strip()]
        self.world = tools.WorldLog(entries)
        self.questions = [e for e in entries if e.get("kind") == "question"]
        self.model = self.chats[0]["body"]["model"]
        self.tally = compare.Tally("Vanna")
        self.tries = 0   # failed answers in a row for the current request (the SDK sends again twice at most)

        def final(e: dict[str, Any]) -> bool:
            """Whether Vanna goes on after this recorded answer (the SDK doesn't send it again)."""
            status = int(e.get("status") or 0)
            if not (e.get("error") and status == 200) and wire.retried(status) and self.tries < 2:
                self.tries += 1
                return False
            self.tries = 0
            return True
        self.stream = replays.Stream(self.chats, self.tally, answered=final,
                                     resend_note="the OpenAI SDK sends the same request again")
        self.tools = tools.Tools()
        self.id = Path(path).stem   # the session's id: one recording, one Vanna process


class Replay(Host):
    """One question: one conversation, one Fausth run."""

    def __init__(self, s: Session, question: str, position: int) -> None:
        super().__init__(question)
        self.s = s
        self.position = position
        self.pending = replays.Calls(name=lambda c: c["name"], arguments=lambda c: c["arguments"])
        self.ended = ""

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        b = wire.body(request, self.s.model)
        e, attempts = self.s.stream.send(b, wire.dumps(b))
        status = int(e.get("status") or 0)
        if status != 200:
            self.ended = f"seq {e.get('seq')}: HTTP {status}, which the SDK raises: Vanna ends the question"
            raise HostEnd(self.ended)
        try:
            reply = wire.parse_stream(e.get("resp_text") or "")
        except wire.StreamError as err:
            self.ended = f"seq {e.get('seq')}: {err}: the SDK raises, Vanna ends the question"
            raise HostEnd(self.ended) from None
        if e.get("error") or e.get("client_disconnected"):
            self.ended = f"seq {e.get('seq')}: the stream broke off ({e.get('error') or 'disconnected'})"
            raise HostEnd(self.ended)
        self.pending.reply(reply.calls)
        return {**wire.to_fausth(reply), **({"attempts": attempts} if attempts else {})}

    def session(self) -> dict[str, Any]:
        return {"id": self.s.id, "position": self.position}

    def call(self, id: str, input: Any) -> dict[str, Any]:
        c = self.pending.advance(id)
        return result(self.s.tools.run(id, tools.vanna_arguments(c["arguments"]), self.s.world))


def replay(path: str, opt: argparse.Namespace) -> int:
    world_path = opt.world or str(Path(path).with_suffix("")) + ".world.jsonl"
    if not Path(world_path).exists():
        raise SystemExit(f"no world log at {world_path} (--world)")
    s = Session(path, world_path)
    rep = verdict.Report(f"recording: {path}", f"world log: {world_path}",
                         f"lines: {len(s.lines)}; chat requests: {len(s.chats)}")
    t = s.tally
    rep.add(f"model {s.model}; {len(s.questions)} question(s)")
    logs, complete, problem = [], True, ""
    for q in s.questions:
        h = load(q["date"])
        host = Replay(s, q["text"], q["n"] + 1)
        rep.add(f"question {q['n'] + 1} (DATE {q['date']}):")
        try:
            log = run(h, host)
            reason = run_end(log)
            logs.append(log)
        except tools.World as e:
            reason, problem = "world", f"world log: {e}"
        except Exception as e:  # noqa: BLE001
            reason, problem = "error", f"{type(e).__name__}: {e}"
        rep.add(*t.lines)
        t.lines.clear()
        if reason in ("stop", "limit"):
            rep.add(f"  the copy ends where Vanna's question does ({reason})")
        elif reason == "host_end" and (host.ended or s.stream.ended):
            rep.add(f"  the copy ends where the recording does: {host.ended or s.stream.ended}")
            if s.stream.ended:
                complete = False
        else:
            t.problem(f"  run stopped ({reason}){': ' + problem if problem else ''}")
            rep.add(t.lines.pop())
            complete = False
            break
    if s.stream.left():
        t.problem(f"not replayed: {s.stream.left()} chat request(s)")
        rep.add(t.lines.pop())
    left = s.world.left()
    if left and complete:
        t.problem(f"world log entries the copy never used: {left}")
        rep.add(t.lines.pop())
    if s.stream.resent:
        rep.add(f"{s.stream.resent} request(s) sent again after a failed answer")
    more = "".join(lg.text() for lg in logs[1:])   # a second question's run after the first's
    return replays.finish(rep, t, complete, s.stream.expected, s.lines, "Vanna", opt, logs[0] if logs else None,
                          what="chat requests", more_log=more)


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    h = load(date.today().isoformat())
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=3, statuses={lives.NO_ANSWER, 408, 409, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: min(8.0, 0.5 * 2 ** n))
    model = cli.model_id(opt.model)

    class Live(Host):
        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            b = wire.dumps(wire.body(request, model))
            return wire.to_fausth(wire.parse_stream(lives.post(url, b, headers, retry=retry, timeout=600)))

        def call(self, id: str, input: Any) -> dict[str, Any]:
            if opt.no_tools:
                return {"ok": True, "result": "Tools are disabled in this smoke test."}
            return {"ok": False, "error": "Mouseion's runner doesn't run model-written SQL here."}

    return lives.finish(run(h, Live(cli.task(opt.task))), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live,
                    replay_options=lambda p: p.add_argument("--world"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
