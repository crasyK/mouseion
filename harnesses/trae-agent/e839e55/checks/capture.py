#!/usr/bin/env python3
"""Run Trae Agent e839e55's own code on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <trae-cli> <netjail binary> <scenario.json> <scratch dir>

Chain: Trae (`trae-cli run` with Harbor 0.27.0's command line and its trae_config.yaml for `openai/kit.glm-5.3-flash`,
in `netjail`: loopback only, every other connect/send and DNS refused and logged) → a test instance of Mouseion's
recorder (`proxy/recorder.py` on 127.0.0.1: its Responses ↔ Chat Completions translation, not streamed, as Trae
asks) → `kit_stub.py` (scripted KIT-shaped Chat Completions streams, on 127.0.0.1). Nothing leaves the machine; no
model is called; the only commands Trae runs are the scenario's own (harmless: `echo`, `cat` in a scratch folder).
`${APP}` in a scenario stands for the task folder's absolute path. Writes `<scratch>/<name>/recording.jsonl` (the
proxy's lines for the trial), `stdout.txt` (Trae's console), `jail.log`, `stub.jsonl`, `logs/` (Trae's trajectory).
"""
from __future__ import annotations

import json
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOUSEION = HERE.parents[3]
RECORDER = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / "proxy" / "recorder.py"
KEY = "mouseion-static-check-key-0123456789"  # a dummy key for the test proxy (never a real one)

# Harbor 0.27.0's trae_agent.py writes this dict with yaml.dump(..., default_flow_style=False, sort_keys=False)
# (research/trae-agent-versions/harbor.md §1; the key is masked by Harbor after the run).
CONFIG = """\
import json, sys, yaml
url, key, out = sys.argv[1:4]
cfg = {"agents": {"trae_agent": {"enable_lakeview": False, "model": "runtime_model", "max_steps": 200,
                                 "tools": ["bash", "str_replace_based_edit_tool", "sequentialthinking", "task_done"]}},
       "model_providers": {"openai": {"api_key": key, "provider": "openai", "base_url": url}},
       "models": {"runtime_model": {"model_provider": "openai", "model": "kit.glm-5.3-flash", "max_tokens": 16384,
                                    "temperature": 0.7, "top_p": 0.95, "top_k": 20, "max_retries": 10,
                                    "parallel_tool_calls": True}}}
open(out, "w").write(yaml.dump(cfg, default_flow_style=False, sort_keys=False))
"""


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_port(port: int, t: float = 10.0) -> None:
    end = time.time() + t
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    raise SystemExit(f"port {port} never opened")


def main() -> int:
    trae, jail, scen_path, scratch = (Path(a).resolve() for a in sys.argv[1:5])
    trae = Path(sys.argv[1]).absolute()  # keep the symlink: uv's entry point resolves its venv from it
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home", "logs", "tmp", "rec", "proxy"):
        (run / d).mkdir(parents=True)
    app = str(run / "app")
    for rel, text in scen.get("files", {}).items():
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    script = json.loads(json.dumps(scen).replace("${APP}", app))
    (run / "script.json").write_text(json.dumps(script, ensure_ascii=False))
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    p_stub, p_rec = free_port(), free_port()
    trial = f"trae-{name}"
    url = f"http://127.0.0.1:{p_rec}/r/{trial}/v1"
    py = trae.parent.parent / "tools" / "trae-agent" / "bin" / "python"
    if not py.exists():
        py = Path(trae.resolve()).parent / "python"
    subprocess.run([str(py), "-I", "-c", CONFIG, url, KEY, str(run / "logs" / "trae_config.yaml")], check=True)
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        env = {"PATH": f"{trae.parent}:/usr/bin:/bin", "HOME": str(run / "home"), "TMPDIR": str(run / "tmp"),
               "SHELL": "/bin/bash", "LANG": "C.UTF-8", "TERM": "dumb", "OPENAI_API_KEY": KEY}
        cmd = [str(jail), str(run / "jail.log"), str(trae), "run", "--config-file", str(run / "logs" / "trae_config.yaml"),
               "--working-dir", ".", "--trajectory-file", str(run / "logs" / "trae-trajectory.json"),
               "--patch-path", str(run / "logs" / "trae-agent.patch"), "--console-type", "simple", scen["task"]]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=app, env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=subprocess.STDOUT,
                                 timeout=scen.get("timeout", 120))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        print(f"{name}: trae-cli exit {code} after {time.time() - t0:.1f} s")
    finally:
        rec.send_signal(signal.SIGTERM)
        try:
            rec.wait(10)
        except subprocess.TimeoutExpired:
            rec.kill()
        stub.kill()
        stub.wait()
    src = run / "rec" / f"{trial}.jsonl"
    if not src.exists():
        print(f"{name}: nothing recorded")
        return 1
    shutil.copy(src, run / "recording.jsonl")
    lines = [json.loads(l) for l in src.read_text().split("\n") if l.strip()]
    print(f"{name}: {len(lines)} recorded request(s): "
          + ", ".join(f"{e.get('method')} {e.get('url_path')} {e.get('status')}" for e in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
