"""The static check's scenarios: every task of the recording run (runs/2026-12-10-pr-agent-rec1/tasks.json) with its
commands, plus a few edge cases, each captured from PR-Agent's own code offline (checks/capture.py):

    python3 -I checks/scenarios.py <pr-agent venv python> <world dir (the bundles; tasks.json in it or beside it)> <scratch> <out>

Each scenario clones its task's bundle afresh into <scratch>, checks out the PR branch with `main` as the target,
and writes <out>/<name>/ (recording.jsonl, world.jsonl, meta.json, stub.jsonl). Canned replies: a valid describe
YAML, a valid review YAML, a plain answer; scenario `errors` scripts a 503 then a 200 (the same request again) and an
empty answer (one more try), `badyaml` a review reply that isn't YAML (the command fails; no fallback model).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DESCRIBE = ("```yaml\ntype:\n- Bug fix\ndescription: |\n  - Fixes the reported problem\n  - Adds a test\n"
            "title: |\n  Fix the reported problem\n```")
REVIEW = ("```yaml\nreview:\n  estimated_effort_to_review_[1-5]: 2\n  relevant_tests: |\n    Yes\n"
          "  key_issues_to_review: []\n  security_concerns: |\n    No\n```")
ASK = "The new code handles it: see the added branch. ü ✓"


def reply_for(cmd: list[str]) -> dict:
    return {"content": {"describe": DESCRIBE, "ask": ASK}.get(cmd[0], REVIEW)}


def main() -> int:
    py, world, scratch, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
    tj = world / "tasks.json" if (world / "tasks.json").exists() else world.parent / "tasks.json"  # the run folder's layout
    tasks = json.loads(tj.read_text())
    scen = []
    for t in tasks:
        scen.append({"name": t["task"], "task": t, "commands": t["commands"],
                     "replies": [reply_for(c) for c in t["commands"]]})
    t0 = next(t for t in tasks if t["task"] == "agents__3608")
    scen.append({"name": "errors", "task": t0, "commands": [["review"], ["describe"]],
                 "replies": [{"status": 503, "error": "upstream busy"}, reply_for(["review"]),
                             {"content": ""}, reply_for(["describe"])]})
    scen.append({"name": "badyaml", "task": t0, "commands": [["review"]], "replies": [{"content": "no yaml: here"}]})
    out.mkdir(parents=True, exist_ok=True)
    for s in scen:
        t = s.pop("task")
        repo = scratch / s["name"] / t["repo_name"]
        shutil.rmtree(repo.parent, ignore_errors=True)
        repo.parent.mkdir(parents=True)
        subprocess.run(["git", "clone", "-q", "-b", t["branch"], str(world / f"{t['task']}.bundle"), str(repo)],
                       check=True)
        subprocess.run(["git", "-C", str(repo), "branch", "-q", "main", "origin/main"], check=True)
        sf = scratch / s["name"] / "scenario.json"
        sf.write_text(json.dumps(s))
        subprocess.run([sys.executable, "-I", str(HERE / "capture.py"), py, str(repo), str(sf), str(out / s["name"])],
                       check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
