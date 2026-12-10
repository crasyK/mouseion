#!/usr/bin/env python3
"""Run the shipped Codex 0.162.1 binary on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <codex binary> <netjail binary> <scenario.json> <scratch dir> [--config board|telemetry-off]

Chain: Codex (`codex exec` with Harbor's flags, the board's provider settings, in `netjail`: loopback only, every
other connect/send refused and logged) → a test instance of Mouseion's recorder (`proxy/recorder.py`, on 127.0.0.1,
its Responses ↔ Chat Completions translation) → `kit_stub.py` (scripted Chat Completions answers, on 127.0.0.1).
Nothing leaves the machine; no model is called; the only commands Codex runs are the scenario's own (harmless:
`echo`, `printf`, `ls` in a scratch folder). Writes `<scratch>/<name>/recording.jsonl` (the proxy's lines for the
trial), `stdout.txt` (Codex's `--json` events), `stderr.txt`, `jail.log`, `stub.jsonl`.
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


CONFIGS = {
    # the board's settings (the user's decision 11): a custom provider on the Responses API, web search and
    # multi-agent off; telemetry off (analytics.enabled = false also turns the OTLP metrics exporter off)
    "board": """model_provider = "mouseion"
web_search = "disabled"

[features]
multi_agent = false

[analytics]
enabled = false

[model_providers.mouseion]
name = "mouseion"
base_url = "{url}"
env_key = "OPENAI_API_KEY"
wire_api = "responses"
""",
    # the same without the telemetry setting (to show that the model's bytes don't change)
    "telemetry-on": """model_provider = "mouseion"
web_search = "disabled"

[features]
multi_agent = false

[model_providers.mouseion]
name = "mouseion"
base_url = "{url}"
env_key = "OPENAI_API_KEY"
wire_api = "responses"
""",
}


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = sys.argv[1:]
    config = opts[opts.index("--config") + 1] if "--config" in opts else "board"
    if config in args:
        args.remove(config)
    codex, jail, scen_path, scratch = (Path(a).resolve() for a in args[:4])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home", "codex-home"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():  # seed files in the task folder
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (run / "script.json").write_text(json.dumps(scen))
    trial = f"codex-{name}"
    stub, rec, url = capture.start(run, trial, stub_script=HERE / "kit_stub.py")
    (run / "codex-home" / "config.toml").write_text(CONFIGS[config].format(url=url))
    (run / "codex-home" / "auth.json").write_text(json.dumps({"OPENAI_API_KEY": KEY}, indent=2) + "\n")
    try:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(run / "home"), "SHELL": "/bin/bash",
               "LANG": "C.UTF-8", "TERM": "dumb", "CODEX_HOME": str(run / "codex-home"), "OPENAI_API_KEY": KEY,
               "CODEX_API_KEY": "", "OPENAI_BASE_URL": url, "RUST_LOG": "info"}
        if "tz" in scen:
            env["TZ"] = scen["tz"]
        cmd = [str(jail), str(run / "jail.log"), str(codex), "exec", "--dangerously-bypass-approvals-and-sandbox",
               "--skip-git-repo-check", "--model", "kit.glm-5.3-flash", "--json", "--enable", "unified_exec",
               "-c", "model_reasoning_effort=high", "--", scen["task"]]
        t0 = time.time()
        try:
            res = subprocess.run(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                                 stdout=open(run / "stdout.txt", "w"), stderr=open(run / "stderr.txt", "w"),
                                 timeout=scen.get("timeout", 120))
            code = res.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        print(f"{name}: codex exit {code} after {time.time() - t0:.1f} s")
    finally:
        capture.stop(stub, rec)
    lines = capture.keep(run, trial)
    if lines is None:
        print(f"{name}: nothing recorded")
        return 1
    print(f"{name}: {len(lines)} recorded request(s): " + ", ".join(f"{e.get('method')} {e.get('url_path')} {e.get('status')}" for e in lines))
    jl = (run / "jail.log").read_text() if (run / "jail.log").exists() else ""
    print(f"{name}: jail log {len(jl.splitlines())} line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
