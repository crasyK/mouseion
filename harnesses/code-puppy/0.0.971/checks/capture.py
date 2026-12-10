#!/usr/bin/env python3
"""Run Code Puppy 0.0.971's own program on one scenario, offline, as Harbor 0.27.0 starts it with Mouseion's
wrapper, and keep what Mouseion's recording proxy recorded.

    python3 -I capture.py <code-puppy venv> <netjail2 binary> <scenario.json> <scratch dir>

Chain, all on 127.0.0.1: the venv's `code-puppy` (the pinned, unpatched wheel with today's frozen resolution) with
Harbor's argv `--yolo true --disable-ask-user-question --usage-file … --model openai/kit.glm-5.3-flash --prompt
<task>`, Harbor's `extra_models.json` (its URL the test proxy's) and `puppy.cfg` plus the wrapper's
`…_glm_reasoning_effort = high` line (runs/2026-11-27-code-puppy-rec1/), stdin /dev/null, `env -i`, inside netjail2
(research/code-puppy-versions/drivers/netjail2.c: loopback only to the proxy's port, DNS refused at connect() and
logged; the PyPI version check ends there) → a test instance of Mouseion's recorder (`proxy/recorder.py`) →
`kit_stub.py` (scripted answers). No model is called. Code Puppy's tools run for real on the scenario's own calls
(`ls`, `echo`, `seq`, `cat`, reads and edits of the scratch task folder). Writes `<scratch>/<name>/recording.jsonl`,
stdout, the jail and stub logs, `app/` and `home/` (Code Puppy's autosave and spilled results).

A scenario: {"name", "task", "files": {path: text} (the task folder), "git": true (a repository with one commit),
"home_files": {path: text} (under $HOME), "ctx": n (`context_length` in the model entry, only for compaction
scenarios), "cfg_extra": lines appended to puppy.cfg (likewise), "replies": [...] (kit_stub.py), "timeout": s}.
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
ALIAS = "openai/kit.glm-5.3-flash"
# Harbor 0.27.0's _REQUIRED_CONFIG and effort line (research harbor.md §2), then the wrapper's effort line (§4).
PUPPY_CFG = ("[puppy]\npuppy_name = Puppy\nowner_name = User\nauto_save_session = false\n"
             "model_settings_openai_kit_glm_5_3_flash_reasoning_effort = high\n"
             "model_settings_openai_kit_glm_5_3_flash_glm_reasoning_effort = high\n")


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
    for d in ("app", "home/.code_puppy", "rec", "proxy", "logs", "tmp"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for rel, text in scen.get("home_files", {}).items():
        p = run / "home" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    base_env = {"PATH": f"{venv}/bin:/usr/bin:/bin", "HOME": str(run / "home"), "LANG": "C.UTF-8", "TERM": "dumb",
                "GIT_CONFIG_NOSYSTEM": "1", "TMPDIR": str(run / "tmp")}
    if scen.get("git"):
        genv = {**base_env, "GIT_AUTHOR_DATE": "2026-11-20T10:00:00Z", "GIT_COMMITTER_DATE": "2026-11-20T10:00:00Z"}
        for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"],
                    ["git", "-c", "user.name=Mouseion", "-c", "user.email=m@example.invalid", "commit", "-q", "-m",
                     "initial commit"]):
            subprocess.run(cmd, cwd=run / "app", env=genv, check=True)
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen))
    p_stub, p_rec = free_port(), free_port()
    trial = f"cp-{name}"
    url = f"http://127.0.0.1:{p_rec}/r/{trial}/v1"
    entry = {"type": "custom_openai", "name": "kit.glm-5.3-flash"}
    if scen.get("ctx"):
        entry["context_length"] = scen["ctx"]
    entry["custom_endpoint"] = {"url": url, "api_key": "$CODE_PUPPY_API_KEY"}
    cp = run / "home" / ".code_puppy"
    (cp / "extra_models.json").write_text(json.dumps({ALIAS: entry}, indent=2))
    (cp / "puppy.cfg").write_text(PUPPY_CFG + scen.get("cfg_extra", ""))
    for f in cp.iterdir():
        f.chmod(0o600)
    stub = subprocess.Popen([sys.executable, "-I", str(HERE / "kit_stub.py"), "--listen", f"127.0.0.1:{p_stub}",
                             "--script", str(run / "script.json"), "--log", str(run / "stub.jsonl")])
    rec = subprocess.Popen([sys.executable, "-I", str(RECORDER), "--listen", f"127.0.0.1:{p_rec}",
                            "--upstream", f"http://127.0.0.1:{p_stub}/v1", "--upstream-key-env", "KIT_AI_API_KEY",
                            "--env-file", str(run / "proxy" / "env"), "--key-file", str(run / "proxy" / "key"),
                            "--out", str(run / "rec")], stderr=open(run / "proxy" / "recorder.out", "w"))
    try:
        wait_port(p_stub)
        wait_port(p_rec)
        env = {**base_env, "CODE_PUPPY_API_KEY": KEY}
        cmd = [str(jail), str(run / "jail.log"), str(p_rec), str(venv / "bin" / "code-puppy"), "--yolo", "true",
               "--disable-ask-user-question", "--usage-file", str(run / "logs" / "code-puppy-usage.json"),
               "--model", ALIAS, "--prompt", scen["task"]]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=subprocess.STDOUT,
                                 timeout=scen.get("timeout", 240))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        (run / "exit.txt").write_text(f"{code}\n")
        print(f"{name}: code-puppy exit {code} after {time.time() - t0:.1f} s")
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
