#!/usr/bin/env python3
"""Run the shipped Gemini CLI 0.71.1 bundle on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <package dir> <netjail binary> <scenario.json> <scratch dir> [--config wrapper|harbor|noeffort]

<package dir>: `package/` of the npm tarball @google/gemini-cli@0.71.1 (static_check.sh checks its sha256 and unpacks
it, unpatched). Chain: Gemini CLI (`gemini --yolo --model=runtime-kit.glm-5.3-flash-high --prompt=<task>`, Harbor
0.27.0's argv, environment and settings.json, in `netjail`: loopback only, every other connect/send and every DNS
query refused and logged) → a test instance of Mouseion's recorder (`proxy/recorder.py`, on 127.0.0.1, its
generateContent ↔ Chat Completions translation) → `kit_stub.py` (scripted Chat Completions answers in KIT's shape,
on 127.0.0.1). Nothing leaves the machine; no model is called; the only commands Gemini CLI runs are the scenario's
own (harmless: `echo`, `printf`, `ls`, `cat` in a scratch folder). Writes `<scratch>/<name>/recording.jsonl` (the
proxy's lines for the trial), `stdout.txt`, `stderr.txt`, `jail.log`, `stub.jsonl`, `home/` (Gemini CLI's ~/.gemini).

Configs: `wrapper` = what our wrapper writes: Harbor's settings.json plus an alias for the resolved model (high effort
on every request, not only the first) and `privacy.usageStatisticsEnabled: false` (decision 11: telemetry off);
`harbor-alias` = the same with telemetry on; `harbor` = Harbor's settings.json unchanged; `noeffort` = Harbor without
`reasoning_effort` (no alias, `--model=kit.glm-5.3-flash`).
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
NODE_BIN = Path.home() / ".nvm" / "versions" / "node" / "v22.23.1" / "bin"
ALIAS = "runtime-kit.glm-5.3-flash-high"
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


def settings(config: str) -> str:
    """settings.json as Harbor 0.27.0's adapter writes it (`json.dumps(config, indent=2)`, no trailing newline)."""
    cfg: dict = {"security": {"auth": {"selectedType": "gemini-api-key"}}}
    if config != "noeffort":
        cfg["modelConfigs"] = {"customAliases": {ALIAS: {"modelConfig": {"model": MODEL, "generateContentConfig": {
            "thinkingConfig": {"includeThoughts": True, "thinkingLevel": "HIGH"}}}}}}
    cfg["experimental"] = {"skills": True}
    if config in ("wrapper", "harbor-alias"):
        # our wrapper's additions (NOTES.md "For the user"): the resolved model gets the same config as Harbor's
        # alias, so requests after the first keep thinkingLevel HIGH (Gemini CLI keys later turns on the resolved
        # model, which otherwise falls back to chat-base without HIGH)
        cfg["modelConfigs"]["customAliases"][MODEL] = {"modelConfig": {"model": MODEL, "generateContentConfig": {
            "thinkingConfig": {"includeThoughts": True, "thinkingLevel": "HIGH"}}}}
    if config == "wrapper":
        cfg["privacy"] = {"usageStatisticsEnabled": False}
    return json.dumps(cfg, indent=2)


def main() -> int:
    argv = sys.argv[1:]
    config = "wrapper"
    if "--config" in argv:
        i = argv.index("--config")
        config = argv[i + 1]
        del argv[i:i + 2]
    pkg, jail, scen_path, scratch = (Path(a).resolve() for a in argv[:4])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home/.gemini", "rec", "proxy"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():  # seed files in the task folder
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for rel, (line, count) in scen.get("files_repeat", {}).items():  # generated files: a line template, {k} = 0..count-1
        (run / "app" / rel).write_text("".join(line.replace("{k:05d}", f"{k:05d}") for k in range(count)))
    if scen.get("git"):  # a repository in the task folder (git run here by the check, on its own scratch files)
        genv = {"PATH": "/usr/bin:/bin", "HOME": str(run / "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        for c in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "init", "--allow-empty"]):
            subprocess.run(c, cwd=run / "app", env=genv, check=True)
    (run / "home" / ".gemini" / "settings.json").write_text(settings(config))
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen))
    p_stub, p_rec = free_port(), free_port()
    trial = f"gemini-{name}"
    url = f"http://127.0.0.1:{p_rec}/r/{trial}/v1"
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        # Harbor's run(): env GEMINI_CLI_TRUST_WORKSPACE, GEMINI_API_KEY, GOOGLE_GEMINI_BASE_URL; `. ~/.nvm/nvm.sh`
        # puts node on PATH; `gemini --yolo --model=<alias> --prompt=<task> 2>&1 </dev/null`.
        env = {"PATH": f"{NODE_BIN}:/usr/local/bin:/usr/bin:/bin", "HOME": str(run / "home"),
               "GEMINI_CLI_TRUST_WORKSPACE": "true", "GEMINI_API_KEY": KEY, "GOOGLE_GEMINI_BASE_URL": url}
        env.update(scen.get("env", {}))
        model_arg = MODEL if config == "noeffort" else ALIAS
        cmd = [str(jail), str(run / "jail.log"), str(NODE_BIN / "node"), str(pkg / "bundle" / "gemini.js"), "--yolo",
               f"--model={model_arg}", f"--prompt={scen['task']}"]
        t0 = time.time()
        proc = subprocess.Popen(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                stdout=open(run / "stdout.txt", "w"), stderr=open(run / "stderr.txt", "w"),
                                start_new_session=True)
        try:
            code = proc.wait(timeout=scen.get("timeout", 180))
        except subprocess.TimeoutExpired:
            code = "timeout"
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        print(f"{name}: gemini exit {code} after {time.time() - t0:.1f} s")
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
        f"{(e.get('url_path') or '').split('/models/')[-1].split('?')[0]} {e.get('status')}" for e in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
