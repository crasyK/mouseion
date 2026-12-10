"""Reference bytes from browser-use 1.0.12's own code, for the rebuild's static check. No request leaves the process,
no browser starts and no model-written code runs:

    <bu venv>/bin/python -I checks/bu_side.py <scratch dir> <scenario.json> <out dir>

(run from outside the browser-use venv's tree; `-I` keeps the scenario's directory off sys.path). Every non-Unix
socket connect raises (each attempt is logged to meta.json); ANONYMIZED_TELEMETRY=false.

browser-use is driven as `Agent(task, llm=ChatOpenAI(model, base_url=…, api_key=…), browser=Browser('chromium'),
use_vision=False, …).run(max_steps=…, timeout=…)` builds it, minus the two things that need a browser:
- `Agent._build()` runs as shipped (model resolution, profile, settings, system prompt, capabilities);
- the browser start and the REPL worker are skipped: a `Repl` subclass answers each cell from the scenario's `cells`,
  formatted by the worker's own functions (`clip`, the `INSTALLED` traceback filter) and the parent's own `Repl.call`
  (redaction, after_cell), so what the harness does with a raw cell result is browser-use's code;
- `loop.run()` (the Pydantic AI agent loop with BrowserLoop, Compaction, Recording) and `Agent._judge()` run as shipped.
- httpx2's transport records each request and answers from the scenario's `answers` (Chat Completions bodies, or
  {"status": n, "body": …}).

Writes <out dir>/requests.json (method, url, headers, body), req<n>.bin, meta.json (result, judgement, connects),
world.jsonl (the raw cell results as the run wrapper's tap writes them) and recording.jsonl (the recording proxy's
format, proxy/README.md), for run.py replay.
"""
import json
import os
import socket
import sys
import sysconfig
from pathlib import Path

SCRATCH, SCENARIO, OUT = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text("utf-8")), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
attempts: list[str] = []
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig_connect(self, addr)
    attempts.append(repr(addr))
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect
for d in ("home", "ws"):
    (SCRATCH / d).mkdir(parents=True, exist_ok=True)
os.environ.update({"HOME": str(SCRATCH / "home"), "ANONYMIZED_TELEMETRY": "false", "BROWSER_USE_SETUP_LOGGING": "false",
                   "BROWSER_USE_AUTO_LOGIN": "false"})
for k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "BROWSER_USE_API_KEY"):
    os.environ.pop(k, None)
os.chdir(SCRATCH)

import asyncio  # noqa: E402
import base64  # noqa: E402

import httpx2  # noqa: E402

from browser_use import Agent, Browser, ChatOpenAI  # noqa: E402
from browser_use.agent import loop  # noqa: E402
from browser_use.agent.loop import Session  # noqa: E402
from browser_use.repl import session as repl_session  # noqa: E402
from browser_use.repl import worker  # noqa: E402
from browser_use.repl.session import Repl, clip  # noqa: E402
from browser_use.telemetry.recorder import RunRecorder  # noqa: E402
from browser_use.agent import judge as judge_mod  # noqa: E402
from browser_use.agent import prompt as prompt_mod  # noqa: E402
from browser_use.repl import session as session_mod  # noqa: E402

seen, answers, recording, world = [], list(SCENARIO["answers"]), [], []
clock = [1796000000.0]


async def _handle(self, request):
    body = await request.aread()
    seen.append({"method": request.method, "url": str(request.url), "headers": dict(request.headers),
                 "body": body.decode("utf-8")})
    a = answers.pop(0) if answers else {"status": 500, "body": {"error": {"message": "scenario exhausted"}}}
    if "status" not in a:
        a = {"status": 200, "body": a}
    text = a["body"] if isinstance(a["body"], str) else json.dumps(a["body"], separators=(",", ":"), ensure_ascii=False)
    path = request.url.path.split("/v1", 1)[1] if "/v1" in request.url.path else request.url.path
    clock[0] += 7.5
    recording.append({"seq": len(recording) + 1, "ts": clock[0], "method": request.method, "path": path,
                      "url_path": "/v1" + path, "req_headers": {k: v for k, v in request.headers.items()
                                                               if k.lower() != "authorization"},
                      "req_text": body.decode("utf-8"), "status": a["status"],
                      "resp_headers": {"content-type": "application/json"}, "resp_text": text,
                      "ttfb_s": 1.0, "latency_s": 1.0})
    return httpx2.Response(a["status"], headers={"content-type": "application/json"}, content=text.encode("utf-8"),
                           request=request)


httpx2.AsyncHTTPTransport.handle_async_request = _handle

CELLS = list(SCENARIO.get("cells", []))
DUE: list[int] = []  # Compaction._due's character count (projected history + instructions), one per agent request
_orig_chars = loop._chars


def _count_due(self, s, request_context):
    params = request_context.model_request_parameters
    system = sum(len(p.content) for p in params.instruction_parts or [])
    DUE.append(_orig_chars(loop._projected(s, request_context.messages)) + system)
    return _orig_due(self, s, request_context)


_orig_due = loop.Compaction._due
loop.Compaction._due = _count_due


class ScriptedRepl(Repl):
    """The parent's Repl with the worker replaced: each cell's raw result comes from the scenario."""

    async def start(self) -> None:  # no worker process
        self.loop = asyncio.get_running_loop()

    async def close(self) -> None:
        pass

    async def _call(self, op, code, timeout):
        self.n += 1
        n = self.n
        c = CELLS.pop(0) if CELLS else {"stdout": ""}
        exc = None
        out_path = self.state / "cells" / f"{n:04d}.txt"
        if c.get("timeout"):
            # the parent's own timeout branch (session.Repl._call), with the cell file as the worker left it
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(c.get("stdout", ""), encoding="utf-8")
            why = f"Cell timed out after {timeout:g}s"
            msg = {"output": clip(repl_session._head(out_path), out_path), "images": [], "output_file": str(out_path),
                   "value": None,
                   "error": f"{repl_session.RESTARTED.format(why=why)} Actions may already have happened; inspect before retrying.",
                   "error_type": "CellTimeout", "error_message": f"CellTimeout: {why}"}
        else:
            raw = c.get("stdout", "")
            exc = c.get("exc")  # traceback.format_exception lines, as the worker's _error gets them
            if exc is not None:  # {SITE}: this interpreter's site-packages, so the INSTALLED filter has a frame to drop
                exc = [line.replace("{SITE}", sysconfig.get_path("purelib")) for line in exc]
            error = None
            if exc is not None:
                keep = [exc[0]] + [line for line in exc[1:] if not line.lstrip().startswith(worker.INSTALLED)]
                error = "".join(keep).strip()
            if c.get("error_text") is not None:  # SystemExit, BrowserConnectionLost: the worker's one-line forms
                error = c["error_text"]
            images = [{"media_type": i.get("media_type", "image/png"),
                       "data": i.get("data") or base64.b64encode(b"\x89PNG fake").decode()} for i in c.get("images", [])]
            msg = {"type": "result", "n": n, "output": clip(raw, out_path), "error": error, "value": c.get("value"),
                   "images": images, "output_file": str(out_path), "error_type": c.get("error_type"),
                   "error_message": None, "stats": {}}
        world.append({"n": n, "op": op, "code": code, "timeout": timeout, "raw_stdout": c.get("stdout", ""),
                      "exc": exc, "error_text": c.get("error_text"), "value": c.get("value"),
                      "images": [{"media_type": i["media_type"], "bytes": len(base64.b64decode(i["data"]))}
                                 for i in msg["images"]],
                      "timed_out": bool(c.get("timeout")), "output_file": str(out_path)})
        return msg


async def main():
    s = SCENARIO
    llm = ChatOpenAI(s["model"], base_url=s["base_url"], api_key="sk-DUMMY", **s.get("llm_kwargs", {}))
    agent = Agent(s["task"], llm=llm, browser=Browser("chromium"), use_vision=s.get("use_vision", False),
                  workspace=str(SCRATCH / "ws"), **s.get("agent_kwargs", {}))
    agent._build()
    repl = ScriptedRepl(agent.workspace, {}, mode=agent.mode, secrets=agent.sensitive_data)
    (agent.workspace / ".browser-use").mkdir(parents=True, exist_ok=True)
    await repl.start()
    agent._repl = repl
    rec = RunRecorder(frozenset(), agent._model_name, False)
    session = Session(repl=repl, timeout_s=s.get("timeout", 1700), max_steps=s.get("max_steps", 100),
                      vision=agent.use_vision, rec=rec)
    result = await loop.run(agent._agent, agent.task, session, agent._model_ref)
    agent._history = session.messages
    agent._judge_prefix = (loop._projected(session, session.messages), session.request_params)
    agent._final_page = None
    await agent._judge(result)
    return result


result = asyncio.run(main())
for i, r in enumerate(seen, 1):
    (OUT / f"req{i}.bin").write_text(r["body"], encoding="utf-8")
(OUT / "requests.json").write_text(json.dumps(seen, indent=1, ensure_ascii=False), encoding="utf-8")
(OUT / "recording.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recording), "utf-8")
header = {"header": {"browser_use": "1.0.12", "installed": sorted(worker.INSTALLED),
                     "max_output_chars": session_mod.MAX_OUTPUT_CHARS, "cell_timeout_s": 120,
                     "max_steps": SCENARIO.get("max_steps", 100), "timeout_s": SCENARIO.get("timeout", 1700),
                     "workspace": str((SCRATCH / "ws").resolve()), "use_vision": SCENARIO.get("use_vision", False),
                     "judge": SCENARIO.get("agent_kwargs", {}).get("judge", True),
                     "max_context_chars": SCENARIO.get("agent_kwargs", {}).get("max_context_chars"),
                     "compact_at_tokens": SCENARIO.get("agent_kwargs", {}).get("compact_at_tokens")}}
(OUT / "world.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *world]), "utf-8")
texts = {"SYSTEM_PROMPT": prompt_mod.SYSTEM_PROMPT, "LOCAL_PROMPT": prompt_mod.LOCAL_PROMPT,
         "DELIVER_NOW": loop.DELIVER_NOW, "DELIVERY_REPAIR": loop.DELIVERY_REPAIR, "NOT_RUN": loop.NOT_RUN,
         "NO_TIME": loop.NO_TIME, "SUMMARY_SYSTEM": loop.SUMMARY_SYSTEM, "SUMMARY_PROMPT": loop.SUMMARY_PROMPT,
         "CHECKPOINT": loop.CHECKPOINT, "JUDGE_PROMPT": judge_mod.JUDGE_PROMPT, "CACHED_ASK": judge_mod.CACHED_ASK,
         "RESTARTED": session_mod.RESTARTED, "MAX_OUTPUT_CHARS": session_mod.MAX_OUTPUT_CHARS,
         "MAX_TRACE_CHARS": judge_mod.MAX_TRACE_CHARS, "MAX_PART_CHARS": judge_mod.MAX_PART_CHARS,
         "MAX_TASK_CHARS": judge_mod.MAX_TASK_CHARS}
(OUT / "texts.json").write_text(json.dumps(texts, indent=1, ensure_ascii=False), "utf-8")
meta = {"status": result.status, "text": result.text, "success": result.success, "steps": result.steps,
        "error": result.error, "usage": dict(result.usage),
        "judgement": result.judgement.model_dump() if result.judgement else None,
        "connect_attempts": attempts, "due_chars": DUE, "requests": len(seen), "cells_left": len(CELLS), "answers_left": len(answers)}
(OUT / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
print(json.dumps({k: meta[k] for k in ("status", "steps", "requests", "cells_left", "answers_left", "connect_attempts")}))
