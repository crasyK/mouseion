#!/usr/bin/env python3
"""Bare runner for the DR Tulu 2 rebuild (allenai/dr-tulu2 9ef5fd0, its evaluation client): harness.yaml on Fausth's
Python engine, the wire as Verifiers' Chat Completions client sends it (wire.py), the two tools rebuilt from the
search-and-terminal service's raw answers (tools.py), DR Tulu's budget logic in three host handlers.

    run.py replay <recording.jsonl> [--world <world log>] [--report FILE] [--log FILE]
    run.py live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--log FILE] [--no-tools]

replay checks a recording of the original client (runs/2026-12-10-dr-tulu2-rec1: drtulu_run.py, DR Tulu's
generate.py with Verifiers' Chat Completions client) made by Mouseion's proxy (proxy/README.md) with the trial's world
log (default: <recording>.world.jsonl beside it): the launcher's start line, the asset store's uuid4 draws, the
service's HTTP exchanges. The copy gets the model's recorded answers and the service's recorded answers and makes
every tool message itself. generate.py runs a question up to three times when its rollout fails (a model error: the
OpenAI SDK's ten resends used up, an answer it can't read); each attempt is a fresh Fausth run over the same
recording and world log. Two verdicts:
  - token-identical: every chat-completions request the copy builds equals the client's, JSON-normalised, and the
    report says which are also the same bytes;
  - wire-identical: the copy's request sequence (method, path, body), the SDK's resends included, equals the
    recorded one. The client sends nothing else to the model endpoint.
Exit 0 when both verdicts hold.

live runs a question for real with the tools refusing (Mouseion never runs a live world from its runners);
--no-tools answers every call with a fixed text. Never run in Mouseion's checks.

Ported from DR Tulu 2 (Apache-2.0, Copyright 2026 Allen Institute for AI), Verifiers and prime-rl (Apache-2.0,
Prime Intellect) and literegistry-tool-client (Apache-2.0).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, run_end  # noqa: E402
from mouseion_lib.harness import hook_with, load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import tools as dtools  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
OVERLONG = ("this model's maximum context length is", "is longer than the model's context length",
            "is longer than the maximum model length", "exceeds the model's context length", "exceed the configured limit",
            "exceeds the configured limit", "exceeded model", "prompt_too_long", "context length", "maximum model length")
SDK_RETRIES = 10   # verifiers' ClientConfig.max_retries, passed to AsyncOpenAI


def sdk_retried(status: int | None) -> bool:
    """The OpenAI SDK's _should_retry: no answer (a connection error, a timeout), 408, 409, 429, >= 500."""
    return not status or status in (408, 409, 429) or status >= 500


class Budget:
    """One rollout's counters as BrowseCompEnvironment keeps them in its state."""

    def __init__(self, w: dict[str, Any]) -> None:
        self.w = w
        self.calls = 0              # search_agent_tool_call_count: calls that got past the budget check and parsing
        self.steps = 0              # len(state["trajectory"])
        self.output_tokens = 0      # the usage tracker's output tokens
        self.usage_seen = False
        self.token_warned = False
        self.turn_warned = False

    def warnings(self) -> str:
        """_budget_warning: the one-time notices for this tool message."""
        out = []
        limit = int(self.w["max_total_completion_tokens"])
        f = self.w["token_budget_warning_fraction"]
        if f is not None and limit > 0 and not self.token_warned:
            used = float(self.output_tokens) if self.usage_seen else 0.0
            remaining = max(0, limit - math.ceil(used))
            if remaining <= math.floor(limit * f):
                self.token_warned = True
                out.append(self.w["token_warning"].format(remaining=remaining, limit=limit))
        f = self.w["turn_budget_warning_fraction"]
        mt = int(self.w["max_turns"])
        if f is not None and mt > 0 and not self.turn_warned:
            remaining = max(0, mt - self.steps)
            if remaining <= max(1, math.floor(mt * f)):
                self.turn_warned = True
                out.append(self.w["turn_warning"].format(remaining=remaining, max_turns=mt))
        return "\n\n".join(out)

    def finish_text(self, text: str) -> str:
        """The tool message after a counted call: the warnings, then the final-call warning on the budget's last."""
        w = self.warnings()
        if w:
            text = f"{text}\n\n{w}"
        if self.calls == int(self.w["max_tool_calls"]):
            text = f"{text}\n\n{self.w['final_warning']}"
        return text


def python_json_error(text: str) -> str | None:
    """json.loads(text)'s error as f"{e}", or None when it reads (a non-object reads too)."""
    try:
        json.loads(text)
    except ValueError as e:
        return f"{e}"
    return None


class Rollout(Host):
    """One attempt: a Fausth run whose model answers come from `model_answer` and whose tools from `tools`."""

    def __init__(self, h: dict[str, Any], question: str, model_answer, toolset) -> None:
        super().__init__(question)
        self.h = h
        self.model_answer, self.tools = model_answer, toolset
        self.check, self.post, self.stop = (hook_with(h, i) for i in ("drtulu_check", "drtulu_budget", "drtulu_stop"))
        self.b = Budget(self.post)
        self.extras: dict[int, dict[str, Any]] = {}
        self.ended = ""
        self.error = False          # the rollout ended with an error (generate.py tries again)

    # -- the model
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        reply, out = self.model_answer(self, request)
        self.extras[self.b.steps] = wire.extras(reply)
        self.b.steps += 1
        if reply.usage_seen:
            self.b.usage_seen = True
            self.b.output_tokens += reply.completion_tokens
        return out

    # -- tools and handlers
    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "drtulu_check":
            return self._check(input["call"])
        if id == "drtulu_budget":
            r = input["result"]
            text = r["result"] if r["ok"] else r["error"]
            new = self.b.finish_text(text if isinstance(text, str) else json.dumps(text))
            return ALLOW if new == text else decision("replace", text=new, wrap=False)
        if id == "drtulu_stop":
            calls = input["reply"].get("tool_calls") or []
            if calls and self.b.calls >= int(self.stop["max_tool_calls"]):
                return decision("end", text="stop_after_tool_budget")
            if self.b.steps >= int(self.stop["max_turns"]) > 0:
                return decision("end", text="max_turns_reached")
            limit = int(self.stop["max_total_completion_tokens"])
            if limit > 0 and self.b.usage_seen and self.b.output_tokens >= limit:
                return decision("end", text="max_total_completion_tokens_reached")
            return ALLOW
        try:
            text = self.tools.search(input) if id == "search" else self.tools.webterminal(input)
        except dtools.World:
            raise
        except Exception as e:  # noqa: BLE001  the environment's error_formatter
            return {"ok": False, "error": dtools.error_text(e)}
        return {"ok": True, "result": text}

    def _check(self, c: dict[str, Any]) -> dict[str, Any]:
        if self.b.calls >= int(self.check["max_tool_calls"]):
            return decision("reject", text=self.check["exhausted"])
        text = c.get("malformed", c.get("raw"))
        if text is not None:
            err = python_json_error(text)
            if err is not None:
                return decision("reject", text=err)
            if not isinstance(json.loads(text), dict):
                return decision("reject", text=self.check["not_object"])
        elif not isinstance(c.get("args"), dict):
            return decision("reject", text=self.check["not_object"])
        self.b.calls += 1
        return ALLOW

    def host_text(self, name: str, tool: str, args: str) -> str | None:
        """An unknown tool (§8.2's `{host}`): the budget check, parsing, then the count and KeyError's text."""
        if name != "unknown_tool":
            return None
        if self.b.calls >= int(self.check["max_tool_calls"]):
            return self.check["exhausted"]
        err = python_json_error(args)
        if err is not None:
            return err
        if not isinstance(json.loads(args), dict):
            return self.check["not_object"]
        self.b.calls += 1
        return self.b.finish_text(repr(tool))   # str(KeyError(tool))


# ---------------------------------------------------------------- replay

def replay(path: str, opt: argparse.Namespace) -> int:
    world_path = opt.world or str(Path(path).with_suffix("")) + ".world.jsonl"
    if not Path(world_path).exists():
        raise SystemExit(f"no world log at {world_path} (--world)")
    lines = recording.read_lines(path)
    chats = recording.requests(lines, suffix="/chat/completions")
    if not chats:
        raise SystemExit("no chat-completions request in the recording")
    entries = [json.loads(x) for x in Path(world_path).read_text("utf-8").splitlines() if x.strip()]
    world = dtools.WorldLog(entries)
    start = world.start or {}
    h = load_harness(HARNESS)
    n = int(start.get("max_tool_calls", 20))
    if n != int(hook_with(h, "drtulu_check")["max_tool_calls"]):
        raise SystemExit(f"the run's max_tool_calls is {n}; harness.yaml is made for "
                         f"{hook_with(h, 'drtulu_check')['max_tool_calls']} (checks/build_yaml.py --max-tool-calls)")
    first = chats[0]["body"]
    model = first["model"]
    question = first["messages"][1]["content"]
    rep = verdict.Report(f"recording: {path}", f"world log: {world_path}",
                         f"lines: {len(lines)}; chat requests: {len(chats)}; service exchanges: {len(world.http)}")
    if start.get("question_sha256") and hashlib.sha256(question.encode()).hexdigest() != start["question_sha256"]:
        rep.add("the first request's question doesn't have the world log's sha256")
    tally = compare.Tally("DR Tulu 2")
    tries = {"n": 0}

    def answered(e: dict[str, Any]) -> bool:
        status = int(e.get("status") or 0)
        if recording.answered(e):
            tries["n"] = 0
            return True
        if sdk_retried(status) and tries["n"] < SDK_RETRIES:
            tries["n"] += 1
            return False
        tries["n"] = 0
        return True
    stream = replays.Stream(chats, tally, answered=answered, resend_note="the OpenAI SDK sends the same request again")
    sampling = {k: first[k] for k in wire.SAMPLING if k in first}
    if sampling != wire.SAMPLING:
        rep.add(f"sampling in the recording: {sampling} (configs/browsecomp-plus.json: {wire.SAMPLING})")
    service = start.get("search_url", "http://svc:8000")

    def model_answer(host: Rollout, request: dict[str, Any]):
        b = wire.body(request, model, wire.SAMPLING, host.extras)
        e, attempts = stream.send(b, wire.dumps(b))
        status = int(e.get("status") or 0)
        if status != 200 or e.get("error") or e.get("client_disconnected"):
            text = (e.get("resp_text") or "").lower()
            if status == 400 and any(p in text for p in OVERLONG):
                host.ended = f"seq {e.get('seq')}: HTTP 400, a context-length error: prompt_too_long, the rollout ends"
            else:
                host.error = True
                host.ended = (f"seq {e.get('seq')}: HTTP {status or e.get('error') or 'no answer'}: the SDK raises, "
                              f"the rollout ends with an error")
            raise HostEnd(host.ended)
        try:
            reply = wire.parse(e.get("resp_text") or "")
        except wire.AnswerError as err:
            host.error = True
            host.ended = f"seq {e.get('seq')}: {err}: the rollout ends with an error"
            raise HostEnd(host.ended) from None
        out = wire.to_fausth(reply)
        if attempts:
            out["attempts"] = attempts
        return reply, out

    logs, complete, attempt = [], True, 0
    while attempt < 3:
        host = Rollout(h, question, model_answer, dtools.Tools(world, service))
        rep.add(f"attempt {attempt + 1}:")
        problem = ""
        try:
            log = run(h, host)
            reason = run_end(log)
            logs.append(log)
        except dtools.World as e:
            reason, problem = "world", f"world log: {e}"
        except Exception as e:  # noqa: BLE001
            reason, problem = "error", f"{type(e).__name__}: {e}"
        rep.add(*tally.lines)
        tally.lines.clear()
        if reason == "stop":
            rep.add("  the copy ends where the rollout does (a reply without calls)")
        elif reason == "harness_end":
            rep.add(f"  the copy ends where the rollout does ({end_text(logs[-1])})")
        elif reason == "host_end" and (host.ended or stream.ended):
            rep.add(f"  the copy ends where the recording does: {host.ended or stream.ended}")
            if stream.ended:
                complete = False
        else:
            tally.problem(f"  run stopped ({reason}){': ' + problem if problem else ''}")
            rep.add(tally.lines.pop())
            complete = False
            break
        attempt += 1
        if not host.error or stream.ended or not stream.left():
            break
    if stream.left():
        tally.problem(f"not replayed: {stream.left()} chat request(s)")
        rep.add(tally.lines.pop())
    left = world.left()
    if left and complete:
        tally.problem(f"world log entries the copy never used: {left}")
        rep.add(tally.lines.pop())
    if stream.resent:
        rep.add(f"{stream.resent} request(s) sent again after a failed answer")
    more = "".join(lg.text() for lg in logs[1:])
    return replays.finish(rep, tally, complete, stream.expected, lines, "DR Tulu 2", opt, logs[0] if logs else None,
                          what="chat requests", more_log=more)


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    h = load_harness(HARNESS)
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=SDK_RETRIES + 1, statuses={lives.NO_ANSWER, 408, 409, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: min(8.0, 0.5 * 2 ** n))
    model = cli.model_id(opt.model)

    class Refuse:
        def search(self, args):
            if opt.no_tools:
                return "Tools are disabled in this smoke test."
            raise RuntimeError("Mouseion's runner doesn't run the search service here.")
        webterminal = search

    def model_answer(host: Rollout, request: dict[str, Any]):
        b = wire.dumps(wire.body(request, model, wire.SAMPLING, host.extras))
        reply = wire.parse(lives.post(url, b, headers, retry=retry, timeout=3600))
        return reply, wire.to_fausth(reply)

    return lives.finish(run(h, Rollout(h, cli.task(opt.task), model_answer, Refuse())), opt.log)


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=lambda p: p.add_argument("--world"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
