#!/usr/bin/env python3
"""Collect the deferred tools' declarations from Nod's recorded requests into tools/<name>.json.

Nod's direct tools (the first request's 18) were taken from the smoke; a deferred tool enters a request only once
nod_tool_search or a companion loaded it, so its text and schema are taken from the first request that offers it.
Each deferred tool's file carries `offered: "${LOADED_<NAME>}"` (harness.yaml). A tool offered with two different
declarations across the recordings is an error. Prints the harness.yaml lines for the tools it wrote.
Usage: checks/collect-tools.py <recording.jsonl>...
"""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
direct = json.loads((HERE / "checks" / "direct-tools.json").read_text())
seen: dict[str, dict] = {}
for path in sys.argv[1:]:
    for line in open(path):
        e = json.loads(line)
        if not e.get("path", "").endswith("/chat/completions") or not e.get("req_text"):
            continue
        for t in json.loads(e["req_text"]).get("tools", []):
            f = t["function"]
            if f["name"] in direct:
                continue
            decl = {"description": f["description"], "input": f["parameters"]}
            if f["name"] in seen and seen[f["name"]] != decl:
                sys.exit(f"{f['name']}: two declarations ({path})")
            seen[f["name"]] = decl
for name, decl in seen.items():
    out = {"offered": "${LOADED_%s}" % name.upper(), **decl}
    (HERE / "tools" / f"{name}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(f"  {name}: {{$include: tools/{name}.json}}")
