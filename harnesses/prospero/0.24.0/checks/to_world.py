#!/usr/bin/env python3
"""A trial's world log from Prospero's state directory (the tar of ~/.local/state/prospero the Harbor wrapper and
checks/pc/run.sh save): every session's directory, its events.jsonl entries in order and its spill files (out/*.log:
a shell command's raw output, before Prospero cleans and cuts it) as base64. run.py replay --world reads it.

    to_world.py <home.tgz> <world.jsonl> [--home /root]

The tar holds .local/state/prospero/… (checks/pc/run.sh, relative to /root) or <home>/.local/state/prospero/… (the
Harbor wrapper's `tar ~/.local/state/prospero`, leading slash dropped): there the home is read from the path.

Lines: {"session": "<absolute session dir>"}, {"event": {...}}, {"spill": "out/<call>.log", "b64": "..."}.
The tar is read without extracting it (it is the trial's output: untrusted).
"""
import base64
import json
import sys
import tarfile

src, dst = sys.argv[1], sys.argv[2]
given = sys.argv[sys.argv.index("--home") + 1] if "--home" in sys.argv else "/root"
PRE = ".local/state/prospero/sessions/"
sessions: dict[str, dict] = {}
home = given
with tarfile.open(src) as t:
    for m in t.getmembers():
        name = m.name[2:] if m.name.startswith("./") else m.name
        at = name.find(PRE)
        if not m.isfile() or at < 0 or at and name[at - 1] != "/":
            continue
        if at:
            home = "/" + name[:at - 1]
        sid, _, rest = name[at + len(PRE):].partition("/")
        s = sessions.setdefault(sid, {"events": b"", "spills": {}})
        data = t.extractfile(m).read()
        if rest == "events.jsonl":
            s["events"] = data
        elif rest.startswith("out/"):
            s["spills"][rest] = data
with open(dst, "w") as out:
    for sid in sorted(sessions):
        s = sessions[sid]
        out.write(json.dumps({"session": f"{home}/{PRE}{sid}"}) + "\n")
        for line in s["events"].decode("utf-8", "replace").splitlines():
            if line.strip():
                out.write(json.dumps({"event": json.loads(line)}, ensure_ascii=False) + "\n")
        for k in sorted(s["spills"]):
            out.write(json.dumps({"spill": k, "b64": base64.b64encode(s["spills"][k]).decode()}) + "\n")
