#!/usr/bin/env python3
"""Run the shipped Goose 1.61.1 binary on one scenario, offline, and keep what the recording proxy recorded.

    python3 -I capture.py <goose binary> <netjail binary> <scenario.json> <scratch dir>

Chain: Goose (Harbor 0.27.0's command, config.yaml, recipe and environment, with our wrapper's changes:
runs/2026-11-27-goose-rec1/mouseion_goose.py) in `netjail` (loopback only, every other connect/send refused and
logged, DNS trapped also through write/writev) → a test instance of Mouseion's recorder (`proxy/recorder.py`, on
127.0.0.1) → `kit_stub.py` (scripted Chat Completions answers, on 127.0.0.1). Nothing leaves the machine; no model
is called; the only commands Goose runs are the scenario's own (harmless: `echo`, `printf`, `ls`, `seq` in a scratch
folder). Writes `<scratch>/<name>/recording.jsonl` (the proxy's lines for the trial), `stdout.txt` (Goose's stream
JSON), `stderr.txt`, `jail.log`, `stub.jsonl`, and `home/` (Goose's home after the run).

Scenario members: `name`, `task`, `replies`, `compact` (kit_stub.py), `files` (seeded in the task folder),
`provider` (`kit`, the wrapper's custom provider, default; `openai`, Harbor's built-in one with `/v1` stripped),
`context_limit` (the provider file's, default none: as shipped), `env` (extra variables), `timeout`.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml  # PyYAML, as Harbor's adapter dumps the recipe

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import capture  # noqa: E402
from mouseion_lib.capture import KEY  # noqa: E402

# Harbor 0.27.0's configure(): written as is (the ${…} placeholders are literal; Goose reads the env).
CONFIG = """GOOSE_MODEL: ${GOOSE_MODEL}
GOOSE_PROVIDER: ${GOOSE_PROVIDER}
extensions:
  developer:
    bundled: true
    display_name: Developer
    enabled: true
    name: developer
    timeout: 300
    type: builtin
  todo:
    bundled: true
    display_name: Todo
    enabled: true
    name: todo
    type: platform
  summon:
    bundled: true
    display_name: Summon
    enabled: true
    name: summon
    type: platform
"""
INSTRUCTIONS = ("You are given a task and you need to complete it. Act autonomously. You will not receive any feedback "
                "on your progress, so you must use your own tools to complete the task without any intervention.")


def recipe(task: str) -> str:
    """Harbor's `_create_recipe_yaml` (no MCP servers)."""
    return yaml.dump({"version": "1.0.0", "title": "runtime-task", "description": "task recipe",
                      "instructions": INSTRUCTIONS, "prompt": task,
                      "extensions": [{"type": "builtin", "name": "developer"}, {"type": "platform", "name": "todo"}]})


def provider_file(base_url: str, context_limit: int | None) -> str:
    """The wrapper's custom provider (the user's decision: `reasoning_effort: "high"` through `request_params`)."""
    model: dict = {"name": "kit.glm-5.3-flash"}
    if context_limit:
        model["context_limit"] = context_limit
    model["request_params"] = {"reasoning_effort": "high"}
    return json.dumps({"name": "kit", "engine": "openai", "display_name": "KIT", "api_key_env": "KIT_API_KEY",
                       "base_url": base_url, "models": [model], "supports_streaming": True}, indent=2) + "\n"


def main() -> int:
    goose, jail, scen_path, scratch = (Path(a).resolve() for a in sys.argv[1:5])
    scen = json.loads(scen_path.read_text())
    name = scen["name"]
    run = scratch / name
    shutil.rmtree(run, ignore_errors=True)
    for d in ("app", "home/.config/goose/custom_providers", "rec", "proxy", "logs"):
        (run / d).mkdir(parents=True)
    for rel, text in scen.get("files", {}).items():  # seed files in the task folder
        p = run / "app" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (run / "script.json").write_text(json.dumps(scen))
    trial = f"goose-{name}"
    stub, rec, base = capture.start(run, trial, stub_script=HERE / "kit_stub.py")
    host = base.removesuffix("/v1")  # the wrapper strips /v1 (Goose appends v1/chat/completions)
    home = run / "home"
    (home / ".config" / "goose" / "config.yaml").write_text(CONFIG)
    (home / "runtime-recipe.yaml").write_text(recipe(scen["task"]))
    provider = scen.get("provider", "kit")
    if provider == "kit":
        (home / ".config" / "goose" / "custom_providers" / "kit.json").write_text(
            provider_file(host, scen.get("context_limit")))
    try:
        # Harbor's exec environment (the container's) plus the adapter's variables and the wrapper's changes
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8",
               "OPENAI_API_KEY": KEY, "OPENAI_HOST": host, "GOOSE_MODEL": "kit.glm-5.3-flash",
               "GOOSE_PROVIDER": provider, "GOOSE_THINKING_EFFORT": "high",
               "XDG_DATA_HOME": str(run / "logs" / "xdg-data"), "XDG_STATE_HOME": str(run / "logs" / "xdg-state"),
               "GOOSE_DISABLE_KEYRING": "true", "GOOSE_TELEMETRY_OFF": "1"}
        if provider == "kit":
            env["KIT_API_KEY"] = KEY
        env.update(scen.get("env", {}))
        for k in [k for k, v in env.items() if v is None]:
            del env[k]
        cmd = [str(jail), str(run / "jail.log"), str(goose), "run", "--recipe", str(home / "runtime-recipe.yaml"),
               "--output-format", "stream-json"]
        t0 = time.time()
        p = subprocess.Popen(cmd, cwd=run / "app", env=env, stdin=subprocess.DEVNULL,
                             stdout=open(run / "stdout.txt", "w"), stderr=open(run / "stderr.txt", "w"),
                             start_new_session=True)
        try:
            code = p.wait(timeout=scen.get("timeout", 120))
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGTERM)
            time.sleep(2)
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            code = "timeout"
        print(f"{name}: goose exit {code} after {time.time() - t0:.1f} s")
        time.sleep(1.0)  # the proxy notices a client that hung up within 0.5 s
    finally:
        capture.stop(stub, rec)
    lines = capture.keep(run, trial)
    if lines is None:
        print(f"{name}: nothing recorded")
        return 1
    show = []
    for e in lines:
        tag = f"{e.get('method')} {e.get('url_path')} {e.get('status')}"
        if e.get("client_disconnected"):
            tag += " (client hung up)"
        show.append(tag)
    print(f"{name}: {len(lines)} recorded request(s): " + ", ".join(show))
    root = run / "rec" / "_root.jsonl"
    if root.exists():
        print(f"{name}: root log: {len(root.read_text().splitlines())} line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
