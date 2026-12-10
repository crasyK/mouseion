#!/usr/bin/env python3
"""Write the specialized pilot's run manifests (decisions 33-34) from the trials fetched off the PC.

    python3 tools/pilot-manifest.py <entry> [--fetch]

<entry>: aide, browser-use, pine or open-deep-research. --fetch first copies the entry's job folders from the PC
(~/mouseion/<x>/jobs/<job>{-smoke,}/, without AIDE's workspaces) into data/pilot-trials/<entry>/ (gitignored; ODR's
hold the decrypted questions and stay local). Each trial's world log is copied next to its recording as
recordings/<trial>.world.jsonl (pine: .world.json), the copy replays every recording once, and the manifest gets
that verdict as the expectation (an honest record: a recording that isn't identical is listed with what it gave,
and the run's README says why). Trials without a recording (no model request reached the proxy) are listed in the
manifest's "unrecorded" with their exit code.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PC = os.environ.get("MOUSEION_PC", "user@192.0.2.3")  # the recording PC (ssh login)
NODE_BIN = os.environ.get("NODE22_BIN", os.path.expanduser("~/.nvm/versions/node/v22.23.1/bin"))
E = {
    "aide": dict(entry="aide/0.2.2", run="2026-12-10-aide-rec1", jobs="mouseion/aide/jobs", job="aide-0.2.2-rec1",
                 runner=[".venv/bin/python", "harnesses/aide/0.2.2/run.py", "replay"], world="mouseion-world.jsonl",
                 ext=".world.jsonl", flag="--world"),
    "browser-use": dict(entry="browser-use/1.0.12", run="2026-12-10-browser-use-rec1", jobs="mouseion/browser-use/jobs",
                        job="browser-use-1.0.12-rec1",
                        runner=[".venv/bin/python", "harnesses/browser-use/1.0.12/run.py", "replay"],
                        world="world.jsonl", ext=".world.jsonl", flag="--world"),
    "pine": dict(entry="pine/0.85.0", run="2026-12-10-pine-rec1", jobs="mouseion/pine/jobs", job="pine-0.85.0-rec1",
                 runner=["node", "--import", "tsx", "harnesses/pine/0.85.0/run.ts", "replay"], world="world.json",
                 ext=".world.json", flag="--world"),
    "open-deep-research": dict(entry="open-deep-research/1b7d2e8", run="2026-12-10-open-deep-research-rec1",
                               jobs="mouseion/odr/jobs", job="odr-1b7d2e8-rec1",
                               runner=[".venv/bin/python", "harnesses/open-deep-research/1b7d2e8/run.py", "replay"],
                               world="mouseion-world.jsonl", ext=".world.jsonl", flag="--world",
                               # the seven questions again with ODR's output limits at 32,000 (2026-12-10, the user)
                               extra_jobs=["odr-1b7d2e8-rec1b"]),
}
TOKEN = re.compile(r"^(NOT IDENTICAL|NOT TOKEN-IDENTICAL|TOKEN-IDENTICAL(?: AS FAR AS RECORDED)?)", re.M)
WIRE = re.compile(r"^(NOT WIRE-IDENTICAL|WIRE-IDENTICAL(?: AS FAR AS RECORDED)?)", re.M)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("entry", choices=sorted(E))
    ap.add_argument("--fetch", action="store_true")
    a = ap.parse_args()
    e = E[a.entry]
    local = ROOT / "data" / "pilot-trials" / a.entry
    local.mkdir(parents=True, exist_ok=True)
    jobs = [e["job"] + "-smoke", e["job"], *e.get("extra_jobs", [])]
    if a.fetch:
        for j in jobs:
            subprocess.run(["rsync", "-a", "--exclude", "workspaces", "-e", "ssh -o BatchMode=yes",
                            f"{PC}:{e['jobs']}/{j}", str(local) + "/"], check=False)
    env = {"PATH": f"{NODE_BIN}:/usr/bin:/bin"}
    items, unrecorded = [], []
    for j in jobs:
        for t in sorted((local / j).glob("*__*")):
            if not t.is_dir():
                continue
            trial = json.loads((t / "trial.json").read_text()) if (t / "trial.json").exists() else {}
            # The smokes went through KIT (recordings/), the mains through OpenRouter (recordings/openrouter/,
            # 2026-12-09, the user); a manifest names the latter `openrouter/<trial>`.
            sub = next((d for d in ("", "openrouter/") if (ROOT / "recordings" / f"{d}{t.name}.jsonl").exists()), "")
            rec = ROOT / "recordings" / f"{sub}{t.name}.jsonl"
            if not rec.exists() or rec.stat().st_size == 0:
                unrecorded.append({"trial": t.name, "job": j, "exit": trial.get("exit")})
                continue
            world = ROOT / "recordings" / f"{sub}{t.name}{e['ext']}"
            if (t / e["world"]).exists():
                shutil.copyfile(t / e["world"], world)
            args = [e["flag"], f"recordings/{sub}{t.name}{e['ext']}"] if world.exists() else []
            res = subprocess.run([*e["runner"], str(rec.relative_to(ROOT)), *args], cwd=ROOT, capture_output=True,
                                 text=True, timeout=1800, env={**env, "HOME": str(Path.home())})
            out = res.stdout + res.stderr
            tok = TOKEN.search(out)
            wire = WIRE.search(out)
            item = {"recording": f"{sub}{t.name}", "args": args, "expect": tok.group(1) if tok else "no verdict"}
            if wire:
                item["expect_wire"] = wire.group(1)
            items.append(item)
            print(f"{t.name}: {item['expect']} / {item.get('expect_wire', '-')} (exit {trial.get('exit')})")
    m = {"entry": e["entry"], "runner": e["runner"],
         "note": f"{e['entry']} recording run 1 (specialized pilot, decisions 33-34, recorded 2026-12-09/10 on the "
                 f"gaming PC): smoke, then the tasks; expectations are the first replay's verdicts (README: The run).",
         "recordings": items}
    if unrecorded:
        m["unrecorded"] = unrecorded
    (ROOT / "runs" / e["run"] / "manifest.json").write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
    print(f"runs/{e['run']}/manifest.json: {len(items)} recordings, {len(unrecorded)} trials without one")
    return 0


if __name__ == "__main__":
    sys.exit(main())
