#!/usr/bin/env python3
"""Run the shipped Prime Agent 0.10.5 binary on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <install dir> <netjail binary> <scenario.json> <scratch dir> <base home>

<install dir>: the unpacked release archive (prime-agent, prime-agent-runtime/, skills/; sha256 checked by
static_check.sh). <base home>: a home whose uv cache (~/.cache/uv) and ~/.local/bin (uv, python3.11) were filled once
from PyPI and python-build-standalone (research/prime-agent-versions/README.md "The Python kernel"); each run gets a
hard-linked copy, and Prime's own kernel bootstrap then completes offline (UV_OFFLINE=1).

Chain: Prime Agent (`prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking high`, as the
wrapper starts it, in `netjail`: loopback only, every other connect/send refused and logged, DNS too) → a test instance
of Mouseion's recorder (`proxy/recorder.py`, on 127.0.0.1) → `kit_stub.py` (scripted Chat Completions answers, on
127.0.0.1). Nothing leaves the machine; no model is called; the only code Prime's kernel runs is the scenario's own
(harmless: prints, a file write in the scratch folder, `echo`, `sleep`). Writes `<scratch>/<name>/recording.jsonl`,
`stdout.txt` (Prime's JSON events), `stderr.txt`, `jail.log`, `stub.jsonl`.

Scenario keys: name, task, replies (kit_stub.py), files (seeded in the task folder), agents_md (git repo + AGENTS.md),
window (models.json contextWindow, default 200000), timeout. `--telemetry-on` leaves out DO_NOT_TRACK=1 (the
wrapper's setting), to show the model's bytes don't depend on it.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import capture  # noqa: E402
from mouseion_lib.capture import KEY  # noqa: E402


def main() -> int:
    install, jail, scen_path, scratch, basehome = (Path(a).resolve() for a in sys.argv[1:6])
    telemetry_on = "--telemetry-on" in sys.argv[6:]
    scen = json.loads(scen_path.read_text())
    name = scen["name"] + ("-telemetry-on" if telemetry_on else "")
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app",):
        (run / d).mkdir(parents=True)
    subprocess.run(["cp", "-al", f"{basehome}/.", str(run / "home")], check=True)
    agent = run / "home" / ".prime" / "agent"
    agent.mkdir(parents=True, exist_ok=True)
    for rel, text in scen.get("files", {"a.txt": "line one\nline two\nline three\n", "notes.txt": "some notes\n"}).items():
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    if scen.get("agents_md"):
        subprocess.run(["git", "init", "-q", str(run / "app")], check=True)
        (run / "app" / "AGENTS.md").write_text(scen["agents_md"])
    (run / "script.json").write_text(json.dumps(scen))
    trial = f"prime-agent-{name}"
    stub, rec, url = capture.start(run, trial, stub_script=HERE / "kit_stub.py")
    # the wrapper's models.json (runs/2026-11-27-prime-agent-rec1/mouseion_prime_agent.py), no `compat`
    models = {"providers": {"kit": {"baseUrl": url, "api": "openai-completions", "apiKey": "MOUSEION_PROXY_KEY",
              "models": [{"id": "kit.glm-5.3-flash", "name": "kit.glm-5.3-flash", "reasoning": True,
                          "contextWindow": scen.get("window", 200000), "maxTokens": 16384}]}}}
    (agent / "models.json").write_text(json.dumps(models, indent=2) + "\n")
    try:
        home = run / "home"
        env = {"HOME": str(home), "PATH": f"{home}/.local/bin:/usr/local/bin:/usr/bin:/bin", "TERM": "dumb",
               "MOUSEION_PROXY_KEY": KEY, "DO_NOT_TRACK": "1", "UV_OFFLINE": "1"}
        if telemetry_on:  # Prime's default: pseudonymous analytics on (the jail refuses their host)
            del env["DO_NOT_TRACK"]
        cmd = [str(jail), str(run / "jail.log"), str(install / "prime-agent"), "-p", "--mode", "json", "--provider",
               "kit", "--model", "kit.glm-5.3-flash", "--thinking", "high", scen["task"]]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=open(run / "stderr.txt", "w"),
                                 timeout=scen.get("timeout", 180), start_new_session=True)
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        print(f"{name}: prime-agent exit {code} after {time.time() - t0:.1f} s")
    finally:
        capture.stop(stub, rec)
    lines = capture.keep(run, trial)
    if lines is None:
        print(f"{name}: nothing recorded")
        return 1
    print(f"{name}: {len(lines)} recorded request(s): " + ", ".join(f"{e.get('method')} {e.get('url_path')} {e.get('status')}" for e in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
