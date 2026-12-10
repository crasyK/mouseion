#!/usr/bin/env python3
"""Run Mistral Vibe 3.1.5's own program on one scenario, offline, as Harbor 0.27.0 starts it, and keep what
Mouseion's recording proxy recorded.

    python3 -I capture.py <vibe venv> <netjail binary> <scenario.json> <scratch dir>

Chain, all on 127.0.0.1: Vibe (the venv's `vibe` launcher from the pinned, unpatched wheel, which execs `vibe-rs`,
which starts the Python `vibe-app-server`; Harbor's argv `--auto-approve --trust --output text --prompt=<task>`,
Harbor's `config.toml` with only `api_base` pointing at the test proxy, stdin /dev/null, inside `netjail`: every
other connection and every DNS lookup refused and logged) → a test instance of Mouseion's recorder
(`proxy/recorder.py`) → `kit_stub.py` (scripted answers). No model is called. Vibe's tools run for real on the
scenario's own commands (`ls`, `echo`, `cat`, `seq`, edits of the scratch task folder). Writes
`<scratch>/<name>/recording.jsonl`, Vibe's stdout/stderr, the jail and stub logs, `app/` and `vibe-home/` (Vibe's
session journal and saved large outputs).

A scenario: {"name", "task", "files": {path: text} (the task folder), "git": true (a repository with one commit, as
some Terminal-Bench images ship), "home_agents_md": text ($VIBE_HOME/AGENTS.md), "replies": [...] (kit_stub.py),
"config_extra": TOML text appended to the [[models]] entry (only for scenarios that say so), "timeout": seconds}.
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
MODEL = "kit.glm-5.3-flash"

# Harbor 0.27.0's config.toml for `-m openai/kit.glm-5.3-flash --ak reasoning_effort=high` (research harbor.md §2).
CONFIG = """active_model = "{model}"
enable_telemetry = false
enable_update_checks = false
enable_auto_update = false
enable_notifications = false

[[providers]]
name = "runtime-openai"
api_base = "{url}"
api_key_env_var = "MOUSEION_PROXY_KEY"
backend = "generic"
api_style = "openai"

[[models]]
name = "{model}"
provider = "runtime-openai"
alias = "{model}"
temperature = 0.2
thinking = "high"
{extra}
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
    venv, jail, scen_path, scratch = (Path(a).absolute() for a in sys.argv[1:5])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    if run.exists():
        subprocess.run(["chmod", "-R", "u+w", str(run)])
        shutil.rmtree(run)
    for d in ("app", "home", "vibe-home", "rec", "proxy", "tmp"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    base_env = {"PATH": "/usr/bin:/bin", "HOME": str(run / "home"), "GIT_CONFIG_NOSYSTEM": "1",
                "TMPDIR": str(run / "tmp"), "LANG": "C.UTF-8"}
    if scen.get("git"):
        genv = {**base_env, "GIT_AUTHOR_DATE": "2026-11-20T10:00:00Z", "GIT_COMMITTER_DATE": "2026-11-20T10:00:00Z"}
        for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"],
                    ["git", "-c", "user.name=Mouseion", "-c", "user.email=m@example.invalid", "commit", "-q", "-m",
                     "initial commit"]):
            subprocess.run(cmd, cwd=run / "app", env=genv, check=True)
    if scen.get("home_agents_md") is not None:
        (run / "vibe-home" / "AGENTS.md").write_text(scen["home_agents_md"])
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen))
    p_stub, p_rec = free_port(), free_port()
    trial = f"vibe-{name}"
    url = f"http://127.0.0.1:{p_rec}/r/{trial}/v1"
    (run / "vibe-home" / "config.toml").write_text(CONFIG.format(model=MODEL, url=url, extra=scen.get("config_extra", "")))
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        # Harbor: `export PATH="$HOME/.local/bin:$PATH"; vibe --auto-approve --trust --output text --prompt=<task>`
        # with VIBE_HOME and the key's variable in the environment; `uv tool install` puts `vibe` on that PATH.
        env = {**base_env, "PATH": f"{venv}/bin:/usr/bin:/bin", "VIBE_HOME": str(run / "vibe-home"),
               "MOUSEION_PROXY_KEY": KEY}
        cmd = [str(jail), str(run / "jail.log"), str(venv / "bin" / "vibe"), "--auto-approve", "--trust",
               "--output", "text", f"--prompt={scen['task']}"]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=open(run / "stderr.txt", "w"),
                                 timeout=scen.get("timeout", 240))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        (run / "exit.txt").write_text(f"{code}\n")
        print(f"{name}: vibe exit {code} after {time.time() - t0:.1f} s")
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
    print(f"{name}: {len(lines)} recorded request(s): " + ", ".join(f"{e.get('url_path')} {e.get('status')}"
                                                                     for e in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
