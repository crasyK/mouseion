"""One browser-use 1.0.12 trial as a user script runs it, plus Mouseion's world log.

    python /opt/mouseion/run_task.py <task name>        (the image's entrypoint; record-browser-use.sh runs it)

The run is the documented library call, with the user's settings for this entry:

    agent = Agent(task, llm=ChatOpenAI(MODEL, base_url=OPENAI_BASE_URL, api_key=OPENAI_API_KEY),
                  browser=Browser('chromium', headless=True), use_vision=False, workspace='/out/workspace')
    result = await agent.run(max_steps=MAX_STEPS)        # timeout: the default 1700 s
    await agent.close()

(`reasoning_effort=EFFORT` is added to ChatOpenAI only when EFFORT is set; by default browser-use sends none.) The
browser is the image's Chromium (BH_CHROME_PATH), started by browser-use itself; the pages come from serve_miniwob.py
on 127.0.0.1:8000, which this script starts first. ANONYMIZED_TELEMETRY=false, BROWSER_USE_NO_UPDATE_CHECK=1 and
BROWSER_USE_AUTO_LOGIN=false are the image's environment.

Around browser-use's own functions, observers that change no argument, return value or order (decision 32: the
replay needs the world's raw answers, not the model text made of them), writing /out/world.jsonl:

  {"header": {...}}  the run's settings and the image's facts the copy needs: browser_use, installed (the worker's
                     INSTALLED traceback prefixes), max_output_chars, cell_timeout_s, max_steps, timeout_s, workspace,
                     use_vision, judge, max_context_chars, compact_at_tokens, model, effort, task
  {"n", "op", "code", "timeout", "raw_stdout", "exc", "error_text", "value", "images", "timed_out",
   "worker_exited", "reattach", "output_file", "worker": {...}, "final": {...}}
                     each REPL call (Repl.call: `exec` for python(), `eval` for finish_from_repl): the cell's whole
                     captured output (its cells/NNNN.txt as the worker left it), the raw traceback lines (from the
                     worker tap, worker_site/sitecustomize.py), the worker's one-line error forms, the value, the
                     images (type and size), timeout or worker exit, the reattach note; `worker` is the worker's answer
                     as sent (output, error, error_type) and `final` what Repl.call returned (output, error), so a
                     replay can check its own clip and filter against them
  {"op": "deliver", "files": {name: exists}}
                     each check_delivery: for every linked file name in the result, whether it exists in the workspace
                     or its downloads/ (the copy's placeholder_or_missing asks this)

Also /out/connects.jsonl: every socket connect of this process to anything but the loopback and the recording proxy
(refused; with the image's settings there should be none), /out/result.json (status, text, success, steps, usage,
judgement, error), /out/rewards.jsonl (the page's reward, serve_miniwob.py) and /out/tap/ (the worker's logs).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("MOUSEION_OUT", "/out"))
WORLD = OUT / "world.jsonl"
PROXY_HOST = os.environ.get("MOUSEION_PROXY_HOST", "192.0.2.1")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _write(path: Path, entry: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=repr) + "\n")


# ---------------------------------------------------------------- the network: loopback and the proxy only

def guard() -> None:
    orig, orig_ex = socket.socket.connect, socket.socket.connect_ex

    def allowed(sock, addr) -> bool:
        if sock.family == getattr(socket, "AF_UNIX", None):
            return True
        host = addr[0] if isinstance(addr, tuple) else str(addr)
        return host in LOOPBACK or host == PROXY_HOST

    def connect(self, addr):
        if not allowed(self, addr):
            _write(OUT / "connects.jsonl", {"ts": time.time(), "addr": repr(addr)})
            raise ConnectionRefusedError(f"mouseion: offline trial, {addr!r} refused")
        return orig(self, addr)

    def connect_ex(self, addr):
        if not allowed(self, addr):
            _write(OUT / "connects.jsonl", {"ts": time.time(), "addr": repr(addr), "ex": True})
            return 111  # ECONNREFUSED
        return orig_ex(self, addr)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex


# ---------------------------------------------------------------- the world log (parent side)

def install_tap(header: dict, repl_cls=None) -> None:
    """repl_cls: the class to tap (browser-use's Repl; check_tap.py passes bu_side's scripted one)."""
    from browser_use.agent import loop
    from browser_use.repl import session as repl_session
    from browser_use.repl import worker

    header = {"browser_use": "1.0.12", "installed": sorted(worker.INSTALLED),
              "max_output_chars": repl_session.MAX_OUTPUT_CHARS, **header}
    WORLD.write_text(json.dumps({"header": header}, ensure_ascii=False) + "\n", encoding="utf-8")
    tap_dir = OUT / "tap"
    Repl = repl_cls or repl_session.Repl
    raw_call, outer_call = Repl._call, Repl.call
    last: dict = {}

    async def _call(self, op, code, timeout):
        msg = await raw_call(self, op, code, timeout)
        last["msg"] = {k: msg.get(k) for k in ("n", "output", "error", "error_type", "value", "output_file")}
        last["images"] = [{"media_type": i.get("media_type"), "bytes": len(base64.b64decode(i.get("data") or "")),
                           "sha256": hashlib.sha256(base64.b64decode(i.get("data") or "")).hexdigest()}
                          for i in msg.get("images") or []]
        last["n"], last["op"], last["code"], last["timeout"] = self.n, op, code, timeout
        return msg

    def _exc_for(n):
        p = tap_dir / "exc.jsonl"
        if not p.exists():
            return None
        found = None
        for line in p.read_text("utf-8").splitlines():
            e = json.loads(line)
            if e.get("n") == n:
                found = e["lines"]
        return found

    async def call(self, op, code, timeout):
        last.clear()
        r = await outer_call(self, op, code, timeout)
        if not last:
            return r
        w = last["msg"]
        n, etype = last["n"], w.get("error_type")
        timed_out, exited = etype == "CellTimeout", etype == "WorkerExited"
        out_file = Path(w.get("output_file") or self.state / "cells" / f"{n:04d}.txt")
        try:
            raw = out_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            raw = None
        exc = None if timed_out or exited else _exc_for(n)
        error_text = w.get("error") if (w.get("error") is not None and exc is None and not timed_out and not exited) else None
        reattach = None
        final_error = r.get("error")
        if final_error and w.get("error") and final_error != w["error"] and final_error.startswith(w["error"]):
            note = final_error[len(w["error"]):]
            if note.startswith("\n[The browser was stopped and a new one started"):
                reattach = "new"
            elif note.startswith("\n[browser-use started the daemon again"):
                reattach = "same"
            elif note.startswith("\n[") and note.endswith(". Finish with what you have.]"):
                reattach = note[2:-len(". Finish with what you have.]")]
            else:
                reattach = {"unknown": note}
        _write(WORLD, {"n": n, "op": last["op"], "code": last["code"], "timeout": last["timeout"],
                       "raw_stdout": raw, "exc": exc, "error_text": error_text, "value": w.get("value"),
                       "images": last["images"], "timed_out": timed_out, "worker_exited": exited,
                       "reattach": reattach, "output_file": str(out_file),
                       "worker": {k: w.get(k) for k in ("output", "error", "error_type")},
                       "final": {"output": r.get("output"), "error": r.get("error")}})
        return r

    Repl._call, Repl.call = _call, call

    check = loop.check_delivery

    def check_delivery(ctx, value):
        import re
        try:
            text = loop.as_text(value)
            ws = ctx.deps.repl.workspace
            names = sorted({t.split("#")[0] for t in loop.LINK.findall(text) + loop.FILE.findall(text)
                            if not re.match(r"^([a-z][\w+.-]*:|#|//)", t, re.I)})
            _write(WORLD, {"op": "deliver", "files": {t: any((d / t).exists() for d in (ws, ws / "downloads"))
                                                      for t in names}})
        except Exception as e:  # noqa: BLE001 - the tap never changes the run
            _write(WORLD, {"op": "deliver", "tap_error": repr(e)})
        return check(ctx, value)

    loop.check_delivery = check_delivery


# ---------------------------------------------------------------- the trial

def start_pages() -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-I", str(HERE / "serve_miniwob.py"), "/opt/miniwob/html",
                          str(HERE / "smoke.html"), str(OUT / "rewards.jsonl"), "8000"],
                         stdout=subprocess.DEVNULL, stderr=(OUT / "serve.log").open("ab"))
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", 8000), timeout=0.2).close()
            return p
        except OSError:
            time.sleep(0.1)
    raise SystemExit("the page server did not start")


async def trial(task: dict, max_steps: int) -> None:
    from browser_use import Agent, Browser, ChatOpenAI

    model = os.environ.get("MOUSEION_MODEL", "kit.glm-5.3-flash")
    effort = os.environ.get("EFFORT") or None
    llm_kwargs = {"reasoning_effort": effort} if effort else {}
    llm = ChatOpenAI(model, base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"], **llm_kwargs)
    agent = Agent(task["task"], llm=llm, browser=Browser("chromium", headless=True), use_vision=False,
                  workspace=str(OUT / "workspace"))
    install_tap({"cell_timeout_s": 120, "max_steps": max_steps, "timeout_s": 1700, "workspace": str(agent.workspace),
                 "use_vision": agent.use_vision, "judge": agent.judge, "max_context_chars": agent.max_context_chars,
                 "compact_at_tokens": None, "model": model, "effort": effort, "task": task["name"]})
    result = None
    try:
        result = await agent.run(max_steps=max_steps)
    finally:
        try:
            await agent.close()
        finally:
            if result is not None:
                j = result.judgement
                (OUT / "result.json").write_text(json.dumps({
                    "status": result.status, "text": result.text, "success": result.success, "steps": result.steps,
                    "duration_s": result.duration_s, "usage": dict(result.usage), "cost_usd": result.cost_usd,
                    "error": result.error, "judgement": j.model_dump() if j is not None else None,
                }, indent=1, ensure_ascii=False, default=repr), encoding="utf-8")


def main() -> int:
    name = sys.argv[1]
    tasks = {t["name"]: t for t in json.loads((HERE / "tasks.json").read_text("utf-8"))}
    task = tasks[name]
    max_steps = int(os.environ.get("MAX_STEPS", "25"))
    OUT.mkdir(parents=True, exist_ok=True)
    guard()
    pages = start_pages()
    try:
        asyncio.run(trial(task, max_steps))
    finally:
        pages.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
