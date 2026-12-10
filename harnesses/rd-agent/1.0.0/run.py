"""R&D-Agent 1.0.0's bare runner: the Fausth engine (harness.yaml, one run per chat call) plus R&D-Agent's data
science loop around it (rd_loop.py, rd_text.py).

    run.py replay <recording.jsonl> --world <mouseion-world.jsonl> [--tokens F] [--report F] [--log F]
    run.py live ...   (never run: needs R&D-Agent's code environment; runs/2026-12-10-rd-agent-rec1/ runs R&D-Agent)

replay walks one trial of the recording run (runs/2026-12-10-rd-agent-rec1/): `rdagent data_science --competition
<task> --loop-n <n>`. The world log answers everything that isn't a model request (rd_loop.World). R&D-Agent runs one
step at a time (multi_proc_n 1, step_semaphore 1), so the copy's requests, chat and embeddings, must be the recorded
ones in seq order: token-identical when each is the recorded one (JSON and bytes) and none is left; wire-identical
when, besides, the whole sequence (method, path, body) is the recording's and each chat request went out once
(`x-stainless-retry-count: 0`: LiteLLM's max_retries=0).

One engine run is one `_try_create_chat_completion_or_embedding` loop of a chat call (up to 10 tries, each with up
to 6 continuations): the pre_request hook `prompt` gives the messages, the post_response hook `reply` continues,
parses, validates and retries as R&D-Agent's backend does. Retries above it (build_cls_from_json_with_retry's 5,
wait_retry's 11, the coder's 5) are new runs.

Ported from R&D-Agent (rdagent 1.0.0, MIT License, Copyright (c) Microsoft Corporation).
"""
from __future__ import annotations

import argparse
import copy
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

from fausth.engine import run  # noqa: E402
from mouseion_lib import cli, compare, recording, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import rd_loop as rl  # noqa: E402
import rd_text as rt  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
MAX_RETRY = 10
CONTINUE_N = 6
CONTINUE_FAIL = f"Failed to continue the conversation after {CONTINUE_N} retries."
RETRY_FAIL = f"Failed to create chat completion after {MAX_RETRY} retries."


# ---------------------------------------------------------------- the recorded requests

class Pool:
    """The recorded requests (chat and embeddings), in seq order: R&D-Agent sends one at a time."""

    def __init__(self, entries: list[dict[str, Any]], tally: compare.Tally, notes: list[str]) -> None:
        self.items = entries
        self.i = 0
        self.tally, self.notes = tally, notes
        self.sent: list[tuple[str, str, str]] = []
        self.wire_problems: list[str] = []

    def next(self, path: str, b: dict[str, Any], label: str) -> dict[str, Any] | None:
        text = wire.dumps(b)
        self.sent.append(("POST", path, text))
        if self.i >= len(self.items):
            self.notes.append(f"{label}: the copy sends a request past the recording's end")
            return None
        e = self.items[self.i]
        self.i += 1
        seq = int(e.get("seq") or 0)
        if not e["url_path"].endswith(path):
            self.tally.problem(f"{label}: the copy sends {path}; the recording's seq {seq} is {e['url_path']}")
            return e
        self.tally.compare(f"{label} (seq {seq})", b, text, e["body"], e["req_text"])
        if path.endswith("/chat/completions"):
            rc = wire.headers(e).get("x-stainless-retry-count")
            if rc is not None and str(rc) != "0":
                self.wire_problems.append(f"{label} (seq {seq}): x-stainless-retry-count {rc}; LiteLLM sends chat "
                                          "requests with max_retries=0")
        return e

    def left(self) -> list[dict[str, Any]]:
        return self.items[self.i:]


# ---------------------------------------------------------------- one chat call: one engine run

class Chat(Host):
    """build_messages_and_create_chat_completion → _try_create_chat_completion_or_embedding (10 tries) →
    _create_chat_completion_auto_continue (6 continuations, JSON parse, target validation)."""

    def __init__(self, label: str, system: str | None, user: str, json_mode: bool, target: str | None,
                 send: Any, default_system: str) -> None:
        super().__init__(label, {"CALL": label})
        self.label = label
        self.base = [{"role": "system", "text": system if system is not None else default_system},
                     {"role": "user", "text": user}]
        self.json_mode, self.target, self._send = json_mode, target, send
        self.add_json = False
        self.tries = 0
        self.result: str | None = None
        self.failure: str | None = None
        self.requests = 0
        self._fresh()

    def _fresh(self) -> None:
        """One _create_chat_completion_auto_continue: deepcopy of the messages, the JSON hint once."""
        self.messages = copy.deepcopy(self.base)
        if self.json_mode and self.add_json:
            for m in self.messages[::-1]:
                m["text"] = m["text"] + "\nPlease respond in json format."
                if m["role"] == "system":
                    break
        self.all_response = ""
        self.continuations = 0
        self.entry: dict[str, Any] | None = None

    def _failed(self, why: str, *, json_hint: bool = False) -> dict[str, Any]:
        """An exception in one try: the flag, the count, a fresh try or the RuntimeError."""
        if json_hint:
            self.add_json = True
        self.tries += 1
        if self.tries >= MAX_RETRY:
            self.failure = f"RuntimeError: {RETRY_FAIL} (last: {why})"
            return decision("end", text=self.failure)
        self._fresh()
        return decision("retry")

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "rd_prompt":
            system = self.messages[0]["text"]
            return decision("replace_context", system=system,
                            messages=[{"role": m["role"], "text": m["text"]} for m in self.messages[1:]])
        if id == "rd_reply":
            e = self.entry
            if e is None:
                self.failure = "the recording ends"
                return decision("end", text=self.failure)
            kind, why = wire.outcome(e)
            if kind != "ok":
                return self._failed(why)
            content, finish, _ = wire.stream_reply(e)
            self.all_response += content
            if finish == "length":
                self.continuations += 1
                if self.continuations >= CONTINUE_N:
                    return self._failed(f"RuntimeError: {CONTINUE_FAIL}")
                self.messages.append({"role": "assistant", "text": content})
                return decision("retry")
            out = self.all_response
            if self.json_mode or self.target:
                try:
                    if self.continuations:
                        # the parts of a reply cut at the length limit, joined: the engine reads one reply
                        out = rt.json_parse(out, self.add_json)
                    else:
                        # JSONParser as the engine's lenient reply check (the file's `reply_check`)
                        out = rt.checked_json(input["reply"], self.add_json)
                except rt.JSONDecodeFailure as ex:
                    return self._failed(f"JSONDecodeError: {ex.message}", json_hint=ex.has_json_hint)
                if self.target:
                    try:
                        rt.validate_target(out, self.target)
                    except rt.ValidationFailed as ex:
                        return self._failed(f"ValidationError: {ex}")
            self.result = out
            return ALLOW
        return {"ok": False, "error": f"unknown binding {id}"}

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        self.requests += 1
        e = self._send(request, self.requests)
        self.entry = e
        if e is None:
            return {"text": "", "failure": "the recording ends"}
        kind, why = wire.outcome(e)
        if kind != "ok":
            return {"text": "", "failure": why}
        content, finish, reasoning = wire.stream_reply(e)
        return {"text": content, "reasoning": reasoning, "finish_reason": finish}


class LLM:
    """APIBackend for the loop: chat calls through the engine, embeddings through the host."""

    def __init__(self, h: dict[str, Any], pool: Pool, cfg: wire.WireConfig, default_system: str,
                 rep: verdict.Report) -> None:
        self.h, self.pool, self.cfg, self.default_system, self.rep = h, pool, cfg, default_system, rep
        self.logs: list[Any] = []
        self.calls = 0
        self.embeds = 0

    def chat(self, system: str | None, user: str, json_mode: bool = False, target: str | None = None,
             label: str = "") -> str:
        self.calls += 1
        n = self.calls

        def send(request: dict[str, Any], k: int) -> dict[str, Any] | None:
            b = wire.body(request, self.cfg)
            return self.pool.next("/chat/completions", b, f"call {n} {label}" + (f" request {k}" if k > 1 else ""))
        host = Chat(label, system, user, json_mode, target, send, self.default_system)
        log = run(self.h, host)
        self.logs.append(log)
        if host.tries:
            self.rep.add(f"  call {n} {label}: {host.tries} failed tr{'y' if host.tries == 1 else 'ies'} before "
                         f"{'the answer' if host.result is not None else 'it raises'}")
        if host.failure:
            raise rl.LLMFailed(f"{label}: {host.failure}")
        if host.result is None:
            raise rl.LLMFailed(f"{label}: the run ended without a reply ({run_end(log)})")
        return host.result

    def embed(self, inputs: list[str], label: str) -> list[list[float]]:
        """create_embedding inside _try_create_chat_completion_or_embedding (the SDK's resends below it)."""
        self.embeds += 1
        b = wire.embedding_body(inputs, self.cfg)
        tries = 0
        while True:
            e = self.pool.next("/embeddings", b, f"embedding {self.embeds} ({label})")
            if e is None:
                raise rl.LLMFailed(f"{label}: the recording ends")
            kind, why = wire.embedding_outcome(e, len(inputs))
            if kind == "ok":
                return wire.embeddings(e)
            if kind == "resend":
                self.pool.notes.append(f"  seq {e.get('seq')}: {why}: the OpenAI SDK sends the embedding again "
                                       "(not checked against its retry count: gap)")
                continue
            tries += 1
            if tries >= MAX_RETRY:
                raise rl.LLMFailed(f"{label}: {RETRY_FAIL}")


def distance(loop: rl.Loop, source: list[str], target: list[str]) -> list[list[float]]:
    """calculate_embedding_distance_between_str_list: one request for source + target, normalised dot products
    (numpy; NOTES.md: summation order)."""
    logged = loop.world.embed(source, target)
    if not source or not target:
        if logged is not None and logged["distance"] != [[]]:
            raise rl.OrderMismatch(f"embedding similarities: R&D-Agent's {logged['distance']}, the copy's [[]]")
        return [[]]
    emb = loop.llm.embed(source + target, "distance")
    s, t = emb[:len(source)], emb[len(source):]

    def norm(v: list[float]) -> list[float]:
        n = math.sqrt(sum(x * x for x in v))
        return [x / n for x in v]
    s, t = [norm(v) for v in s], [norm(v) for v in t]
    out = [[sum(a * b for a, b in zip(x, y)) for y in t] for x in s]
    if logged is not None:
        d = logged["distance"]
        if len(d) != len(out) or any(len(r) != len(q) or any(abs(a - b) > 1e-9 for a, b in zip(r, q))
                                     for r, q in zip(d, out)):
            raise rl.OrderMismatch(f"embedding similarities: R&D-Agent's {d}, the copy's {out}")
        out = d                        # numpy's own sums decide the order (gap: summation order)
    return out


# ---------------------------------------------------------------- replay

class Logs:
    def __init__(self, logs: list[Any]) -> None:
        self.logs = logs

    def text(self) -> str:
        return "".join(log.text() for log in self.logs)


def tasks_fallback(competition: str) -> str:
    """A world log without the `description` entry (the smoke's): the task's description.md as make_tasks.py wrote
    it (runs/2026-12-10-rd-agent-rec1/task-descriptions.json; tasks.json pins its sha256)."""
    run_dir = HERE.parents[2] / "runs" / "2026-12-10-rd-agent-rec1"
    texts = json.loads((run_dir / "task-descriptions.json").read_text("utf-8"))
    pins = {t["name"]: t["files"]["description.md"] for t in json.loads((run_dir / "tasks.json").read_text("utf-8"))}
    if competition not in texts or hashlib.sha256(texts[competition].encode()).hexdigest() != pins.get(competition):
        raise rl.NotCovered(f"no pinned description for {competition!r}")
    return texts[competition]


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <mouseion-world.jsonl> (the launcher's log of the same trial)")
    h = load_harness(HARNESS)
    lines = sorted(recording.read_lines(path), key=lambda e: int(e.get("seq") or 0))
    chats = recording.requests(lines, suffix="/chat/completions")
    embs = recording.requests(lines, suffix="/embeddings")
    entries = sorted(chats + embs, key=lambda e: int(e.get("seq") or 0))
    world = rl.World(opt.world, getattr(opt, "tokens", None))
    llm_s = world.start["settings"]["LLM_SETTINGS"]
    rep = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                         f"lines: {len(lines)}; chat requests: {len(chats)}; embedding requests: {len(embs)}; "
                         f"argv: {' '.join(world.start['argv'][1:])}")
    req = h.get("request") or {}
    if (llm_s["chat_temperature"], llm_s["reasoning_effort"]) != (req.get("temperature"), req.get("reasoning_effort")):
        raise SystemExit(f"the recording's temperature and effort ({llm_s['chat_temperature']}, "
                         f"{llm_s['reasoning_effort']}) aren't harness.yaml's request ({req.get('temperature')}, "
                         f"{req.get('reasoning_effort')})")
    if llm_s["chat_max_tokens"] is not None or not llm_s["chat_stream"]:
        raise SystemExit("the copy rebuilds streamed chat without max_tokens")
    cfg = wire.WireConfig(model=llm_s["chat_model"].removeprefix("openai/"), temperature=llm_s["chat_temperature"],
                          reasoning_effort=llm_s["reasoning_effort"],
                          embedding_model=llm_s["embedding_model"].removeprefix("openai/"))
    tally = compare.Tally("rd-agent", lines=rep.lines)
    notes: list[str] = []
    pool = Pool(entries, tally, notes)
    llm = LLM(h, pool, cfg, llm_s["default_system_prompt"], rep)
    templates = rt.Templates(hook_with(h, "prompt"))
    complete = True
    error = None
    loop = None
    try:
        loop = rl.Loop(world, templates, llm, rep, tasks_fallback)
        loop.distance = lambda s, t: distance(loop, s, t)   # type: ignore[attr-defined]
        loop.run_loops()
    except (rl.LLMFailed, rl.FormatError, ValueError, TypeError, KeyError) as ex:
        if os.environ.get("RD_DEBUG"):
            raise
        error = f"{type(ex).__name__}: {ex}"
    except (rl.NotCovered, rl.OrderMismatch) as ex:
        tally.problem(f"not covered: {type(ex).__name__}: {ex}")
        complete = False
    rep.add(*notes)
    end = world.end
    if error and "the recording ends" in error:
        rep.add(f"the recording ends inside a call ({error[:160]}): R&D-Agent's later tries never reached the proxy")
        complete = False
    if end is None:
        rep.add("the world log has no `end`: the trial was cut off")
        complete = False
    elif complete:
        werr = end.get("error")
        if error and not werr:
            tally.problem(f"the copy's run raises ({error}); R&D-Agent's ended without an error")
        elif error:
            rep.add(f"R&D-Agent's run raises as the copy's does: {str(werr)[:200]} (the copy: {error[:160]})")
        elif werr:
            tally.problem(f"R&D-Agent's run raised ({str(werr)[:200]}); the copy's didn't")
    elif end.get("error"):
        rep.add(f"R&D-Agent's run ended with: {str(end['error'])[:200]}")
    rep.add(f"loops: {loop.loops_done if loop else 0}; chat calls: {llm.calls}; embedding calls: {llm.embeds}; "
            f"requests: {pool.i} of {len(entries)}")
    left = pool.left()
    if left and complete:
        tally.problem(f"not replayed: {len(left)} recorded request(s) (seq "
                      f"{', '.join(str(e.get('seq')) for e in left[:10])}{'…' if len(left) > 10 else ''})")
    if complete and loop is not None and (wl := world.left()):
        tally.problem(f"world log entries the copy didn't use: {'; '.join(wl)}")
    for w in pool.wire_problems:
        rep.add(f"wire: {w}")
    rep.add(verdict.token(tally.problems, complete, tally.same_bytes, tally.compared, what="requests"))
    recorded = [("POST", "/" + e["url_path"].split("/v1/", 1)[-1], e["req_text"]) for e in entries]
    mine = [(m, "/" + p.lstrip("/"), t) for m, p, t in pool.sent]
    if not complete:
        mine = mine[:len(recorded)]    # the requests past the recording's end (its world log says how it ended)
    ok, wl_ = verdict.wire_sequence(mine, recorded, complete, "R&D-Agent")
    if pool.wire_problems and ok:
        wl_ = ["NOT WIRE-IDENTICAL: " + pool.wire_problems[0]]
        ok = False
    rep.add(*wl_)
    cli.write_log(getattr(opt, "log", None), Logs(llm.logs) if llm.logs else None)
    return rep.finish(tally.problems == 0 and ok, getattr(opt, "report", None))


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    raise SystemExit("live needs R&D-Agent's code environment (Docker, the data, the workspaces): run "
                     "runs/2026-12-10-rd-agent-rec1/mouseion_rd-agent.py, which is R&D-Agent itself")


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")
    p.add_argument("--tokens", help="token counts for a world log without them (the smoke's: NOTES.md)")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, replay_options=replay_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
