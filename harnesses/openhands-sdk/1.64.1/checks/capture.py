#!/usr/bin/env python3
"""Run Harbor 0.27.0's OpenHands SDK runner (openhands_sdk_runner.py, unchanged) with the published openhands-sdk and
openhands-tools 1.64.1 on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <sdk venv python> <run_agent.py> <netjail binary> <scenario.json> <scratch dir>

Chain, all on 127.0.0.1: `<sdk venv python> -I run_agent.py --instruction-file=… --logs-dir=… --trajectory-path=…`
with the environment Harbor's `openhands-sdk` adapter sets (research/openhands-versions/harbor.md §3; the wrapper's
`--ak config` and `--ak reasoning_effort=high` unless the scenario says otherwise), inside `netjail` (loopback only,
every other connect/send and every DNS query refused and logged: LiteLLM's cost-map fetch from GitHub ends there) →
a test instance of Mouseion's recorder (`proxy/recorder.py`) → `kit_stub.py` (scripted unstreamed answers in KIT's
shape). PATH is a folder of links to /usr/bin without tmux, so the terminal tool takes the subprocess backend as in a
Terminal-Bench container without tmux (Harbor's install adds none). TZ=UTC. Nothing leaves the machine; no model is
called; the only commands the terminal tool runs are the scenario's own (harmless: echo, ls, cat, seq, printf in a
scratch folder).

Writes `<scratch>/<name>/recording.jsonl` (the proxy's lines for the trial), `stdout.txt`, `jail.log`, `stub.jsonl`,
`logs/` (the runner's trajectory.json) and `app/` (the task folder).

A scenario: {"name", "task", "replies": [kit_stub replies], "files": {path: text} (seeded in the task folder),
"env": {variable: value} (overrides Harbor's), "timeout": seconds}.
"""
from __future__ import annotations

import json
import os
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
SKILL_PATHS = ":".join(["~/.openhands-sdk/skills", "~/.claude/skills", "~/.codex/skills", "~/.agents/skills",
                        "~/.goose/skills", "~/.gemini/skills", "~/.factory/skills", "~/.opencode/skill"])
# The wrapper's settings (runs/2026-11-27-openhands-sdk-rec1/): Harbor's _load_llm_config puts `api_mode` after the
# `--ak config` fields.
LLM_CONFIG = json.dumps({"capability_overrides": {"supports_reasoning_effort": True}, "api_mode": "chat"})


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


def no_tmux_bin(scratch: Path) -> Path:
    """A PATH folder: links to every program in /usr/bin except tmux."""
    b = scratch / "bin-no-tmux"
    if not b.exists():
        b.mkdir()
        for p in Path("/usr/bin").iterdir():
            if p.name != "tmux":
                (b / p.name).symlink_to(p)
    return b


def main() -> int:
    py, runner, jail, scen_path, scratch = (Path(a).absolute() for a in sys.argv[1:6])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home", "rec", "proxy", "logs"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (run / "instruction.txt").write_text(scen["task"])
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen))
    p_stub, p_rec = free_port(), free_port()
    trial = f"oh-{name}"
    url = f"http://127.0.0.1:{p_rec}/r/{trial}/v1"
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--app", str(run / "app"),
                             "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        # Harbor's OpenHandsSDK.run environment (harbor.md §3) with the trial's base URL; HOME and PATH as a container
        # without tmux has them.
        env = {"PATH": str(no_tmux_bin(scratch)), "HOME": str(run / "home"), "LANG": "C.UTF-8", "TZ": "UTC",
               "LLM_API_KEY": KEY, "LLM_BASE_URL": url, "LLM_MODEL": "openai/kit.glm-5.3-flash",
               "AGENT_LOGS_DIR": str(run / "logs"), "TRAJECTORY_PATH": str(run / "logs" / "trajectory.json"),
               "LOAD_SKILLS": "1", "SKILL_PATHS": SKILL_PATHS, "LLM_REASONING_EFFORT": "high",
               "LLM_CONFIG": LLM_CONFIG}
        for k, v in scen.get("env", {}).items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        cmd = [str(jail), str(run / "jail.log"), str(py), "-I", str(runner),
               f"--instruction-file={run / 'instruction.txt'}", f"--logs-dir={run / 'logs'}",
               f"--trajectory-path={run / 'logs' / 'trajectory.json'}"]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=subprocess.STDOUT,
                                 timeout=scen.get("timeout", 240))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        print(f"{name}: runner exit {code} after {time.time() - t0:.1f} s")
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
    lines = [json.loads(x) for x in src.read_text().split("\n") if x.strip()]
    print(f"{name}: {len(lines)} recorded request(s): "
          + ", ".join(f"{e.get('method')} {e.get('url_path')} {e.get('status')}" for e in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
