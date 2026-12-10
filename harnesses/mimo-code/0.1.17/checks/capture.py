#!/usr/bin/env python3
"""Run MiMo Code 0.1.17's released binary on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <mimo binary> <netjail binary> <scenario.json> <scratch dir>

Chain: MiMo (`mimo --model=kit/kit.glm-5.3-flash run --format=json --variant high --thinking
--dangerously-skip-permissions -- <task>`, as runs/2026-11-27-mimo-code-rec1/mouseion_mimo.py makes Harbor start it,
with the mimocode.json Harbor writes plus our `mimo_config` overlay, in `netjail`: loopback only, every other
connect/send refused and logged) → a test instance of Mouseion's recorder (`proxy/recorder.py`, on 127.0.0.1) →
`kit_stub.py` (scripted Chat Completions answers, on 127.0.0.1). Nothing leaves the machine; no model is called; the
only commands MiMo runs are the scenario's own (harmless: `wc`, `cat`, `ls`, `printf`, `rm` of a seeded file, in a
scratch folder).

Writes `<scratch>/<name>/recording.jsonl` (the proxy's lines for the trial), `stdout.txt` (MiMo's `--format=json`
events), `stderr.txt`, `jail.log`, `stub.jsonl`, `exit.txt` (exit code and seconds).

Scenario keys: `name`, `task`, `files` (seeded into the task folder), `git` (git init the folder), `commit` (also
commit the seeded files), `env` (extra environment; null unsets), `timeout`, `config` (replaces the default
mimocode.json), `replies`/`title`/`writer` (kit_stub.py), `rg` (false: no ripgrep on PATH).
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


def mimo_config(url: str) -> dict:
    """The mimocode.json Harbor's mimo adapter writes for `-m kit/kit.glm-5.3-flash --api-format
    openai_chat_completions` (build_opencode_provider_config), deep-merged with our wrapper's `mimo_config` overlay
    (the `high` variant: the user's decision 22). Rendered by Harbor's own code: runs/2026-11-27-mimo-code-rec1/."""
    return {"provider": {"kit": {"models": {MODEL: {"variants": {"high": {"reasoningEffort": "high"}}}},
                                 "options": {"baseURL": url, "apiKey": "{env:OPENAI_API_KEY}"},
                                 "npm": "@ai-sdk/openai-compatible"}}}


def main() -> int:
    mimo, jail, scen_path, scratch = (Path(a).resolve() for a in sys.argv[1:5])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home/.config/mimocode", "logs/mimo/xdg-data", "logs/mimo/xdg-state", "rec", "proxy", "bin"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    if scen.get("git"):
        subprocess.run(["git", "init", "-q", str(run / "app")], check=True)
        if scen.get("commit"):
            g = ["git", "-C", str(run / "app"), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
            subprocess.run(g + ["add", "-A"], check=True)
            subprocess.run(g + ["commit", "-qm", "init"], check=True)
    # ripgrep on PATH (else MiMo downloads it from GitHub on the first glob/grep, which the jail refuses)
    rg = shutil.which("rg") or next((str(p) for p in Path.home().glob(".cursor-server/bin/linux-x64/*/resources/helpers/rg")), None)
    if rg and scen.get("rg", True):
        os.symlink(rg, run / "bin" / "rg")
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen))
    p_stub, p_rec = free_port(), free_port()
    trial = f"mimo-{name}"
    url = f"http://127.0.0.1:{p_rec}/r/{trial}/v1"
    (run / "home/.config/mimocode/mimocode.json").write_text(json.dumps(scen.get("config") or mimo_config(url), indent=2) + "\n")
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        env = {"PATH": f"{run / 'bin'}:/usr/local/bin:/usr/bin:/bin", "HOME": str(run / "home"), "SHELL": "/bin/bash",
               "LANG": "C.UTF-8", "TERM": "dumb", "OPENAI_API_KEY": KEY,
               # Harbor's mimo adapter's environment, plus analytics off (the user's decision 22)
               "MIMOCODE_FAKE_VCS": "git", "XDG_DATA_HOME": str(run / "logs/mimo/xdg-data"),
               "XDG_STATE_HOME": str(run / "logs/mimo/xdg-state"), "MIMOCODE_ENABLE_ANALYSIS": "false"}
        for k, v in (scen.get("env") or {}).items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        cmd = [str(jail), str(run / "jail.log"), str(mimo), f"--model=kit/{MODEL}", "run", "--format=json",
               "--variant", "high", "--thinking", "--dangerously-skip-permissions", "--", scen["task"]]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=open(run / "stderr.txt", "w"),
                                 timeout=scen.get("timeout", 180))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        took = time.time() - t0
        (run / "exit.txt").write_text(f"{code} {took:.2f}\n")
        print(f"{name}: mimo exit {code} after {took:.1f} s")
        time.sleep(0.5)  # let the recorder write a request the client abandoned at exit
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
    print(f"{name}: {len(lines)} recorded request(s): " + ", ".join(
        f"{e.get('method')} {e.get('url_path')} {e.get('status')}{' (client gone)' if e.get('client_disconnected') else ''}" for e in lines))
    jl = (run / "jail.log").read_text() if (run / "jail.log").exists() else ""
    print(f"{name}: jail log {len(jl.splitlines())} line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
