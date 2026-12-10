"""Write prompts.yaml (the `with` of harness.yaml's hook `command`) from PR-Agent 0.51.0's own templates and
template variables, as a reference run dumped them (checks/pra_side.py with PRA_DUMP_VARS: every
AttemptTokenBudget.fit_prompt_variable call's variables and the system and user templates):

    python3 -I checks/build_yaml.py <vars.jsonl> describe review ask > prompts.yaml

The distinct templates are named in the order they first appear in the dump (the static check's scenarios start with
a describe, then a review; the first ask comes later). Per command:
the Jinja2 system and user templates verbatim (PR-Agent's pr_reviewer_prompts.toml, pr_description_prompts.toml,
pr_questions_prompts.toml, as Dynaconf loaded them with the run's settings), and the variables that come from the
settings (constants for the run). The per-PR variables are left out; the host fills them (run.py): `title`,
`branch`, `description`, `language`, `diff`, `num_pr_files`, `date`, `include_file_summary_changes`, `questions`;
the review's four prompt-boundary markers carry a fresh random nonce each run (artifacts.prompt_boundary_markers)
and appear in the prompt only around commit messages, which the local git provider never gives: they are written
here as fixed placeholders, and the host checks they never reach a request.
"""
from __future__ import annotations

import json
import sys

import yaml

PER_PR = {"title", "branch", "description", "language", "diff", "num_pr_files", "date",
          "include_file_summary_changes", "questions"}
MARKERS = ("commit_messages_begin", "commit_messages_end", "commit_message_begin", "commit_message_end")


class Literal(str):
    pass


def literal(dumper, s):
    return dumper.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None)


def main() -> int:
    rows = [json.loads(x) for x in open(sys.argv[1], encoding="utf-8") if x.strip()]
    names = sys.argv[2:]
    # one entry per distinct pair of templates, named in order of first appearance; every fit of a template must
    # carry the same settings variables (they are constants of the run); the last fit's are kept
    groups: dict[tuple[str, str], dict] = {}
    for r in rows:
        key = (r["system_t"], r["user_t"])
        fixed = {k: x for k, x in r["vars"].items() if k not in PER_PR}
        for m in MARKERS:
            if m in fixed:
                fixed[m] = f"<<<{m.upper()}_NONCE>>>"
        if key in groups and groups[key]["fixed"] != fixed:
            raise SystemExit("a template's settings variables differ between fits: "
                             + ", ".join(k for k in fixed if fixed[k] != groups[key]["fixed"].get(k)))
        groups[key] = {**r, "fixed": fixed}
    if len(groups) != len(names):
        raise SystemExit(f"{len(groups)} templates in the dump, {len(names)} names given")
    groups = list(groups.values())
    out = {}
    for name, g in zip(names, groups):
        v = g["fixed"]
        out[name] = {"system": Literal(g["system_t"]), "user": Literal(g["user_t"]), "vars": v}
    yaml.add_representer(Literal, literal)
    text = yaml.dump(out, sort_keys=False, allow_unicode=True, width=1 << 20)
    back = yaml.safe_load(text)
    for name in names:
        assert back[name]["system"] == out[name]["system"] and back[name]["user"] == out[name]["user"], name
    head = ("# The `with` of harness.yaml's hook `command`: PR-Agent 0.51.0's prompt templates (Jinja2, rendered by the\n"
            "# host with SandboxedEnvironment(undefined=StrictUndefined) as PR-Agent renders them) and the variables the\n"
            "# run's settings fix. Written by checks/build_yaml.py from a reference run's dump; do not edit.\n"
            "# MIT License, Copyright (c) 2026 The PR Agent (full notice in NOTES.md).\n")
    sys.stdout.write(head + text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
