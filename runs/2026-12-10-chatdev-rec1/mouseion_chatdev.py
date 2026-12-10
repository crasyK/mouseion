"""Mouseion's launcher for ChatDev 2.2.0 (OpenBMB/ChatDev tag v2.2.0, Apache-2.0): ChatDev's own CLI, `run.py`, on its
own software workflow `yaml_instance/ChatDev_v1.yaml`, with a world log beside it.

    MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl MOUSEION_MODEL=z-ai/glm-5.3-flash \
    BASE_URL=http://proxy:8789/r/<trial>/v1 API_KEY=<placeholder> python mouseion_chatdev.py <task name>

What it does, and nothing else:
1. Reads the task's prompt from tasks.json (MOUSEION_TASKS, default /opt/mouseion/tasks.json).
2. Writes the workflow with its nine agent nodes' `name: gpt-4o` set to MOUSEION_MODEL (the shipped file names OpenAI's
   model; ChatDev's own way to choose a model is this field) to /out/work/ChatDev_v1.yaml. Nothing else in it changes.
3. Runs ChatDev's `run.py` as its CLI does (`--path <that file> --name <task>`, the prompt on stdin), in ChatDev's
   folder, with `${BASE_URL}` and `${API_KEY}` from the environment as ChatDev's `.env` would give them.
4. Logs the world to MOUSEION_WORLD_LOG (JSON lines), where ChatDev's tool pack meets the machine:
   - `start`: the task, the prompt, the graph's output folder and code_workspace (ChatDev names them
     `WareHouse/<name>_<timestamp>`), the date;
   - `tool`: every function tool call at ToolManager._execute_function_tool (the node, the tool, the arguments as
     parsed, and the function's return value as JSON, or its exception's type and text);
   - `uv`: every subprocess the uv tools start (uv_related._run_uv_command's subprocess.run): the command, the
     timeout, and stdout, stderr and the exit code raw, or the timeout's partial output. The programs the model writes
     run here (`uv run`), so this is where their results enter ChatDev;
   - `node`: each node's start and end (GraphExecutor._execute_node), in the order ChatDev's threads ran them: the
     scheduler starts a layer's items together, so where two could go first this says which did;
   - `end`: ChatDev's final message, or the exception that ended the run.
The log is written by patches around those three functions; their arguments and results pass through unchanged.
"""
from __future__ import annotations

import datetime
import io
import base64
import json
import os
import runpy
import sys
import threading
import traceback
from pathlib import Path

ROOT = Path(os.environ.get("CHATDEV_ROOT", "/opt/chatdev"))
TASKS = Path(os.environ.get("MOUSEION_TASKS", "/opt/mouseion/tasks.json"))
WORLD = os.environ.get("MOUSEION_WORLD_LOG", "/out/mouseion-world.jsonl")
WORK = Path(os.environ.get("MOUSEION_WORK", "/out/work"))
LOCK = threading.Lock()


def log(kind: str, **fields) -> None:
    line = json.dumps({"kind": kind, "thread": threading.current_thread().name, **fields}, ensure_ascii=False)
    with LOCK, open(WORLD, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def as_json(value):
    """A return value as the log keeps it: itself when JSON holds it exactly, else its type and str()."""
    try:
        text = json.dumps(value, ensure_ascii=False)
        if json.loads(text) == value:
            return {"result": value}
    except (TypeError, ValueError):
        pass
    return {"result_type": f"{type(value).__module__}.{type(value).__qualname__}", "result_str": str(value)}


class LoggedSubprocess:
    """The `subprocess` module as uv_related sees it: run() logs its raw outcome."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def run(self, cmd, **kw):
        entry = {"cmd": list(cmd), "cwd": kw.get("cwd"), "timeout": kw.get("timeout"),
                 "env_overrides": None}
        env = kw.get("env")
        if env is not None:
            entry["env_overrides"] = {k: v for k, v in env.items() if os.environ.get(k) != v}
        try:
            done = self._real.run(cmd, **kw)
        except self._real.TimeoutExpired as exc:
            raw = {}
            for k, v in (("stdout", exc.stdout), ("stderr", exc.stderr)):
                if isinstance(v, (bytes, bytearray)):   # CPython's run() keeps the time-out's output as bytes
                    raw[k], raw[k + "_b64"] = None, base64.b64encode(bytes(v)).decode()
                else:
                    raw[k] = v
            log("uv", **entry, timed_out=True, **raw)
            raise
        except Exception as exc:  # FileNotFoundError when uv is missing
            log("uv", **entry, raised=f"{type(exc).__name__}: {exc}")
            raise
        log("uv", **entry, timed_out=False, stdout=done.stdout, stderr=done.stderr, returncode=done.returncode)
        return done


def patch_tools(current_node: dict) -> None:
    import subprocess
    from runtime.node.agent.tool import tool_manager as tm

    real = tm.ToolManager._execute_function_tool

    def execute(self, tool_name, arguments, config, tool_context=None):
        mgr = self._get_function_manager()
        func = mgr.get_function(tool_name)
        if func is not None and getattr(func, "__globals__", {}).get("subprocess") is subprocess:
            func.__globals__["subprocess"] = LoggedSubprocess(subprocess)
        node = (tool_context or {}).get("node_id")
        args = json.loads(json.dumps(arguments, ensure_ascii=False, default=str))
        try:
            result = real(self, tool_name, arguments, config, tool_context)
        except Exception as exc:
            log("tool", node=node, name=tool_name, arguments=args,
                error_type=f"{type(exc).__module__}.{type(exc).__qualname__}", error=str(exc))
            raise
        log("tool", node=node, name=tool_name, arguments=args, **as_json(result))
        return result

    tm.ToolManager._execute_function_tool = execute


def main() -> int:
    name = sys.argv[1]
    tasks = {t["name"]: t for t in json.loads(TASKS.read_text())}
    task = tasks[name]
    model = os.environ["MOUSEION_MODEL"]
    WORK.mkdir(parents=True, exist_ok=True)
    src = (ROOT / "yaml_instance" / "ChatDev_v1.yaml").read_text(encoding="utf-8")
    if src.count("name: gpt-4o") != 9:
        raise SystemExit("ChatDev_v1.yaml: expected nine `name: gpt-4o`")
    wf = WORK / "ChatDev_v1.yaml"
    wf.write_text(src.replace("name: gpt-4o", f"name: {model}"), encoding="utf-8")

    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    current: dict = {}
    patch_tools(current)

    from workflow import graph_context as gc
    real_init = gc.GraphContext.__init__

    def init(self, *a, **kw):
        real_init(self, *a, **kw)
        log("start", task=name, prompt=task["prompt"], model=model, graph=self.config.name,
            directory=str(self.directory), directory_resolved=str(Path(self.directory).resolve()),
            code_workspace=str((Path(self.directory) / "code_workspace").resolve()),
            date=datetime.datetime.now().astimezone().isoformat(), chatdev="2.2.0", pid=os.getpid())
    gc.GraphContext.__init__ = init

    from workflow import graph as wg
    real_exec = wg.GraphExecutor._execute_node

    def execute_node(self, node):
        log("node", event="start", node=node.id, type=node.node_type)
        try:
            return real_exec(self, node)
        finally:
            log("node", event="end", node=node.id)
    wg.GraphExecutor._execute_node = execute_node

    sys.argv = ["run.py", "--path", str(wf), "--name", name]
    sys.stdin = io.StringIO(task["prompt"] + "\n")
    try:
        g = runpy.run_path(str(ROOT / "run.py"), run_name="__main__")
    except SystemExit as e:
        log("end", exit=str(e.code))
        raise
    except BaseException as e:
        log("end", error=f"{type(e).__name__}: {e}", traceback=traceback.format_exc()[-4000:])
        raise
    log("end", error=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
