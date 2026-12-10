"""One offline capture of PR-Agent 0.51.0 (the static checks' reference bytes):

    python3 -I checks/capture.py <pr-agent venv python> <repo> <scenario.json> <out dir>

The scenario: {"name", "commands": [["describe"], ["review"], ...], "replies": [...], "target": "main"}: one
PR-Agent process per command, in order, all into one recording (as a trial of the recording run). Starts the stub
(checks/pra_stub.py) and a test recorder (proxy/recorder.py) on 127.0.0.1, runs checks/pra_side.py in <repo>, stops
both, and keeps <out>/recording.jsonl (the recorder's format), stub.jsonl, meta.json, world.jsonl, pra.out.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import capture  # noqa: E402


def main() -> int:
    py, repo, scen, out = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]), Path(sys.argv[4]).resolve()
    s = json.loads(scen.read_text())
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    (out / "script.json").write_text(json.dumps({"replies": s["replies"]}))
    trial = s["name"]
    stub, rec, url = capture.start(out, trial, stub_script=HERE / "pra_stub.py")
    try:
        env = {**{k: v for k, v in os.environ.items() if not k.startswith(("OPENAI", "CONFIG__", "LITELLM"))},
               "MOUSEION_WORLD_LOG": str(out / "world.jsonl"), "PRA_TARGET": s.get("target", "main"),
               **s.get("env", {})}
        metas = []
        for i, cmd in enumerate(s["commands"]):
            with open(out / "pra.out", "a") as f:
                r = subprocess.run([py, "-I", str(HERE / "pra_side.py"), str(repo), url, str(out), *cmd],
                                   stdout=f, stderr=subprocess.STDOUT, env=env, timeout=600)
            metas.append(json.loads((out / "meta.json").read_text()) if (out / "meta.json").exists() else {})
    finally:
        capture.stop(stub, rec)
    lines = capture.keep(out, trial) or []
    (out / "meta.json").write_text(json.dumps(metas, indent=1))
    print(json.dumps({"scenario": trial, "exits": [m.get("exit") for m in metas],
                      "errors": [m.get("error") for m in metas if m.get("error")], "lines": len(lines),
                      "socket_attempts": sum(len(m.get("socket_attempts") or []) for m in metas)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
