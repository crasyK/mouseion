"""Mouseion's tap inside browser-use's REPL worker (`python -P -m browser_use.repl.worker`).

The image puts this directory on PYTHONPATH (session.ENV_ALLOW passes PYTHONPATH to the worker), so every Python
process in the container imports it at start. It does something only in the worker: the process whose environment
has BU_REPL_PORT (Repl.start sets it; the worker pops it later in main()). It observes; it changes no argument,
return value or exception, and writes only under /out/tap (outside the agent's workspace, so no cell sees the files):

  /out/tap/exc.jsonl   {"n": cell, "lines": [...]}   each traceback.format_exception(e) that worker._error makes:
                       the raw lines before the INSTALLED filter (decision 32: the world's raw answer; the copy
                       filters them itself)
  /out/tap/ipc.jsonl   {"seq", "t", "n", "req", "ok"|"error", "ms"}   each browser_harness.helpers._send(req): the
                       worker's every request to the browser-harness daemon (CDP calls, drain_events, tab metas) and
                       its answer; strings over 4 KiB inside an answer (screenshots' base64) as {"sha256", "len"}.
                       Level B of the raw-output cut (research/browser-use-versions/raw-output-cut.md): logged now,
                       for a later replay of the REPL against recorded page answers; the copy doesn't read it yet.

`n` is the cell's number (the worker main()'s `msg["n"]`, found on the stack), None between cells.
"""
import os

if os.environ.get("BU_REPL_PORT"):
    import hashlib
    import json
    import sys
    import threading
    import time
    import traceback
    from pathlib import Path

    _TAP = Path("/out/tap")
    _lock = threading.Lock()
    _seq = [0]

    def _write(name, entry):
        try:
            with _lock:
                _TAP.mkdir(parents=True, exist_ok=True)
                with (_TAP / name).open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False, default=repr) + "\n")
        except Exception:  # noqa: BLE001 - the tap never fails the worker
            pass

    def _cell():
        f = sys._getframe(2)
        while f is not None:
            if f.f_code.co_name == "main" and isinstance(f.f_locals.get("msg"), dict):
                return f.f_locals["msg"].get("n")
            f = f.f_back
        return None

    def _short(x):
        if isinstance(x, str) and len(x) > 4096:
            return {"sha256": hashlib.sha256(x.encode("utf-8", "surrogatepass")).hexdigest(), "len": len(x)}
        if isinstance(x, dict):
            return {k: _short(v) for k, v in x.items()}
        if isinstance(x, list):
            return [_short(v) for v in x]
        return x

    _format_exception = traceback.format_exception

    def format_exception(*args, **kwargs):
        lines = _format_exception(*args, **kwargs)
        caller = sys._getframe(1).f_code
        if caller.co_name == "_error" and caller.co_filename.endswith(os.path.join("repl", "worker.py")):
            _write("exc.jsonl", {"n": _cell(), "lines": list(lines)})
        return lines

    traceback.format_exception = format_exception

    class _AfterImport:
        """Wraps browser_harness.helpers._send once the module has run (worker._install takes `helpers._send` after
        importing it, so its own wrapper calls this one)."""

        def find_spec(self, name, path=None, target=None):
            if name != "browser_harness.helpers":
                return None
            sys.meta_path.remove(self)
            try:
                import importlib.util
                spec = importlib.util.find_spec(name)
            finally:
                sys.meta_path.insert(0, self)
            if spec is None or spec.loader is None:
                return spec
            loader = spec.loader
            exec_module = loader.exec_module

            def wrapped(module):
                exec_module(module)
                raw = module._send

                def _send(req, *a, **k):
                    with _lock:
                        _seq[0] += 1
                        seq = _seq[0]
                    n, t0 = _cell(), time.time()
                    try:
                        r = raw(req, *a, **k)
                    except BaseException as e:
                        _write("ipc.jsonl", {"seq": seq, "t": t0, "n": n, "req": _short(req),
                                             "error": f"{type(e).__name__}: {e}", "ms": round((time.time() - t0) * 1000, 1)})
                        raise
                    _write("ipc.jsonl", {"seq": seq, "t": t0, "n": n, "req": _short(req), "ok": _short(r),
                                         "ms": round((time.time() - t0) * 1000, 1)})
                    return r

                module._send = _send

            loader.exec_module = wrapped
            return spec

    sys.meta_path.insert(0, _AfterImport())
