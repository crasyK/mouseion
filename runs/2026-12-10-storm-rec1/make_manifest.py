"""Write manifest.json for tools/verify.py from the trials fetched off the PC (PR-Agent's make_manifest.py).

    python3 -I runs/2026-12-10-storm-rec1/make_manifest.py <trials dir>...    (from the repository root)

<trials dir>: a job folder copied from the PC (~/mouseion/storm/jobs/<job>/, results/ not needed), holding
<trial>/mouseion-world.jsonl. Each world log is copied next to its recording as
recordings/openrouter/<trial>.world.jsonl; the rebuild replays every recording once and the manifest takes that
verdict as the expectation (an honest record).
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path.cwd()
RUNNER = [".venv/bin/python", "harnesses/storm/1.1.1/run.py", "replay"]
recs = []
for job in map(Path, sys.argv[1:]):
    for t in sorted(p for p in job.iterdir() if (p / "mouseion-world.jsonl").exists()):
        rec, world = f"recordings/openrouter/{t.name}.jsonl", f"recordings/openrouter/{t.name}.world.jsonl"
        if not (ROOT / rec).exists():
            print(t.name, "no recording")
            continue
        shutil.copyfile(t / "mouseion-world.jsonl", ROOT / world)
        out = subprocess.run(RUNNER + [rec, "--world", world], capture_output=True, text=True).stdout.splitlines()
        tok = next(x for x in out if x.startswith(("TOKEN-", "NOT TOKEN"))).split(" (")[0].split(":")[0]
        wir = next(x for x in out if x.startswith(("WIRE-", "NOT WIRE"))).split(" (")[0].split(":")[0]
        recs.append({"recording": f"openrouter/{t.name}", "args": ["--world", world], "expect": tok, "expect_wire": wir})
        print(t.name, tok, wir)
m = {"entry": "storm/1.1.1", "runner": RUNNER,
     "note": "storm/1.1.1 recording run 1 (specialized round 2, batch 3, decision 35; recorded 2026-12-10 on the gaming "
             "PC through the OpenRouter proxy, z-ai/glm-5.3-flash): STORM's article pipeline over a FreshWiki corpus "
             "(VectorRM), a smoke and 10 topics; each recording's world log is <recording>.world.jsonl beside it; "
             "expectations are the first replay's verdicts (README: Results).",
     "recordings": recs}
(ROOT / "runs/2026-12-10-storm-rec1/manifest.json").write_text(json.dumps(m, indent=1) + "\n")
