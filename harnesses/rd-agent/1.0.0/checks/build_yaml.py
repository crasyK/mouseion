"""Build prompts.yaml (the hook `prompt`'s `with`) from R&D-Agent 1.0.0's own prompt files.

    python -I checks/build_yaml.py <rdagent package dir> [--check]

R&D-Agent's prompts are Jinja2 templates in YAML files, addressed as `<module path>:<key.key>` (rdagent/utils/agent/
tpl.py: load_content). prompts.yaml holds every file the data science loop reads, whole, under its module path
(`scenarios.data_science.share`, …), and the text file the pipeline evaluator injects (`…eval_tests.
submission_format_test`, a string), so an `{% include "scenarios.data_science.share:scen.role" %}` resolves as in
R&D-Agent. --check loads both and compares every value (prompts.yaml must hold the files' exact strings).
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

FILES = [  # module path (as T() resolves it) → file under the rdagent package
    "scenarios.data_science.scen.prompts",
    "scenarios.data_science.share",
    "scenarios.data_science.proposal.exp_gen.prompts",
    "scenarios.data_science.proposal.exp_gen.prompts_v2",
    "components.coder.data_science.pipeline.prompts",
    "scenarios.data_science.dev.runner.prompts",
    "scenarios.data_science.dev.prompts",
    "utils.agent.tpl",
    "utils.prompts",
    "components.coder.data_science.share.prompts",
]
TEXTS = [  # module path → a text file read whole (T(uri, ftype="txt")), held as a string
    "components.coder.data_science.pipeline.eval_tests.submission_format_test",
]
HEADER = """\
# R&D-Agent 1.0.0's prompt templates, whole files under their module paths (checks/build_yaml.py made this file from
# the rdagent 1.0.0 wheel; do not edit by hand). The hook `prompt` renders them with Jinja2 as R&D-Agent's T(uri).r().
# MIT License, Copyright (c) Microsoft Corporation (NOTES.md).
"""


def load(pkg: Path) -> dict:
    out = {}
    for mod in FILES:
        p = pkg / (mod.replace(".", "/") + ".yaml")
        out[mod] = yaml.safe_load(p.read_text(encoding="utf-8"))
    for mod in TEXTS:
        out[mod] = (pkg / (mod.replace(".", "/") + ".txt")).read_text(encoding="utf-8")
    return out


def main() -> int:
    pkg = Path(sys.argv[1])
    here = Path(__file__).resolve().parents[1] / "prompts.yaml"
    data = load(pkg)
    if "--check" in sys.argv:
        mine = yaml.safe_load(here.read_text(encoding="utf-8"))
        ok = mine == data
        print("prompts.yaml", "matches" if ok else "DIFFERS FROM", "R&D-Agent's files")
        return 0 if ok else 1
    text = HEADER + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100000)
    here.write_text(text, encoding="utf-8")
    assert yaml.safe_load(text) == data
    print(f"wrote {here} ({len(text)} bytes, {len(FILES) + len(TEXTS)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
