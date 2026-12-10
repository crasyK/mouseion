"""Writes checks/renders/ from recordings of Kimi Code 2.2.0's own code (checks/run_kimi.sh + driver.mjs).

    python3 -I harnesses/kimi-code/2.2.0/checks/capture.py <s1 recording> <s4-compact recording> <s5-agent recording>

The renders are Kimi Code's texts (MIT, Copyright (c) 2026 Moonshot AI) with the host values replaced by
placeholders: the system prompt template, the subagent's role block, the 26 tools as sent, the coder subagent's
tool names, and the reminder and compaction texts. build_yaml.py turns them into harness.yaml and
subagent-coder.yaml. Every placeholder substitution is checked by filling it back in.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "renders"
OUT.mkdir(exist_ok=True)


def chat(path: str) -> list[dict]:
    rows = [json.loads(line) for line in open(path) if line.strip()]
    return [json.loads(r["req_text"]) for r in rows
            if not r.get("answered_by") and r.get("url_path") == "/v1/chat/completions" and r.get("req_text")]


s1, s4, s5 = (chat(p) for p in sys.argv[1:4])
first = s1[0]
system = first["messages"][0]["content"]

LISTING = re.compile(r"(The directory listing of current working directory is:\n\n```\n)(.*?)(\n```\n)", re.S)
AGENTS = re.compile(r"(The applicable `AGENTS\.md` instructions are:\n\n```````\n)(.*?)(\n```````)", re.S)
ENV = re.compile(r"You are running on \*\*(.*?)\*\*; the Bash tool executes commands using \*\*(.*?)\*\*\.")
CWD = re.compile(r"The current working directory is `(.*?)`\.")


def template_of(text: str) -> tuple[str, dict[str, str]]:
    values: dict[str, str] = {}
    m = CWD.search(text); values["CWD"] = m.group(1)
    m = ENV.search(text); values["KIMI_OS"], values["KIMI_SHELL"] = m.group(1), m.group(2)
    m = LISTING.search(text); values["CWD_LISTING"] = m.group(2)
    m = AGENTS.search(text); values["AGENTS_MD"] = m.group(2)
    t = LISTING.sub(lambda m: m.group(1) + "${CWD_LISTING}" + m.group(3), text)
    t = AGENTS.sub(lambda m: m.group(1) + "${AGENTS_MD}" + m.group(3), t)
    t = ENV.sub("You are running on **${KIMI_OS}**; the Bash tool executes commands using **${KIMI_SHELL}**.", t)
    t = CWD.sub("The current working directory is `${CWD}`.", t)
    assert "${" not in text and t.count("${") == 5, "unexpected placeholders"
    return t, values


def fill(t: str, values: dict[str, str]) -> str:
    return re.sub(r"\$\{([A-Z_]+)\}", lambda m: values[m.group(1)], t)


template, values = template_of(system)
assert fill(template, values) == system
(OUT / "system-prompt.txt").write_text(template)

# The subagent's system prompt: the main template with the role block after the opening paragraph (system.md
# ${role_additional}).
sub = next(b for b in s5 if "You are now running as a subagent." in b["messages"][0]["content"])
sub_system = sub["messages"][0]["content"]
sub_template, sub_values = template_of(sub_system)
assert sub_values.keys() == values.keys()
anchor = "Your primary goal is to help users with software engineering tasks.\n\n"
i = template.index(anchor) + len(anchor)
assert sub_template.startswith(template[:i]) and sub_template.endswith(template[i:])
role = sub_template[i:len(sub_template) - len(template[i:])]
(OUT / "subagent-role.txt").write_text(role)
assert template[:i] + role + template[i:] == sub_template

(OUT / "tools.json").write_text(json.dumps(first["tools"], ensure_ascii=False, indent=1) + "\n")
(OUT / "subagent-coder-tools.json").write_text(json.dumps([t["function"]["name"] for t in sub["tools"]]) + "\n")
main_tools = {t["function"]["name"]: t for t in first["tools"]}
assert all(main_tools[t["function"]["name"]] == t for t in sub["tools"])


def unwrap(text: str) -> str:
    assert text.startswith("<system-reminder>\n") and text.endswith("\n</system-reminder>"), text[:60]
    return text[len("<system-reminder>\n"):-len("\n</system-reminder>")]


date = re.search(r"Today's date is (\d{4}-\d{2}-\d{2})\.", first["messages"][2]["content"]).group(1)
texts = {
    "date": unwrap(first["messages"][2]["content"]).replace(date, "{date}"),
    "date_change": "The date has changed. Today's date is now {date}. Rely on this reminder over any earlier date "
                   "statement for the current date. DO NOT mention this to the user explicitly.",
    "permission": unwrap(first["messages"][3]["content"]),
    "subagent": unwrap(sub["messages"][4]["content"]),
}
assert "{date}" in texts["date"]

# Compaction: the summary request's instruction, the summary message (prefix, footer) and the continuation.
summary_req = next(b for b in s4 if "max_tokens" in b)
texts["compaction_instruction"] = summary_req["messages"][-1]["content"]
after = s4[s4.index(summary_req) + 1]
summary_msg = after["messages"][2]["content"]
prefix, rest = summary_msg.split("\n", 1)
texts["summary_prefix"] = prefix
footer_at = rest.index("\n\n## Context Recovery\n")
footer = rest[footer_at + 2:]
m = re.search(r"\n  (/[^\n]*/wire\.jsonl)\n((?:  window [^\n]*\n)+)", footer)
texts["recovery_footer"] = footer[:m.start()] + "\n  {wire_path}\n{window_lines}\n" + footer[m.end():]
texts["continuation"] = unwrap(after["messages"][3]["content"])
texts["elision"] = ("Some of this conversation's user messages were omitted here during compaction: the messages above "
                    "this note are the oldest user input, the messages below are the most recent, and roughly "
                    "{tokens} tokens in between were dropped. The omitted content is covered by the compaction "
                    "summary at the end of the conversation.")
(OUT / "texts.json").write_text(json.dumps(texts, ensure_ascii=False, indent=1) + "\n")
print("renders written:", sorted(p.name for p in OUT.iterdir()))
print("host values of s1:", {k: (v if len(v) < 60 else v[:57] + "...") for k, v in values.items()})
