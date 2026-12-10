#!/usr/bin/env python3
"""Turn recordings of Codex's own requests (capture.py) into the texts the harness file is built from (renders/).

    python3 -I render.py <s1-basic recording> <s4-compact recording> <s9-agents-md recording>

Host values become placeholders: the cwd ${CWD}, the date ${DATE}, the shell's name ${SHELL_NAME}, the IANA time zone
${TZ_NAME}, the Codex home ${CODEX_HOME}, an AGENTS.md's text ${AGENTS_MD}. Writes base-instructions.txt, skills.txt,
permissions.txt, environment.txt, agents-md.txt, compact-prompt.txt, summary-prefix.txt, tools.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "renders"


def requests(path: str) -> list[dict]:
    return [json.loads(json.loads(l)["req_text"]) for l in open(path) if l.strip()]


def env_values(env: str) -> dict:
    m = re.search(r"<cwd>(.*)</cwd>\n  <shell>(.*)</shell>\n  <current_date>(.*)</current_date>\n  <timezone>(.*)</timezone>", env)
    return {"CWD": m[1], "SHELL_NAME": m[2], "DATE": m[3], "TZ_NAME": m[4]}


def main() -> int:
    s1, s4, s9 = (requests(p) for p in sys.argv[1:4])
    first = s1[0]
    inp = first["input"]
    base = inp[0]["content"][0]["text"]
    skills, perms = (p["text"] for p in inp[1]["content"])
    env = inp[2]["content"][0]["text"]
    v = env_values(env)
    home = re.search(r"- `r0` = `(.*)/skills/\.system`", skills)[1]
    OUT.mkdir(exist_ok=True)
    (OUT / "base-instructions.txt").write_text(base)
    (OUT / "skills.txt").write_text(skills.replace(home, "${CODEX_HOME}"))
    (OUT / "permissions.txt").write_text(perms)
    env_t = env
    for name in ("CWD", "SHELL_NAME", "DATE", "TZ_NAME"):
        env_t = env_t.replace(f">{v[name]}<", f">${{{name}}}<")
    (OUT / "environment.txt").write_text(env_t)
    # AGENTS.md: the first part of the environment message (s9-agents-md seeds "# Rules\nAlways answer in one word.\n")
    a = s9[0]["input"][2]["content"][0]["text"]
    v9 = env_values(s9[0]["input"][2]["content"][1]["text"])
    seeded = "# Rules\nAlways answer in one word.\n"
    assert seeded in a, a
    (OUT / "agents-md.txt").write_text(a.replace(v9["CWD"], "${CWD}").replace(seeded, "${AGENTS_MD}"))
    # compaction: the summary request's last item, and the summary message after it
    comp = s4[1]["input"][-1]
    assert comp.get("role") == "user" and "id" not in comp, comp
    (OUT / "compact-prompt.txt").write_text(comp["content"][0]["text"])
    summ = s4[2]["input"][4]["content"][0]["text"]
    prefix = summ.split("\n")[0]
    (OUT / "summary-prefix.txt").write_text(prefix)
    (OUT / "tools.json").write_text(json.dumps(first["tools"], ensure_ascii=False, indent=1) + "\n")
    print(f"renders written: base {len(base)} chars, {len(first['tools'])} tools, host values {v}, CODEX_HOME {home}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
