#!/usr/bin/env python3
"""Run SWE-agent main 3ea751c (the published commit, unpatched, in its own venv) on one scenario, offline, as Mouseion's
wrapper starts it under Harbor 0.27.0, and keep what the recording proxy recorded.

    python3 -I capture.py <SWE-agent venv python> <runtime-effective.yaml> <netjail> <scenario.json> <scratch dir>

Chain, all on 127.0.0.1: `<venv python> -I swe_launch.py … run <the wrapper's sweagent arguments>` (swe_launch.py:
SWE-agent's own `sweagent.run.run` with a scripted SWE-ReX runtime, nothing executed) inside `netjail` (loopback
only; every other connect/send and every DNS query refused and logged: LiteLLM's cost-map fetch from GitHub ends
there, as Harbor sets no LITELLM_LOCAL_MODEL_COST_MAP) → a test instance of Mouseion's recorder (proxy/recorder.py) →
kit_stub.py (scripted unstreamed answers in KIT's shape). The environment is Harbor's (OPENAI_API_KEY,
OPENAI_BASE_URL, SWE_AGENT_MODEL_API_KEY: a dummy key and the test proxy), the arguments Harbor's command line plus
the wrapper's `--env.repo.reset=False` and `--agent.model.per_instance_cost_limit 0` (`--ak`); the problem
statement file is the task plus the newline Harbor's heredoc adds.

Writes `<scratch>/<name>/recording.jsonl` (the proxy's lines for the trial), `stdout.txt`, `jail.log`, `stub.jsonl`,
`events.jsonl` (every command SWE-agent typed), `out/` (SWE-agent's trajectory).

A scenario: {"name", "task", "working_dir" (default /app), "replies": [kit_stub replies], "outputs": [{"cmd": the
exact command, "stdout": text | "timeout": true | "syntax": stderr}], "patch": text, "extra_args": [...],
"drop_args": [prefixes], "timeout": seconds}.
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


def sweagent_args(scen: dict, run: Path, rt: Path, url: str) -> list[str]:
    """The wrapper's `sweagent run` line as check_wrapper.py captured it (Harbor 0.27.0's, research/swe-agent-versions/
    harbor.md §2, with `--env.repo.reset=False` first and `--ak per_instance_cost_limit=0` as Harbor writes it), the
    paths moved into the scratch folder and the shell's expansions done ("$SWE_AGENT_MODEL_API_KEY", $(pwd))."""
    args = ["run", "--env.repo.reset=False", "--agent.model.name=openai/kit.glm-5.3-flash",
            f"--problem_statement.path={run / 'problem_statement.md'}", "--env.deployment.type=local",
            f"--output_dir={run / 'out'}", "--env.repo.type=preexisting",
            f"--env.repo.repo_name={scen.get('working_dir', '/app')}", f"--config={rt}",
            "--agent.model.per_instance_cost_limit", "0",
            "--agent.model.completion_kwargs", '{"custom_llm_provider": "openai", "reasoning_effort": "high"}',
            f"--agent.model.api_key={KEY}", f"--agent.model.api_base={url}"]
    drop, out = tuple(scen.get("drop_args", [])), []
    skip = False
    for a in args:
        if skip:
            skip = False
        elif drop and a.startswith(drop):
            skip = "=" not in a  # a flag given as two arguments drops its value too
        else:
            out.append(a)
    return out + scen.get("extra_args", [])


def main() -> int:
    py, rt, jail, scen_path, scratch = (Path(a).absolute() for a in sys.argv[1:6])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("home", "rec", "proxy", "out", "app"):
        (run / d).mkdir(parents=True)
    (run / "problem_statement.md").write_text(scen["task"] + "\n", "utf-8")  # Harbor's heredoc adds the newline
    (run / "proxy" / "key").write_text(KEY + "\n")
    (run / "proxy" / "env").write_text("KIT_AI_API_KEY=stub-upstream-key\n")
    (run / "script.json").write_text(json.dumps(scen, ensure_ascii=False))
    p_stub, p_rec = free_port(), free_port()
    trial = f"swe-{name}"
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
        venv_bin = str(py.parent)
        env = {"PATH": f"{venv_bin}:/usr/bin:/bin", "VIRTUAL_ENV": str(py.parent.parent), "HOME": str(run / "home"),
               "LANG": "C.UTF-8", "TZ": "UTC", "OPENAI_API_KEY": KEY, "OPENAI_BASE_URL": url,
               "SWE_AGENT_MODEL_API_KEY": KEY}
        cmd = [str(jail), str(run / "jail.log"), str(py), "-I", str(HERE / "swe_launch.py"), str(scen_path),
               str(run / "events.jsonl")] + sweagent_args(scen, run, rt, url)
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=subprocess.STDOUT,
                                 timeout=scen.get("timeout", 300))
            code: object = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        print(f"{name}: sweagent exit {code} after {time.time() - t0:.1f} s")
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
