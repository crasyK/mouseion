#!/usr/bin/env python3
"""Run the shipped fx 0.0.16 binary on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <fx binary> <netjail binary> <mouseion-fwd binary> <scenario.json> <scratch dir>

Chain, all on 127.0.0.1: fx (`fx ask --yolo --json -- <task>` with Harbor's environment and Harbor's
`~/.fx/settings.json`, in `netjail`: loopback only, every other connect/send and every DNS query refused and logged)
→ `mouseion-fwd` (the recording run's forwarder, runs/2026-11-27-fx-rec1/: fx's base URL is
`http://127.0.0.1:<fwd>/r/<trial>/v1`, as in the trial container) → a test instance of Mouseion's recorder
(`proxy/recorder.py`) → `kit_stub.py` (scripted Chat Completions answers in KIT's stream shape). Nothing leaves the
machine; no model is called; the only commands fx runs are the scenario's own (harmless: `echo`, `printf`, `ls`,
`cat` in a scratch folder). Writes `<scratch>/<name>/recording.jsonl` (the proxy's lines for the trial),
`stdout.txt` (fx's `--json` output), `stderr.txt`, `jail.log`, `stub.jsonl`, `fwd.log`, and the session folder
(`home/.fx/sessions`).

A scenario: {"name", "task", "replies": [kit_stub replies], "files": {path: text} (seeded in the task folder),
"git": true (git init + one commit in the task folder), "timeout": seconds}.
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


def settings(url: str) -> str:
    """Harbor's Fx._build_settings for `--base-url` with an API key and no reasoning_effort, written as Harbor writes
    it (json.dumps with its default separators)."""
    return json.dumps({"providers": {"runtime": {"protocol": "openai-chat-completions", "base_url": url,
                                                 "auth": {"type": "bearer", "env": "AI_GATEWAY_API_KEY"}}}})


def main() -> int:
    fx, jail, fwd, scen_path, scratch = (Path(a).resolve() for a in sys.argv[1:6])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home", "rec", "proxy"):
        (run / d).mkdir(parents=True)
    os.chmod(run / "home", 0o755)
    for rel, text in scen.get("files", {}).items():  # seed files in the task folder
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    if scen.get("git"):
        genv = {"PATH": "/usr/bin:/bin", "HOME": str(run / "proxy"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "init"]):
            subprocess.run(cmd, cwd=run / "app", env=genv, check=True)
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen))
    p_stub, p_rec, p_fwd = free_port(), free_port(), free_port()
    trial = f"fx-{name}"
    url = f"http://127.0.0.1:{p_fwd}/r/{trial}/v1"
    fxdir = run / "home" / ".fx"
    fxdir.mkdir(mode=0o755)
    os.chmod(fxdir, 0o755)  # fx ignores settings in a group- or world-writable ~/.fx
    (fxdir / "settings.json").write_text(settings(url))
    os.chmod(fxdir / "settings.json", 0o600)
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    pidfile = run / "fwd.pid"
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        subprocess.run([str(fwd), "--pidfile", str(pidfile), "--log", str(run / "fwd.log"), f"127.0.0.1:{p_fwd}",
                        f"127.0.0.1:{p_rec}"], check=True)
        # Harbor's environment for the run (Fx.run): the key, FX_AUTO_UPGRADE=0, FX_MODEL, FX_PROVIDER=runtime,
        # FX_SOUND=0; HOME and PATH as a container has them; no SHELL (docker exec sets none: fx then uses /bin/bash).
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(run / "home"), "LANG": "C.UTF-8",
               "AI_GATEWAY_API_KEY": KEY, "FX_AUTO_UPGRADE": "0", "FX_MODEL": "kit.glm-5.3-flash",
               "FX_PROVIDER": "runtime", "FX_SOUND": "0"}
        cmd = [str(jail), str(run / "jail.log"), str(fx), "ask", "--yolo", "--json", "--", scen["task"]]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=open(run / "stderr.txt", "w"),
                                 timeout=scen.get("timeout", 120))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        print(f"{name}: fx exit {code} after {time.time() - t0:.1f} s")
    finally:
        try:
            os.kill(int(pidfile.read_text()), signal.SIGTERM)
        except (OSError, ValueError):
            pass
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
    print(f"{name}: {len(lines)} recorded request(s): " + ", ".join(f"{e.get('method')} {e.get('url_path')} {e.get('status')}" for e in lines))
    jl = (run / "jail.log").read_text() if (run / "jail.log").exists() else ""
    print(f"{name}: jail log {len(jl.splitlines())} line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
