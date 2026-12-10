#!/usr/bin/env python3
"""Bare runner for the AIDE ML 0.2.2 rebuild: harness.yaml (+ node.yaml) on Fausth's Python engine, AIDE's tree
search and its reading of replies in the host (tree.py), the steps that need AIDE's own Python and libraries in a
side process (world.py), AIDE's wire through the OpenAI SDK (wire.py).

    run.py replay <recording.jsonl> --world <mouseion-world.jsonl> [--data DIR] [--aide-python PY]
                  [--report FILE] [--log FILE]
    run.py live --task <goal> --base-url <url> --model <id> [--key-env NAME] [--data DIR] [--aide-python PY]
                [--log FILE] [--no-tools]

replay checks a recording of the original AIDE made by Mouseion's proxy (proxy/README.md) together with the world
log its launcher wrote (runs/2026-12-10-aide-rec1/mouseion_aide.py): the task and settings as AIDE parsed them,
`random`'s state before every step, the workspace's files, and every script's run as the sandbox answered it. The
copy makes its own search choices from those states, rebuilds the model text of every execution (the time line, the
join, the 5,100-character trim) and compares every request it builds with the recorded one:
  - token-identical: every chat-completions request equals AIDE's, JSON-normalised, and the report says which are
    also the same bytes;
  - wire-identical: the copy's whole request sequence (method, path after /r/<id>, body), re-sends included, equals
    the recorded one. AIDE sends nothing but chat completions.
--aide-python (or $MOUSEION_AIDE_PYTHON) names a Python with AIDE's own versions of black, pandas, numpy, genson and
humanize (runs/2026-12-10-aide-rec1/requirements-lock-py310.txt) in which world.py rebuilds the code taken from each
reply and, with --data (the task's data directory), the data preview. Without it the copy takes the formatted code
from the world log (the code AIDE ran) and the preview from the recording's first request, and the report says so.
Exit 0 when both verdicts hold.

live runs a task for real. The sandbox is a stub that refuses: Mouseion's runners never execute model-written code.
Never run in Mouseion's checks.

Ported from AIDE ML 0.2.2 (MIT License, Copyright (c) 2024 Weco AI Ltd).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

from fausth.engine import HostEnd, run  # noqa: E402
from fausth.harness import fill_with  # noqa: E402
from mouseion_lib import cli, compare, live as lives, recording, replay as replays, verdict  # noqa: E402,F401
from mouseion_lib.harness import ALLOW, decision, end_text, hook_with, run_end  # noqa: E402
from mouseion_lib.harness import load as load_harness  # noqa: E402
from mouseion_lib.host import Host  # noqa: E402

import tree  # noqa: E402
import wire  # noqa: E402

HARNESS = HERE / "harness.yaml"
# The agent settings node.yaml's texts are made for (checks/build_yaml.py); a run with others isn't covered.
COVERED = {"k_fold_validation": 5, "expose_prediction": False, "data_preview": True}
REVIEW_REQUEST = {"tools": ["submit_review"], "tool_choice": "required"}


def load(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """harness.yaml with the search settings of the run's own config (agent.steps, agent.search) in the `node`
    hook's `with`, as AIDE's overrides set them."""
    h = load_harness(HARNESS)
    if cfg is not None:
        a = cfg["agent"]
        for k, v in COVERED.items():
            if a.get(k) != v:
                raise SystemExit(f"agent.{k}={a.get(k)!r}: node.yaml's texts are made for {v!r} (not covered)")
        w = hook_with(h, "node")
        w["steps"] = a["steps"]
        for k in ("num_drafts", "debug_prob", "max_debug_depth"):
            w[k] = a["search"][k]
    return h


def settings(h: dict[str, Any]) -> tree.Settings:
    w = hook_with(h, "node")
    return tree.Settings(steps=w["steps"], num_drafts=w["num_drafts"], debug_prob=w["debug_prob"],
                         max_debug_depth=w["max_debug_depth"])


class Side:
    """world.py in AIDE's own Python (gaps 4 and 7), or None."""

    def __init__(self, python: str | None) -> None:
        self.python = python

    def _call(self, args: list[str], data: Any = None) -> dict[str, Any]:
        res = subprocess.run([self.python, "-I", str(HERE / "world.py"), *args], capture_output=True, text=True,
                             input=None if data is None else json.dumps(data), check=False)
        if res.returncode != 0:
            raise SystemExit(f"world.py {args[0]} failed in {self.python}: {res.stderr.strip()[-400:]}")
        return json.loads(res.stdout)

    def versions(self) -> dict[str, str]:
        return self._call(["versions"])

    def extract(self, text: str) -> tuple[str, str]:
        out = self._call(["extract"], {"text": text})
        return out["code"], out["plan"]

    def preview(self, workspace: Path) -> str:
        return self._call(["preview", str(workspace)])["text"]


class Aide(Host):
    """AIDE's agent around the engine (gaps 1, 4-6): the journal, the search policy, what a reply means. `world`
    answers what AIDE gets from outside: `rng(n)`, `data_preview()`, `execute(node)`; `extract(text)` is the code
    and plan of a reply ((None, plan, nonempty) when the formatted code must come from elsewhere)."""

    def __init__(self, h: dict[str, Any], task_desc: Any, cfg: dict[str, Any]) -> None:
        self.task_md = tree.compile_md(task_desc, 2)
        super().__init__(None)   # `start: request`: the run asks for no user message
        self.h, self.s = h, settings(h)
        self.timeout = cfg["exec"]["timeout"]
        self.code_tries = hook_with(h, "reply")["code_tries"]
        self.wire = wire.WireConfig(model=cfg["agent"]["code"]["model"], temperature=cfg["agent"]["code"]["temp"])
        self.review_wire = wire.WireConfig(model=cfg["agent"]["feedback"]["model"],
                                           temperature=cfg["agent"]["feedback"]["temp"])
        self.j = tree.Journal()
        self.plan: dict[str, Any] | None = None
        self.node: tree.Node | None = None
        self.preview_md: str | None = None
        self.tries = 0
        self.message: dict[str, Any] = {}
        self.died = ""            # where AIDE's process would die (an `end` or the host's end)
        self.notes: list[str] = []
        self.ops: list[str] = []

    # -- what the world answers (replay and live differ)
    def rng(self, n: int) -> random.Random: ...
    def data_preview(self) -> str: ...
    def execute(self, node: tree.Node) -> None: ...
    def extract(self, text: str) -> tuple[str | None, str, bool]: ...

    # -- the search (pre_request hook `node`)
    def next_plan(self) -> dict[str, Any]:
        if len(self.j) >= self.s.steps:
            return {"op": "end"}
        rng = self.rng(len(self.j))
        if self.preview_md is None:
            self.preview_md = tree.compile_md(self.data_preview())
        op, parent = tree.search_policy(self.j, self.s, rng)
        p: dict[str, Any] = {"op": op, "parent": parent,
                             "memory": tree.compile_md(self.j.summary()) if op in ("draft", "improve") else ""}
        if op == "draft":
            p["packages"] = tree.packages(rng)
        self.tries = 0
        self.ops.append(op if parent is None else f"{op} of node {parent.step}")
        return p

    def host_values(self) -> dict[str, Any]:
        """Asked when the hook `node` fires: the next request is chosen then (gap 1)."""
        if self.plan is None:
            self.plan = self.next_plan()
        p, parent, node = self.plan, self.plan.get("parent"), self.node
        review = p["op"] == "review"
        return {"TASK": self.task_md, "MEMORY": p.get("memory", ""), "DATA_PREVIEW": self.preview_md or "",
                "PACKAGES": p.get("packages", ""), "TIMEOUT": tree.naturaldelta(self.timeout),
                "PARENT_CODE": parent.code if parent else "", "PARENT_OUTPUT": parent.term_out if parent else "",
                "NODE_CODE": node.code if review and node else "", "NODE_OUTPUT": node.term_out if review and node else ""}

    def on_node(self, inp: dict[str, Any]) -> dict[str, Any]:
        p = self.plan
        assert p is not None
        if p["op"] == "end":
            return decision("end", text=f"agent.steps reached: the journal holds {len(self.j)} nodes")
        return decision("replace_context", messages=[], system=inp["with"][p["op"]])

    # -- the replies (post_response hook `reply`)
    def on_reply(self, inp: dict[str, Any]) -> dict[str, Any]:
        p = self.plan
        assert p is not None
        if p["op"] == "review":
            return self.on_review(inp)
        content = self.message.get("content")
        if not isinstance(content, str):
            return self.die("TypeError: extract_code got no text (the reply's content is null)")
        code, plan_text, nonempty = self.extract(content)
        self.tries += 1
        if not (nonempty and plan_text):
            if self.tries < self.code_tries:
                self.notes.append(f"  plan + code extraction failed (try {self.tries}): AIDE sends the same request")
                return decision("retry")
            self.notes.append(f"  plan + code extraction failed {self.tries} times: AIDE keeps the reply as code")
            plan_text, code = "", content
        node = tree.Node(code=code if code is not None else "", plan=plan_text, parent=p["parent"])
        node.code_known = code is not None  # type: ignore[attr-defined]
        self.execute(node)
        self.node = node
        self.plan = {"op": "review"}
        return decision("retry", request=dict(REVIEW_REQUEST))

    def on_review(self, inp: dict[str, Any]) -> dict[str, Any]:
        node = self.node
        assert node is not None
        try:
            output, how = tree.review_output(self.message)
            tree.review(node, output)
            self.j.append(node)
            tree.after_append(self.j)
        except Exception as e:  # noqa: BLE001
            return self.die(f"{type(e).__name__}: {e}")
        self.plan, self.node = None, None
        calls = inp["reply"].get("tool_calls") or []
        if len(calls) > 1 and calls[0].get("call_id"):
            return decision("modify", calls=[{"call_id": calls[0]["call_id"], "tool": calls[0]["tool"]}])
        return ALLOW

    def die(self, why: str) -> dict[str, Any]:
        self.died = why
        return decision("end", text=f"AIDE's process dies here: {why}")

    def call(self, id: str, input: Any) -> dict[str, Any]:
        if id == "aide_node":
            return self.on_node(input)
        if id == "aide_reply":
            return self.on_reply(input)
        if id == "submit_review":   # the journal took the node in on_review; the result is never shown
            return {"ok": True, "result": "review recorded"}
        return {"ok": False, "error": f"unknown binding {id}"}


# ---------------------------------------------------------------- replay

class World:
    """The launcher's world log (runs/2026-12-10-aide-rec1/mouseion_aide.py)."""

    def __init__(self, path: str) -> None:
        self.entries = [json.loads(x) for x in Path(path).read_text("utf-8").splitlines() if x.strip()]
        self.steps = {e["node"]: e for e in self.entries if e["kind"] == "step"}
        self.execs = [e for e in self.entries if e["kind"] == "exec"]
        self.workspace = next((e for e in self.entries if e["kind"] == "workspace"), None)
        self.end = next((e for e in self.entries if e["kind"] == "end"), None)
        first = self.steps.get(0)
        if first is None or "cfg" not in first:
            raise SystemExit("the world log has no first step with the task and settings")
        self.task_desc, self.cfg = first["task_desc"], first["cfg"]
        self.k = 0

    def next_exec(self) -> dict[str, Any] | None:
        if self.k >= len(self.execs):
            return None
        self.k += 1
        return self.execs[self.k - 1]


def files_of(root: Path) -> list[dict[str, Any]]:
    import hashlib
    return [{"path": str(p.relative_to(root)), "size": p.stat().st_size,
             "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(root.rglob("*")) if p.is_file()]


class Replay(Aide):
    def __init__(self, path: str, opt: argparse.Namespace) -> None:
        self.world = World(opt.world)
        self.lines = recording.read_lines(path)
        self.chats = recording.requests(self.lines, suffix="/chat/completions")
        if not self.chats:
            raise SystemExit("no chat-completions request in the recording")
        super().__init__(load(self.world.cfg), self.world.task_desc, self.world.cfg)
        self.side = Side(opt.aide_python) if opt.aide_python else None
        self.data = Path(opt.data) if opt.data else None
        self.report = verdict.Report(f"recording: {path}", f"world log: {opt.world}",
                                     f"lines: {len(self.lines)}; chat requests: {len(self.chats)}; "
                                     f"executions: {len(self.world.execs)}")
        self.tally = compare.Tally("aide", lines=self.report.lines)
        self.stream = replays.Stream(
            self.chats, self.tally, resend_note="AIDE's backoff sends the same request again",
            label=lambda n, e: f"request {n} (seq {e['seq']}, {self.op_label()})",
            answered=lambda e: recording.answered(e) or (
                not recording.incomplete(e) and not wire.retried(int(e.get("status") or 0))))
        self.taken: list[str] = []

    def op_label(self) -> str:
        p = self.plan or {}
        if p.get("op") == "review":
            return "review"
        parent = p.get("parent")
        return p.get("op", "?") + (f" of node {parent.step}" if parent is not None else "")

    # -- the world
    def rng(self, n: int) -> random.Random:
        st = self.world.steps.get(n)
        if st is None:
            raise HostEnd(f"the world log has no step {n} (AIDE's run ended before it)")
        return tree.rng_from(st["random_state"])

    def data_preview(self) -> str:
        if self.side and self.data:
            with tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                (ws / "input").mkdir()
                (ws / "working").mkdir()
                for f in self.data.iterdir():   # copy_data: True; the run's data holds no archives to extract
                    (shutil.copytree if f.is_dir() else shutil.copyfile)(f, ws / "input" / f.name)
                if self.world.workspace and files_of(ws) != self.world.workspace["files"]:
                    self.tally.problem("the data directory differs from the workspace the world log lists")
                text = self.side.preview(ws)
            self.notes.append("  data preview: rebuilt by world.py from the task's data")
            return text
        # From the recording's first request (a draft: the preview is its last section)
        w = hook_with(self.h, "node")
        sentinel = "\x00PREVIEW\x00"
        vals = {**self.host_values_for_draft(), "DATA_PREVIEW": sentinel}
        before = fill_with(self.h, {"draft": w["draft"]}, vals)["draft"].split(sentinel)[0]
        text = self.chats[0]["body"]["messages"][0]["content"]
        if not text.startswith(before):
            raise SystemExit("the recording's first request is not AIDE's draft text")
        self.taken.append("data preview (from the recording's first request)")
        return text[len(before):].removesuffix("\n")

    def host_values_for_draft(self) -> dict[str, Any]:
        p = self.plan or {}
        return {"TASK": self.task_md, "MEMORY": "\n", "DATA_PREVIEW": "", "PACKAGES": p.get("packages", ""),
                "TIMEOUT": tree.naturaldelta(self.timeout), "PARENT_CODE": "", "PARENT_OUTPUT": "", "NODE_CODE": "",
                "NODE_OUTPUT": ""}

    def next_plan(self) -> dict[str, Any]:
        # The data preview of the first step is read after the draft's packages are drawn (it uses them when it
        # comes from the recording); AIDE makes it before the search policy, which draws nothing for it.
        if self.preview_md is None and len(self.j) < self.s.steps:
            rng = self.rng(len(self.j))
            op, parent = tree.search_policy(self.j, self.s, rng)
            self.plan = {"op": op, "parent": parent, "packages": tree.packages(rng) if op == "draft" else ""}
            self.preview_md = tree.compile_md(self.data_preview())
            self.plan = None
        return super().next_plan()

    def extract(self, text: str) -> tuple[str | None, str, bool]:
        if self.side:
            code, plan = self.side.extract(text)
            return code, plan, bool(code)
        plan = tree.extract_text_up_to_code(text)
        blocks = [b for b in tree.code_blocks(text) if valid_python(b)]
        nonempty = not (not blocks or (len(blocks) == 1 and blocks[0].strip(" \t") == "" and "\n" not in blocks[0]))
        return None, plan, nonempty

    def execute(self, node: tree.Node) -> None:
        e = self.world.next_exec()
        if e is None:
            raise HostEnd("the world log has no further execution: AIDE's run ended before it")
        if not getattr(node, "code_known", True):
            node.code = e["code"]
            if "formatted code (from the world log: the code AIDE ran)" not in self.taken:
                self.taken.append("formatted code (from the world log: the code AIDE ran)")
        elif node.code != e["code"]:
            self.tally.problem(f"execution {self.world.k}: the copy's code differs from the code AIDE ran")
        out = list(e["term_out"])
        line = tree.time_line(e["exec_time"], self.timeout, e["exc_type"])
        if not out or out[-1] != line:
            self.tally.problem(f"execution {self.world.k}: the time line {line!r} differs from AIDE's "
                               f"{out[-1] if out else None!r}")
        node.term_out_raw = out[:-1] + [line]
        node.exec_time, node.exc_type = e["exec_time"], e["exc_type"]
        trimmed = len("".join(node.term_out_raw)) > 5100
        self.notes.append(f"  execution {self.world.k}: {e['exc_type'] or 'ok'}, {len(out) - 1} chunk(s)"
                          f"{', trimmed' if trimmed else ''}")

    # -- the model
    def model(self, request: dict[str, Any]) -> dict[str, Any]:
        review = bool(request.get("tools"))
        cfg = self.review_wire if review else self.wire
        b = wire.body(request, cfg)
        e, attempts = self.stream.send(b, wire.dumps(b))
        status = int(e.get("status") or 0)
        if status != 200 and review and wire.falls_back(status, e.get("resp_text") or ""):
            attempts.append(f"seq {e['seq']}: HTTP 400 naming tools; AIDE sends the request again without them")
            self.notes.append("  HTTP 400 naming tools: AIDE sends the review again without tools and tool_choice")
            b = wire.body(request, cfg, fallback=True)
            e, more = self.stream.send(b, wire.dumps(b))
            attempts += more
            status = int(e.get("status") or 0)
        if status != 200:
            self.died = f"{wire.status_error(status, e.get('resp_text') or '')} (query raises)"
            raise HostEnd(f"AIDE's process dies here: {self.died}")
        try:
            self.message = wire.message(e["resp_text"])
        except Exception as ex:  # noqa: BLE001
            self.died = f"{type(ex).__name__}: {ex}"
            raise HostEnd(f"AIDE's process dies here: {self.died}") from None
        return {**wire.to_fausth(self.message), **({"attempts": attempts} if attempts else {})}


def same_death(mine: str, theirs: str | None) -> bool:
    """Whether AIDE's process ended as the copy says it dies: the same exception class (messages differ between
    Python versions), or for an HTTP error the SDK's "Error code: <status>"."""
    if not theirs:
        return False
    if mine.startswith("Error code"):
        return mine.split(" -")[0].split(" (")[0] in theirs
    return theirs.split(":")[0] == mine.split(":")[0]


def valid_python(code: str) -> bool:
    try:
        compile(code, "<string>", "exec")
        return True
    except SyntaxError:
        return False


def replay(path: str, opt: argparse.Namespace) -> int:
    if not opt.world:
        raise SystemExit("replay needs --world <mouseion-world.jsonl> (the launcher's log of the same run)")
    r = Replay(path, opt)
    rep, t = r.report, r.tally
    cfg = r.world.cfg
    side = r.side.versions() if r.side else None
    rep.add(f"settings: steps {r.s.steps}, num_drafts {r.s.num_drafts}, debug_prob {r.s.debug_prob}, "
            f"max_debug_depth {r.s.max_debug_depth}, exec.timeout {r.timeout}; code {cfg['agent']['code']}, "
            f"feedback {cfg['agent']['feedback']}",
            f"AIDE's Python for world.py: {json.dumps(side) if side else '(none: texts that need it come from the run)'}")
    log = None
    try:
        log = run(r.h, r)
        reason = run_end(log)
    except Exception as e:  # noqa: BLE001
        reason = f"error: {type(e).__name__}: {e}"
    rep.add(*r.notes)
    rep.add(f"search: {', '.join(r.ops)}")
    if r.taken:
        rep.add("taken from the run, not rebuilt: " + "; ".join(r.taken))
    world_end = (r.world.end or {}).get("error")
    ended = r.stream.ended
    if reason == "harness_end" and not r.died:
        complete = True
        rep.add(f"the copy ends where AIDE's run does (harness_end): {end_text(log)}")
        if world_end:
            t.problem(f"AIDE's run ended with an error the copy doesn't predict: {world_end}")
    elif r.died:
        # AIDE's process dies after this reply (or this answer); the world log says how it ended
        complete = same_death(r.died, world_end)
        rep.add(f"the copy ends where AIDE's process dies: {r.died}; AIDE's world log: {world_end or '(no end entry)'}")
        if world_end and not complete:
            t.problem(f"AIDE died otherwise: {world_end}")
    elif reason == "host_end":
        complete = False
        rep.add(f"the copy ends where the recording does: {ended or 'the world log ends'}")
    else:
        complete = False
        t.problem(f"run stopped ({reason}){': ' + ended if ended else ''}")
    if r.stream.left():
        t.problem(f"not replayed: {r.stream.left()} chat request(s)")
    if r.world.k < len(r.world.execs) and complete:
        t.problem(f"not replayed: {len(r.world.execs) - r.world.k} execution(s) of the world log")
    if r.stream.resent:
        rep.add(f"{r.stream.resent} request(s) sent again after a failed answer")
    return replays.finish(rep, t, complete, r.stream.expected, r.lines, "aide", opt, log, what="chat requests")


# ---------------------------------------------------------------- live (never run in Mouseion's checks)

def live(opt: argparse.Namespace) -> int:
    h = load()
    a = {"code": {"model": cli.model_id(opt.model), "temp": 0.5}, "feedback": {"model": cli.model_id(opt.model),
                                                                                  "temp": 0.5}}
    cfg = {"agent": a, "exec": {"timeout": 300}}
    side = Side(opt.aide_python) if opt.aide_python else None
    url = opt.base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get(opt.key_env, '')}"}
    # backoff_create: retried without end on 429, >= 500 and no answer; waits grow 1.5x up to 60 s (full jitter)
    retry = lives.Retry(tries=1_000_000, statuses={lives.NO_ANSWER, 429} | lives.SERVER_ERRORS,
                        wait=lambda n: min(60.0, 1.5 * 2 ** n) * random.random())

    class Live(Aide):
        def rng(self, n: int) -> random.Random:
            return random._inst  # type: ignore[attr-defined]  # AIDE's global, unseeded `random`

        def data_preview(self) -> str:
            if not (side and opt.data):
                return ""
            with tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                shutil.copytree(opt.data, ws / "input")
                (ws / "working").mkdir()
                return side.preview(ws)

        def extract(self, text: str) -> tuple[str | None, str, bool]:
            if side:
                code, plan = side.extract(text)
                return code, plan, bool(code)
            blocks = [b for b in tree.code_blocks(text) if valid_python(b)]
            code = "\n\n".join(blocks)
            return code, tree.extract_text_up_to_code(text), bool(code)

        def execute(self, node: tree.Node) -> None:
            # Mouseion never runs model-written code: the sandbox refuses (not AIDE's behaviour)
            node.term_out_raw = ["Mouseion's runner does not execute model-written code.\n",
                                 tree.time_line(0, self.timeout, None)]
            node.exec_time, node.exc_type = 0.0, "RuntimeError" if not opt.no_tools else None

        def model(self, request: dict[str, Any]) -> dict[str, Any]:
            review = bool(request.get("tools"))
            b = wire.body(request, self.review_wire if review else self.wire)
            self.message = wire.message(lives.post(url, wire.dumps(b), headers, retry=retry, timeout=600))
            return wire.to_fausth(self.message)

    return lives.finish(run(h, Live(h, {"Task goal": opt.task}, cfg)), opt.log)


def options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--aide-python", default=os.environ.get("MOUSEION_AIDE_PYTHON"))
    p.add_argument("--data")


def replay_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--world")


def main(argv: list[str]) -> int:
    return cli.main(argv, __doc__, replay, live, effort="", options=options, replay_options=replay_options)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
