"""One trial of the recording run, inside the trial container: a task's pull request and its commands.

    python -I /opt/mouseion/trial.py <task>          # out: /out (world.jsonl, pra.out, trial-commands.json)

Clones /opt/mouseion/world/<task>.bundle (its sha256 checked against tasks.json) into /work/<repo name> on the PR's
head branch, makes `main` (the target branch) a local branch, then runs the task's commands one after another, each
as its own process the way the `pr-agent` console script would (`pr-agent --pr_url=main <command> …`, here through
mouseion_pra.py, which adds the settings and the world log), in the repository, all into the same world log. A
failing command doesn't stop the next one. The model endpoint and key come from the environment (OPENAI__API_BASE,
OPENAI__KEY: the forwarder and a placeholder).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
task = sys.argv[1]
t = next(x for x in json.loads((HERE / "tasks.json").read_text()) if x["task"] == task)
bundle = HERE / "world" / f"{task}.bundle"
assert hashlib.sha256(bundle.read_bytes()).hexdigest() == t["bundle_sha256"], "bundle differs from tasks.json"
repo = Path("/work") / t["repo_name"]
subprocess.run(["git", "clone", "-q", "-b", t["branch"], str(bundle), str(repo)], check=True)
subprocess.run(["git", "-C", str(repo), "branch", "-q", "main", "origin/main"], check=True)
out = Path("/out")
env = {**os.environ, "MOUSEION_WORLD_LOG": str(out / "world.jsonl")}
done = []
for cmd in t["commands"]:
    with open(out / "pra.out", "a") as f:
        f.write(f"===== {' '.join(cmd)}\n")
        f.flush()
        r = subprocess.run([sys.executable, str(HERE / "mouseion_pra.py"), "--pr_url=main", *cmd], cwd=repo, env=env,
                           stdout=f, stderr=subprocess.STDOUT)
    done.append({"command": cmd, "exit": r.returncode})
    (out / "trial-commands.json").write_text(json.dumps(done, indent=1) + "\n")
sys.exit(0 if all(d["exit"] == 0 for d in done) else 1)
