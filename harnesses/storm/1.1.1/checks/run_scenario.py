"""One static-check scenario: STORM's own pipeline against the stub, through a test recorder, all on 127.0.0.1.

    python3 -I checks/run_scenario.py <storm python> <vector store> <run dir> <name> <topic> [--seed N]
        [--script '{"turns": 2, ...}'] [--args '{"max_conv_turn": 2, ...}'] [--max-tokens 4000,4000,3200,5600,32000]

Writes <run dir>/<name>/: script.json, stub.jsonl, recording.jsonl (the recorder's lines), mouseion-world.jsonl,
meta.json, side.out. PYTHONHASHSEED is set to --seed (default 1) for STORM's process.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import capture  # noqa: E402


def run(py: str, store: str, rundir: Path, name: str, topic: str, *, seed: int = 1, script: dict | None = None,
        args: dict | None = None, max_tokens: str | None = None) -> dict:
    run = rundir / name
    if run.exists():
        import shutil
        shutil.rmtree(run)
    run.mkdir(parents=True)
    (run / "script.json").write_text(json.dumps(script or {}))
    trial = f"{name}__check{seed}"
    stub, rec, url = capture.start(run, trial, stub_script=HERE / "storm_stub.py")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("STORM_", "MOUSEION_", "OPENAI_"))}
    # a fresh home: STORM's LiteLLM disk cache (~/.storm_local_cache) answers a request it has seen before without
    # sending it, across runs too (each recording trial is a new container)
    (run / "home").mkdir()
    env.update(PYTHONHASHSEED=str(seed), STORM_ARGS=json.dumps(args or {}), MOUSEION_MODEL="z-ai/glm-5.3-flash",
               HOME=str(run / "home"))
    if max_tokens:
        env["STORM_MAX_TOKENS"] = max_tokens
    try:
        with open(run / "side.out", "w") as out:
            p = subprocess.run([py, str(HERE / "storm_side.py"), topic, store, url, str(run)], env=env, stdout=out,
                               stderr=subprocess.STDOUT, timeout=1800)
    finally:
        capture.stop(stub, rec)
    lines = capture.keep(run, trial)
    meta = json.loads((run / "meta.json").read_text()) if (run / "meta.json").exists() else {}
    return {"exit": p.returncode, "requests": len(lines or []), "meta": meta}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("py")
    ap.add_argument("store")
    ap.add_argument("rundir")
    ap.add_argument("name")
    ap.add_argument("topic")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--script", default="{}")
    ap.add_argument("--args", default="{}")
    ap.add_argument("--max-tokens")
    a = ap.parse_args()
    r = run(a.py, a.store, Path(a.rundir), a.name, a.topic, seed=a.seed, script=json.loads(a.script),
            args=json.loads(a.args), max_tokens=a.max_tokens)
    print(json.dumps(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
