"""Writes node.yaml, the `with` of harness.yaml's pre_request hook `node`: the search settings and AIDE ML 0.2.2's four
request texts (draft, improve, debug, review), made by AIDE's own code
with a sentinel in place of every value, the sentinels then written as Fausth host-value placeholders.

    <aide venv>/bin/python -I checks/build_yaml.py <out node.yaml>

AIDE builds each request as a dict of sections and compiles it to Markdown (backend.utils.compile_prompt_to_md):
a str section is written stripped plus "\\n", a list as "- item" lines plus "\\n\\n", a dict as headers one level
deeper; the sections are joined with "\\n". The agent's own methods (_draft, _improve, _debug, parse_exec_result)
run here unchanged with the recording run's settings (runs/2026-12-10-aide-rec1/record-aide.sh: exec.timeout=300,
the other agent settings at their defaults: k_fold_validation 5, expose_prediction False, data_preview True). The
host values (harness.yaml `host_values`, NOTES.md):

  TASK, MEMORY, DATA_PREVIEW   a section's body as compile_prompt_to_md writes it: the text stripped plus "\\n"
                               (TASK: the task dict compiled one level down, "## Task goal\\n\\n...")
  PACKAGES                     the shuffled package list, "`a`, `b`, ..."
  TIMEOUT                      humanize.naturaldelta(exec.timeout)
  PARENT_CODE, PARENT_OUTPUT   the chosen node's code and trimmed terminal output (improve, debug)
  NODE_CODE, NODE_OUTPUT       the new node's code and trimmed terminal output (review)

Only this file and the YAML layout are written here; checks/first_check.py renders the templates through the
engine and compares them with AIDE's requests byte for byte.
"""
import random
import sys
from pathlib import Path

from omegaconf import OmegaConf

import aide.agent as agent_mod
from aide.backend.utils import compile_prompt_to_md
from aide.journal import Journal, Node
from aide.utils.config import _load_cfg

OUT = Path(sys.argv[1])
RUN_ARGS = ["agent.code.model=kit.glm-5.3-flash", "agent.feedback.model=kit.glm-5.3-flash", "generate_report=False",
            "exec.timeout=300"]
S = {k: f"\x00{k}\x00" for k in ("TASK", "MEMORY", "DATA_PREVIEW", "PACKAGES", "TIMEOUT", "PARENT_CODE",
                                 "PARENT_OUTPUT", "NODE_CODE", "NODE_OUTPUT")}

cfg = OmegaConf.merge(_load_cfg(use_cli_args=False), OmegaConf.from_dotlist(RUN_ARGS))
journal = Journal()
journal.generate_summary = lambda include_code=False: S["MEMORY"]
a = agent_mod.Agent(task_desc=S["TASK"], cfg=cfg, journal=journal)
a.data_preview = S["DATA_PREVIEW"]
agent_mod.random.shuffle = lambda xs: xs.__setitem__(slice(None), [S["PACKAGES"]])
agent_mod.humanize.naturaldelta = lambda v: S["TIMEOUT"]
captured: dict[str, str] = {}


def capture(name):
    def q(prompt, retries=3):
        captured[name] = compile_prompt_to_md(prompt)
        return "plan", "code"
    return q


a.plan_and_code_query = capture("draft")
a._draft()
parent = Node(code=S["PARENT_CODE"], plan="p")
parent._term_out = [S["PARENT_OUTPUT"]]
a.plan_and_code_query = capture("improve")
a._improve(parent)
a.plan_and_code_query = capture("debug")
a._debug(parent)


def review_query(system_message, user_message, func_spec, model, temperature):
    captured["review"] = compile_prompt_to_md(system_message)
    return {"is_bug": True, "summary": "", "metric": None, "lower_is_better": True}


agent_mod.query = review_query
node = Node(code=S["NODE_CODE"], plan="p")
from aide.interpreter import ExecutionResult  # noqa: E402

a.parse_exec_result(node, ExecutionResult([S["NODE_OUTPUT"]], 1.0, None))


def placeholders(text: str) -> str:
    # str sections: the sentinel plus compile's "\n" is the value (so an empty memory is "\n", never a slot)
    for k in ("TASK", "MEMORY", "DATA_PREVIEW"):
        text = text.replace(S[k] + "\n", "${" + k + "}")
    text = text.replace("`" + S["PACKAGES"] + "`", "${PACKAGES}")
    for k in ("TIMEOUT", "PARENT_CODE", "PARENT_OUTPUT", "NODE_CODE", "NODE_OUTPUT"):
        text = text.replace(S[k], "${" + k + "}")
    assert "\x00" not in text and "$${" not in text, text
    return text


def block(name: str, text: str) -> str:
    """A YAML literal block scalar holding `text` exactly (checked by first_check.py through the engine's loader)."""
    chomp = "-" if not text.endswith("\n") else ("+" if text.endswith("\n\n") else "")
    body = text[:-1] if text.endswith("\n") and chomp == "" else text
    lines = body.split("\n") if chomp != "+" else text.rstrip("\n").split("\n") + [""] * (len(text) - len(text.rstrip("\n")) - 1)
    out = [f"{name}: |{chomp}"]
    out += [("  " + line) if line else "" for line in lines]
    return "\n".join(out) + "\n"


head = ("# The `with` of harness.yaml's hook `node`. AIDE ML 0.2.2's request texts (aide/agent.py: Agent._draft, _improve, _debug, parse_exec_result), compiled by\n"
        "# its compile_prompt_to_md with a sentinel for every value; written by checks/build_yaml.py, do not edit.\n"
        "# MIT License, Copyright (c) 2024 Weco AI Ltd (full notice in NOTES.md).\n"
        "# Settings: exec.timeout=300 (as TIMEOUT), k_fold_validation 5, expose_prediction False, data_preview True.\n"
        "# The search settings are AIDE's config (agent.steps as the recording run sets it, agent.search at its defaults);\n"
        "# run.py sets them from the run's own overrides when it loads the file.\n"
        "steps: 8\nnum_drafts: 5\ndebug_prob: 0.5\nmax_debug_depth: 3\n")
OUT.write_text(head + "".join(block(k, placeholders(captured[k])) for k in ("draft", "improve", "debug", "review")),
               "utf-8")
print(f"wrote {OUT}: " + ", ".join(f"{k} {len(placeholders(v))} chars" for k, v in captured.items()))
