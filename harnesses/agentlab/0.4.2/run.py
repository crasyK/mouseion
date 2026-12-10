#!/usr/bin/env python3
"""Bare runner for the AgentLab 0.4.2 rebuild (GenericAgent, AGENT_4o's flags on BrowserGym's MiniWoB++):
harness.yaml (+ step.yaml) on Fausth's Python engine, the step's host values (texts.py), the observation's
serialization and the reply's parse in a side Python with BrowserGym's libraries (side.py), AgentLab's wire through
the OpenAI SDK (wire.py).

    run.py replay <recording.jsonl> --world <world.jsonl> [--side-python PY] [--report FILE] [--log FILE]
    run.py live --task <text> --base-url <url> --model <id> [--key-env NAME] [--side-python PY] [--log FILE]
                --no-tools

replay checks a recording of AgentLab made by Mouseion's proxy (proxy/README.md) together with the world log the
run wrapper wrote (runs/2026-12-10-agentlab-rec1/run_task.py): every observation as BrowserGym's environment handed
it to AgentLab (the browser's raw DOM snapshot and accessibility tree, the element properties, the focused element,
the last action's error), and every environment step's outcome. The copy serializes each observation itself (the
AXTree and pruned HTML texts, BrowserGym's code in side.py), builds every step's message, parses every reply, checks
each action against the one the environment ran, and compares every request with the recorded one:
  - token-identical: every chat-completions request equals AgentLab's, JSON-normalised, and the report says which
    are also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), re-sends included, equals
    the recorded one. AgentLab sends nothing but chat completions.
--side-python (else $MOUSEION_AGENTLAB_PYTHON, else data/side/bin/python next to this file; checks/side-python.sh
makes it) names a Python with beautifulsoup4, lxml and pyparsing at the image's versions. Without one the copy takes
the serialized texts and the parse results from the world log (what AgentLab's own code made) and the report says
so. Exit 0 when both verdicts hold.

live runs one step for real with --no-tools only: the world is a fixed empty page, not a browser (Mouseion's
runners never drive a browser). Never run in Mouseion's checks.

Ported from AgentLab 0.4.2 and BrowserGym 0.14.3 (Apache License 2.0, Copyright 2024 ServiceNow).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402
from mouseion_lib.harness import ALLOW, decision, end_text, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import texts  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
PARTS = ("instructions", "goal", "main", "abstract", "concrete")   # step.yaml: the content parts, in order
# GenericAgent's prompt budget: min(flags.max_prompt_tokens 40,000, max_total_tokens 128,000, max_input_tokens
# 100,000), less the system prompt's tokens + 1 (fit_tokens; cl100k_base, gpt-4's encoding, since the model's own
# tokenizer isn't found offline: 60 tokens, checks/parse_check.py asks AgentLab). A prompt of at most that many UTF-8
# bytes has at most that many tokens and is sent whole; a longer one would need the count (not covered: MiniWoB's
# prompts are far below).
PROMPT_BUDGET = 40_000 - (60 + 1)
COVERED_FLAGS = {"use_html": True, "use_ax_tree": True, "use_tabs": False, "use_focused_element": True,
                 "use_error_logs": True, "use_history": True, "use_past_error_logs": False,
                 "use_action_history": True, "use_think_history": False, "use_diff": False,
                 "html_type": "pruned_html", "use_screenshot": False, "use_som": False}


def side_python(opt: Any) -> str | None:
    p = getattr(opt, "side_python", None) or os.environ.get("MOUSEION_AGENTLAB_PYTHON")
    if p:
        return p
    d = HERE / "data" / "side" / "bin" / "python"
    return str(d) if d.exists() else None


class Side:
    """side.py in a Python with BrowserGym's libraries."""

    def __init__(self, python: str) -> None:
        self.python = python

    def _call(self, args: list[str], data: Any = None) -> Any:
        res = subprocess.run([self.python, "-I", str(HERE / "side.py"), *args], capture_output=True, text=True,
                             input=None if data is None else json.dumps(data), check=False)
        if res.returncode != 0:
            raise SystemExit(f"side.py {args[0]} failed in {self.python}: {res.stderr.strip()[-400:]}")
        return json.loads(res.stdout)

    def versions(self) -> dict[str, str]:
        return self._call(["versions"])

    def batch(self, items: list[dict[str, Any]]) -> list[Any]:
        return self._call(["batch"], items) if items else []


class Unported(Exception):
    pass


# ---------------------------------------------------------------- GenericAgent's episode, around the engine

class Agent(Host):
    """GenericAgent's state (obs history, actions, the step's tries) and the bindings of the file's hooks. A replay
    host and a live host give it the world: `observation(n)` (the serialized observation n), `parse(text)`,
    `execute(action)` (whether the episode is done after it)."""

    def __init__(self, h: dict[str, Any]) -> None:
        super().__init__("(the task: the page's goal; never shown, the step message replaces it)")
        self.h = h
        self.max_retry = hook_with(h, "reply")["max_retry"]
        self.actions: list[str] = []
        self.step = 0
        self.tries = 0
        self.fresh = True          # the next request is a step's first
        self.ended = ""            # why the episode is over (the next pre_request ends the run)
        self.died = ""             # where AgentLab's step raises
        self.vals: dict[str, str] | None = None
        self.notes: list[str] = []
        self.message: dict[str, Any] = {}

    # -- what the world answers
    def observation(self, n: int) -> dict[str, Any]: ...
    def parse(self, text: Any) -> dict[str, Any]: ...
    def execute(self, action: str) -> bool: ...

    def host_values(self) -> dict[str, Any]:
        if self.vals is None:
            o = self.observation(self.step)
            try:
                self.vals = texts.values(goal=o["goal_object"], html=o["pruned_html"], axtree=o["axtree_txt"],
                                         focused=o.get("focused_element_bid") or "",
                                         error=o.get("last_action_error") or "", actions=self.actions)
            except texts.AgentLabCrash as e:
                self.died = str(e)
                raise HostEnd(f"AgentLab's step raises building the prompt: {e}") from None
            prompt = "\n".join(texts.fill(hook_with(self.h, "step")[k], self.vals) for k in PARTS)
            if len(prompt.encode("utf-8")) > PROMPT_BUDGET:
                raise Unported(f"step {self.step}: a prompt of {len(prompt.encode('utf-8'))} bytes may need "
                               "fit_tokens' shrinking (not rebuilt)")
        return self.vals

    def on_step(self, inp: dict[str, Any]) -> dict[str, Any]:
        if self.ended:
            return decision("end", text=self.ended)
        if not self.fresh:
            return ALLOW
        self.fresh, self.tries = False, 0
        w = inp["with"]
        msgs = [{"role": "user", "text": w[PARTS[0]]}, *({"role": "user", "text": w[k], "join": "parts"} for k in PARTS[1:])]
        return decision("replace_context", messages=msgs)

    def on_reply(self, inp: dict[str, Any]) -> dict[str, Any]:
        self.tries += 1
        content = self.message.get("content")
        p = self.parse(content)
        if "exception" in p:
            self.died = p["exception"]
            return decision("end", text=f"AgentLab's step raises parsing the reply: {p['exception']}")
        if "error" in p:
            if self.tries < self.max_retry:
                self.notes.append(f"  step {self.step}: parse error (try {self.tries}): {p['error'].splitlines()[0]}")
                return decision("retry", keep_reply=True, text=p["error"], wrap=False)
            self.notes.append(f"  step {self.step}: parse error {self.tries} times: no action, the episode ends")
            return decision("end", text=f"retry() gave up after {self.tries} replies: the agent returns no action")
        action = p["result"]["action"]
        if action is None:
            self.notes.append(f"  step {self.step}: the action is None: the episode ends")
            return decision("end", text="the agent returned the action None")
        self.actions.append(action)
        return decision("retry", call={"tool": "act", "input": {"action": action}})

    def act(self, action: str) -> dict[str, Any]:
        """The tool `act`'s binding: the environment's step (the call the reply's `retry` asks for)."""
        done = self.execute(action)
        self.notes.append(f"  step {self.step}: {action!r}{' (episode done)' if done else ''}")
        if done and not self.ended:
            self.ended = f"the episode is done after step {self.step}"
        self.step += 1
        self.fresh, self.vals = True, None
        return {"ok": True, "result": "done" if done else "ok"}

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "al_step":
            return self.on_step(input)
        if id == "al_reply":
            return self.on_reply(input)
        if id == "act":
            return self.act(input["action"])
        raise HostEnd(f"no binding {id}")


# ---------------------------------------------------------------- replay

class World:
    """The run wrapper's world log."""

    def __init__(self, path: str) -> None:
        es = [json.loads(x) for x in Path(path).read_text("utf-8").splitlines() if x.strip()]
        self.header = next((e for e in es if e["kind"] == "header"), None)
        if self.header is None:
            raise SystemExit("the world log has no header")
        self.obs = [e for e in es if e["kind"] == "obs"]
        self.env = [e for e in es if e["kind"] == "env"]
        self.parses = [e for e in es if e["kind"] == "parse"]
        self.end = next((e for e in es if e["kind"] == "end"), None)
        self.k_env = 1 if self.env and self.env[0].get("op") == "reset" else 0
        self.k_parse = 0


class Replay(Agent):
    def __init__(self, path: str, opt: argparse.Namespace) -> None:
        self.world = World(opt.world)
        hd = self.world.header
        flags = hd["flags"]["obs"]
        for k, v in COVERED_FLAGS.items():
            if flags.get(k) != v:
                raise SystemExit(f"flags.obs.{k}={flags.get(k)!r}: the rebuild covers {v!r}")
        self.flags = flags
        cma = hd["chat_model_args"]
        self.cfg = wire.WireConfig(model=cma["model_name"], temperature=cma["temperature"],
                                   max_tokens=cma["max_new_tokens"])
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        super().__init__(load_harness(HARNESS))
        if hd.get("max_retry") != self.max_retry:
            raise SystemExit(f"max_retry {hd.get('max_retry')} (the file says {self.max_retry})")
        py = side_python(opt)
        self.side = Side(py) if py else None
        self.report = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                                     f"lines: {len(self.lines)}; chat requests: {len(self.chats)}; observations: "
                                     f"{len(self.world.obs)}; environment steps: {len(self.world.env) - self.world.k_env}")
        self.tally = compare.Tally("agentlab", lines=self.report.lines)
        self.stream = replays.Stream(
            self.chats, self.tally, resend_note="the SDK or ChatModel sends the same request again",
            label=lambda n, e: f"request {n} (seq {e['seq']}, step {self.step}, try {self.tries + 1})",
            answered=lambda e: wire.answered(e.get("status"), e.get("resp_text")))
        self.taken: list[str] = []
        self.serial: list[dict[str, str]] = []
        self.parsed: list[Any] = []
        self.prepare()

    def prepare(self) -> None:
        """Every observation serialized and every recorded reply parsed in one side call (or taken from the log)."""
        replies = []
        for e in self.chats:
            if wire.answered(e.get("status"), e.get("resp_text")):
                replies.append(wire.message(e["resp_text"]).get("content"))
        if self.side is None:
            self.serial = [o["texts"] for o in self.world.obs]
            self.taken.append("the observations' texts (AXTree, pruned HTML) and the replies' parses from the world "
                              "log (no side Python)")
            return
        items = [{"op": "serialize", "obs": o, "flags": self.flags} for o in self.world.obs]
        items += [{"op": "parse", "text": t} for t in replies]
        out = self.side.batch(items)
        self.serial = out[:len(self.world.obs)]
        self.parsed = out[len(self.world.obs):]
        for i, (mine, o) in enumerate(zip(self.serial, self.world.obs)):
            for k in ("axtree_txt", "pruned_html"):
                if mine[k] != o["texts"][k]:
                    self.tally.problem(f"observation {i}: the copy's {k} differs from AgentLab's")
        self.notes.append(f"  {len(self.serial)} observation(s) serialized by the copy (side.py) and checked against "
                          "AgentLab's own texts")

    def observation(self, n: int) -> dict[str, Any]:
        if n >= len(self.world.obs):
            raise HostEnd(f"the world log has no observation {n}")
        return {**self.world.obs[n], **self.serial[n]}

    def parse(self, text: Any) -> dict[str, Any]:
        logged = self.world.parses[self.world.k_parse] if self.world.k_parse < len(self.world.parses) else None
        self.world.k_parse += 1
        theirs = None
        if logged is not None:
            theirs = ({"result": logged["result"]} if "result" in logged else
                      {"error": logged["error"]} if "error" in logged else {"exception": logged["exception"]})
        if self.side is None:
            if theirs is None:
                raise HostEnd("the world log has no further parse")
            return theirs
        n = self.world.k_parse - 1
        mine = self.parsed[n] if n < len(self.parsed) else {"exception": "no reply text"}
        if theirs is not None and mine != theirs and not ("exception" in mine and "exception" in theirs):
            self.tally.problem(f"reply {n + 1}: the copy parses {json.dumps(mine)[:200]}, AgentLab "
                               f"{json.dumps(theirs)[:200]}")
        return mine

    def execute(self, action: str) -> bool:
        w = self.world
        if w.k_env >= len(w.env):
            raise HostEnd("the world log has no further environment step")
        e = w.env[w.k_env]
        w.k_env += 1
        if e.get("action") != action:
            self.tally.problem(f"step {self.step}: the copy's action {action!r} differs from the environment's "
                               f"{e.get('action')!r}")
        if "exception" in e:
            self.died = e["exception"]
            raise HostEnd(f"the environment raises: {e['exception']}")
        if e.get("terminated") or e.get("truncated"):
            self.ended = (f"the episode is done ({'terminated' if e.get('terminated') else 'truncated'}, reward "
                          f"{e.get('reward')})")
            return True
        return False

    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        b = wire.body(request, self.cfg)
        e, attempts = self.stream.send(b, wire.dumps(b))
        if not wire.answered(e.get("status"), e.get("resp_text")):
            raise HostEnd(f"the recording ends without an answer AgentLab reads (seq {e['seq']})")
        self.message = wire.message(e["resp_text"])
        return {**wire.to_fausth(self.message), **({"attempts": attempts} if attempts else {})}


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <world.jsonl> (the run wrapper's log of the same trial)")
    r = Replay(path, opt)
    rep, t = r.report, r.tally
    hd = r.world.header
    rep.add(f"task {hd['task_name']} seed {hd['seed']}, max_steps {hd['max_steps']}; model {r.cfg.model}, temperature "
            f"{r.cfg.temperature}, max_completion_tokens {r.cfg.max_tokens}",
            f"side Python: {json.dumps(r.side.versions()) if r.side else '(none: texts and parses come from the run)'}")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except HostEnd as e:
        reason = "host_end"
        r.stream.ended = r.stream.ended or str(e)
    except Unported as e:
        reason = f"not rebuilt: {e}"
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    rep.add(*r.notes)
    if r.taken:
        rep.add("taken from the run, not rebuilt: " + "; ".join(r.taken))
    end = r.world.end or {}
    their_err = end.get("err_msg") or end.get("error") or ""
    summary = end.get("summary") or {}
    if reason == "harness_end" and not r.died:
        complete = True
        rep.add(f"the copy ends where AgentLab's episode does (harness_end): {end_text(log)}; AgentLab: "
                f"{summary.get('n_steps')} step(s), reward {summary.get('cum_reward')}, terminated "
                f"{summary.get('terminated')}, truncated {summary.get('truncated')}")
        if their_err:
            t.problem(f"AgentLab's run ended with an error the copy doesn't predict: {their_err.splitlines()[0]}")
    elif r.died:
        complete = bool(their_err) and r.died.split(":")[0] in their_err
        rep.add(f"the copy ends where AgentLab's step raises: {r.died}; AgentLab: {their_err.splitlines()[-1] if their_err else '(no error)'}")
        if not complete:
            t.problem("AgentLab's run ended otherwise")
    elif reason == "host_end":
        complete = False
        rep.add(f"the copy ends where the recording does: {r.stream.ended}")
    else:
        complete = False
        t.problem(f"run stopped ({reason})")
    if r.stream.left():
        t.problem(f"not replayed: {r.stream.left()} chat request(s)")
    if complete and r.world.k_env < len(r.world.env):
        t.problem(f"not replayed: {len(r.world.env) - r.world.k_env} environment step(s) of the world log")
    if r.stream.resent:
        rep.add(f"{r.stream.resent} request(s) sent again after a failed answer")
    return replays.finish(rep, t, complete, r.stream.expected, r.lines, "agentlab", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

EMPTY_PAGE = {"goal_object": [], "pruned_html": "<head>\n</head>\n", "axtree_txt": "RootWebArea ''",
              "focused_element_bid": "", "last_action_error": ""}


def live(opt: argparse.Namespace) -> int:
    if not opt.no_tools:
        raise SystemExit("live runs only with --no-tools: Mouseion's runners never drive a browser")
    h = load_harness(HARNESS)
    cfg = wire.WireConfig(model=cli.model_id(opt.model, prefix=""))
    py = side_python(opt)
    side = Side(py) if py else None
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    retry = lives.Retry(tries=3, statuses={lives.NO_ANSWER, 408, 409, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: 0.5 * 2 ** n)
    goal = [{"type": "text", "text": cli.task(opt.task)}]

    class Live(Agent):
        def observation(self, n: int) -> dict[str, Any]:
            return {**EMPTY_PAGE, "goal_object": goal}

        def parse(self, text: Any) -> dict[str, Any]:
            if side is None:
                raise SystemExit("live needs --side-python (the parse is BrowserGym's)")
            return side.batch([{"op": "parse", "text": text}])[0]

        def execute(self, action: str) -> bool:
            return True   # one step: the fixed page has nothing to act on

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            b = wire.body(request, cfg)
            self.message = wire.message(lives.post(url, wire.dumps(b), headers, retry=retry, timeout=600))
            return wire.to_fausth(self.message)

    return lives.finish(run(h, Live(h)), opt.log)


def options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--side-python")


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, key_env="VLLM_API_KEY", options=options,
                    replay_options=replay_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
