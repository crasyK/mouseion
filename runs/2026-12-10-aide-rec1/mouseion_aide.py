"""AIDE ML 0.2.2 as `aide` starts it, plus Mouseion's world log.

    python mouseion_aide.py data_dir=… goal=… eval=… <other aide overrides>

is `aide data_dir=… goal=… eval=…` (the console script `aide = aide.run:run`, which reads its overrides from
sys.argv[1:] through OmegaConf.from_cli), with three observers around AIDE's own functions. None changes an argument,
a return value or the order of anything AIDE does; none touches the model's requests. They write one JSON line per
event to $MOUSEION_WORLD_LOG (default `mouseion-world.jsonl` in the working directory):

  {"kind": "start", ...}            argv, Python, package versions, the working directory
  {"kind": "step", "node": n, "random_state": [...]}
                                    before each Agent.step: the journal's size and `random.getstate()` (the first
                                    also the task and the agent/exec settings as AIDE parsed them). AIDE never
                                    seeds `random`; its search policy (debug probability, which buggy leaf) and the
                                    draft prompt's package shuffle draw from it, so the copy restores this state and
                                    makes the same draws (research/aide-versions/tree-search.md)
  {"kind": "workspace", "files": [...]}
                                    before the first data preview: every file under the workspace (path, size, sha256),
                                    the raw world the preview is made of
  {"kind": "exec", "code": ..., "term_out": [...], "exec_time": ..., "exc_type": ..., "exc_info": ..., "exc_stack": ...}
                                    each Interpreter.run: the script AIDE executed and the sandbox's answer exactly as
                                    Interpreter.run returns it (the chunks the script wrote to stdout/stderr, the
                                    filtered traceback, the time line), before AIDE's Node turns it into model text
  {"kind": "end", "error": ...}     when aide.run.run returns or raises

The copy (harnesses/aide/0.2.2/run.py replay --world <this log>) rebuilds the model's text from these: the time
line from exec_time, the join, the 5,100-character trim and the code fence; the search policy from the random state.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sys
import time
import traceback
from pathlib import Path

LOG = Path(os.environ.get("MOUSEION_WORLD_LOG", "mouseion-world.jsonl"))


def _write(entry: dict) -> None:
    entry = {"ts": time.time(), **entry}
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _state() -> list:
    version, internal, gauss = random.getstate()
    return [version, list(internal), gauss]


def _files(root: Path) -> list[dict]:
    out = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out.append({"path": str(p.relative_to(root)), "size": p.stat().st_size,
                        "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
    return out


def install() -> None:
    """Wrap Agent.step, Agent.update_data_preview and Interpreter.run; each calls the original unchanged."""
    from importlib.metadata import version

    import aide.agent
    import aide.interpreter

    versions = {}
    for p in ("aideml", "openai", "httpx", "black", "humanize", "pandas", "numpy", "omegaconf", "backoff"):
        try:
            versions[p] = version(p)
        except Exception:  # noqa: BLE001
            versions[p] = None
    _write({"kind": "start", "argv": sys.argv[1:], "python": sys.version.split()[0], "cwd": os.getcwd(),
            "versions": versions})

    agent_cls = aide.agent.Agent
    step, preview = agent_cls.step, agent_cls.update_data_preview

    def observed_step(self, exec_callback):
        entry = {"kind": "step", "node": len(self.journal), "random_state": _state()}
        if not self.journal.nodes:
            # The run's inputs as AIDE parsed them (OmegaConf reads its overrides YAML-typed): the task and settings
            from omegaconf import OmegaConf
            entry["task_desc"] = self.task_desc
            entry["cfg"] = {k: OmegaConf.to_container(self.cfg[k]) for k in ("agent", "exec")}
            entry["cfg"]["data_dir"] = str(self.cfg.data_dir)
        _write(entry)
        return step(self, exec_callback)

    def observed_preview(self):
        _write({"kind": "workspace", "root": str(self.cfg.workspace_dir),
                "files": _files(Path(self.cfg.workspace_dir))})
        return preview(self)

    agent_cls.step = observed_step
    agent_cls.update_data_preview = observed_preview

    interp_cls = aide.interpreter.Interpreter
    run = interp_cls.run

    def observed_run(self, code, reset_session=True):
        r = run(self, code, reset_session)
        _write({"kind": "exec", "code": code, "term_out": list(r.term_out), "exec_time": r.exec_time,
                "exc_type": r.exc_type, "exc_info": r.exc_info,
                "exc_stack": [list(t) for t in r.exc_stack] if r.exc_stack else r.exc_stack,
                "timeout": self.timeout})
        return r

    interp_cls.run = observed_run


def main() -> int:
    install()
    import aide.run

    try:
        aide.run.run()
    except BaseException as e:  # noqa: BLE001
        _write({"kind": "end", "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()})
        raise
    _write({"kind": "end", "error": None})
    return 0


if __name__ == "__main__":
    sys.exit(main())
