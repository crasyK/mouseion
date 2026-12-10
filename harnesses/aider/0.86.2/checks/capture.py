#!/usr/bin/env python3
"""Run Aider 0.86.2's own code on one scenario, offline, as Harbor 0.27.0 starts it, and keep what Mouseion's
recording proxy recorded.

    python3 -I capture.py <aider venv python> <netjail binary> <scenario.json> <scratch dir>

Chain, all on 127.0.0.1: Aider (`aider.main.main()` from the pinned, unpatched wheel, with the argv and environment
of Harbor's adapter plus the recording wrapper's flags, in a scratch task folder snapshotted with git as Harbor does,
inside `netjail` and checks/aider_jailed.py: every other connection and DNS lookup refused and logged) → a test
instance of Mouseion's recorder (`proxy/recorder.py`) → `kit_stub.py` (scripted answers). No model is called; Aider
runs no shell command in the `whole` format (it runs git, and its Python linter: `python -m flake8` on the files it
wrote, which are the scenario's own text). Writes `<scratch>/<name>/recording.jsonl` plus Aider's output
(`stdout.txt`), the guard and jail logs, the stub's log, and the task folder (`app/`).

A scenario: {"name", "task", "files": {path: text} (the task folder), "replies": {main: [...], commit: [...],
summary: [...]} (kit_stub.py), "env": {extra environment}, "timeout": seconds, "git": false (no snapshot),
"late_summarizer": seconds (aider_jailed.py: the summarizer thread starts late, timing only), "binary_files":
{path: hex} (task files that aren't UTF-8 text)}.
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
MODEL = "openai/kit.glm-5.3-flash"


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


def aider_argv(logs: str, settings: str, task: str) -> list[str]:
    """Harbor's Aider.run command line with the recording wrapper's two flags after `--yes`
    (runs/2026-11-27-aider-rec1/mouseion_aider.py)."""
    return ["--yes", "--no-analytics", "--no-check-model-accepts-settings",
            f"--chat-history-file={logs}/aider.chat.history.md", "--reasoning-effort", "high",
            f"--model-settings-file={settings}", f"--model={MODEL}", f"--message={task}"]


def main() -> int:
    py, jail, scen_path, scratch = (Path(a).absolute() for a in sys.argv[1:5])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home", "logs", "rec", "proxy", "bin", "tmp"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for rel, hexdata in scen.get("binary_files", {}).items():  # files that aren't UTF-8 text
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(bytes.fromhex(hexdata))
    git = shutil.which("git")
    os.symlink(git, run / "bin" / "git")  # PATH holds git only: no console browser for webbrowser.open
    base_env = {"PATH": str(run / "bin"), "HOME": str(run / "home"), "GIT_CONFIG_NOSYSTEM": "1",
                "TMPDIR": str(run / "tmp")}
    if scen.get("git", True):  # Harbor's _SNAPSHOT_UNTRACKED_WORKSPACE (git -c identity, --no-verify, --allow-empty)
        for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                    ["git", "-c", "user.name=Agent", "-c", "user.email=agent@localhost", "commit", "-q",
                     "--no-verify", "--allow-empty", "-m", "Task files before agent run"]):
            subprocess.run(cmd, cwd=run / "app", env=base_env, check=True)
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen))
    p_stub, p_rec = free_port(), free_port()
    trial = f"aider-{name}"
    url = f"http://127.0.0.1:{p_rec}/r/{trial}/v1"
    settings = run / "tmp" / "aider-model-settings.json"
    # Harbor's AIDER_API_KEY_SETTINGS, written by the launch shell with printf '%s' (json.dumps' default separators)
    settings.write_text(json.dumps([{"name": "aider/extra_params", "extra_params": {"api_key": KEY, "api_base": url}}]))
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        env = {**base_env, "LANG": "C.UTF-8", "OPENAI_API_KEY": KEY, "OPENAI_BASE_URL": url,
               "AIDER_API_KEY_SETTINGS": settings.read_text(), **scen.get("env", {})}
        for k in [k for k, v in env.items() if v is None]:
            del env[k]
        cmd = [str(jail), str(run / "jail.log"), str(py), "-I", str(HERE / "aider_jailed.py"), str(p_rec),
               str(run / "guard.jsonl"),
               *(["--late-summarizer", str(scen["late_summarizer"])] if scen.get("late_summarizer") else []),
               "--", *aider_argv(str(run / "logs"), str(settings), scen["task"])]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=subprocess.STDOUT,
                                 timeout=scen.get("timeout", 300))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        print(f"{name}: aider exit {code} after {time.time() - t0:.1f} s")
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
    kinds = [json.loads(x).get("kind") for x in (run / "stub.jsonl").read_text().split("\n") if x.strip()] \
        if (run / "stub.jsonl").exists() else []
    print(f"{name}: {len(lines)} recorded request(s): " + ", ".join(
        f"{k or '?'} {e.get('status')}" for k, e in zip(kinds + [None] * len(lines), lines)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
