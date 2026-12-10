"""Offline check of run_task.py's world tap: no browser, no worker, no request leaves the process.

    <browser-use venv>/bin/python -I check_tap.py <bu_side.py> <scratch dir> <scenario.json> <out dir>

Runs harnesses/browser-use/1.0.12/checks/bu_side.py (browser-use's own loop, Repl.call and judge against a scripted
worker, sockets blocked) with run_task.py's install_tap on the scripted Repl, so the world log comes from the tap,
not from bu_side. The scripted worker does what the real worker and the worker tap do: it leaves the cell's whole
output in cells/NNNN.txt and writes the raw traceback lines to tap/exc.jsonl. Then

    .venv/bin/python harnesses/browser-use/1.0.12/run.py replay <out dir>/recording.jsonl --world <out dir>/tap-world.jsonl

must replay as bu_side's own world.jsonl does (check_tap.sh runs every scenario both ways).
"""
import importlib.util
import json
import sys
from pathlib import Path

BU_SIDE, SCRATCH, SCENARIO, OUT = (Path(a) for a in sys.argv[1:5])
HERE = Path(__file__).resolve().parent
src = BU_SIDE.read_text("utf-8")
marker = "result = asyncio.run(main())"
assert src.count(marker) == 1
hook = '''
_spec = __import__("importlib.util").util.spec_from_file_location("run_task", __RUN_TASK)
rt = __import__("importlib.util").util.module_from_spec(_spec)
_spec.loader.exec_module(rt)
rt.OUT, rt.WORLD = OUT, OUT / "tap-world.jsonl"
(OUT / "tap").mkdir(parents=True, exist_ok=True)
for _f in ("tap-world.jsonl", "tap/exc.jsonl"):
    (OUT / _f).unlink(missing_ok=True)
_scripted = ScriptedRepl._call


async def _worker_like(self, op, code, timeout):
    msg = await _scripted(self, op, code, timeout)
    e = world[-1]
    Path(msg["output_file"]).parent.mkdir(parents=True, exist_ok=True)
    if not e["timed_out"]:
        Path(msg["output_file"]).write_text(e["raw_stdout"], encoding="utf-8")
    if e.get("exc") is not None:
        rt._write(OUT / "tap" / "exc.jsonl", {"n": e["n"], "lines": e["exc"]})
    return msg


ScriptedRepl._call = _worker_like
_ak = SCENARIO.get("agent_kwargs", {})
rt.install_tap({"cell_timeout_s": 120, "max_steps": SCENARIO.get("max_steps", 100),
                "timeout_s": SCENARIO.get("timeout", 1700), "workspace": str((SCRATCH / "ws").resolve()),
                "use_vision": SCENARIO.get("use_vision", False), "judge": _ak.get("judge", True),
                "max_context_chars": _ak.get("max_context_chars"), "compact_at_tokens": _ak.get("compact_at_tokens")},
               repl_cls=ScriptedRepl)
'''
src = src.replace(marker, hook + marker)
sys.argv = [str(BU_SIDE), str(SCRATCH), str(SCENARIO), str(OUT)]
g = {"__name__": "__main__", "__file__": str(BU_SIDE), "__RUN_TASK": str(HERE / "run_task.py")}
exec(compile(src, str(BU_SIDE), "exec"), g)
