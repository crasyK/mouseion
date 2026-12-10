"""Write manifest.json for tools/verify.py from the trials fetched off the PC.

    python3 -I runs/2026-12-10-pr-agent-rec1/make_manifest.py <trials dir>...    (from the repository root)

<trials dir>: a job folder copied from the PC (~/mouseion/pr-agent/jobs/<job>/), holding <trial>/world.jsonl. Each
world log is copied next to its recording as recordings/openrouter/<trial>.world.jsonl; the rebuild replays every
recording once and the manifest takes that verdict as the expectation (an honest record).
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path.cwd()
RUNNER = [".venv/bin/python", "harnesses/pr-agent/0.51.0/run.py", "replay"]
recs = []
for job in map(Path, sys.argv[1:]):
    for t in sorted(p for p in job.iterdir() if (p / "world.jsonl").exists()):
        rec, world = f"recordings/openrouter/{t.name}.jsonl", f"recordings/openrouter/{t.name}.world.jsonl"
        shutil.copyfile(t / "world.jsonl", ROOT / world)
        out = subprocess.run(RUNNER + [rec, "--world", world], capture_output=True, text=True).stdout.splitlines()
        tok = next(x for x in out if x.startswith(("TOKEN-", "NOT TOKEN"))).split(" (")[0].split(":")[0]
        wir = next(x for x in out if x.startswith(("WIRE-", "NOT WIRE"))).split(" (")[0].split(":")[0]
        recs.append({"recording": f"openrouter/{t.name}", "args": ["--world", world], "expect": tok, "expect_wire": wir})
        print(t.name, tok, wir)
m = {"entry": "pr-agent/0.51.0", "runner": RUNNER,
     "note": "pr-agent/0.51.0 recording run 1 (specialized round 2, decision 35; recorded 2026-12-10 on the gaming PC "
             "through the OpenRouter proxy): smoke, then 10 SWE-PRBench tasks; expectations are the first replay's "
             "verdicts (README: Results).",
     "recordings": recs}
(ROOT / "runs/2026-12-10-pr-agent-rec1/manifest.json").write_text(json.dumps(m, indent=1) + "\n")
