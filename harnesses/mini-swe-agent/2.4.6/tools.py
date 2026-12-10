"""mini-swe-agent's one tool, `bash`, and the Jinja templates that turn its output and the model's format mistakes into
text (mini.yaml's observation_template and format_error_template; harness.yaml quotes them).

Ported from mini-swe-agent 2.4.6 (MIT, Copyright (c) 2025 Kilian A. Lieret and Carlos E. Jimenez):
environments/local.py (how a command runs), models/utils/actions_toolcall.py (how its output is shown).

`run_command` is a stub that refuses: Mouseion's runners never execute model-chosen commands on the homeserver.
A real environment (a container) implements it with LocalEnvironment's rules, which `observation` then renders:
`subprocess.Popen(command, shell=True, cwd=<cwd or os.getcwd()>, env=os.environ | {PAGER: cat, MANPAGER: cat,
LESS: -R, PIP_PROGRESS_BAR: off, TQDM_DISABLE: 1}, stdout=PIPE, stderr=STDOUT, text, utf-8 with errors=replace,
start_new_session=True)`, a 30-s timeout (the process group is killed, its partial output kept), every command in a
fresh `/bin/sh -c`.
"""
from __future__ import annotations

from typing import Any

from jinja2 import StrictUndefined, Template

# mini.yaml (2.4.6) model.observation_template, verbatim
OBSERVATION_TEMPLATE = """\
{%- if output.output | length < 10000 -%}
{
  "returncode": {{ output.returncode }},
  "output": {{ output.output | tojson }}
  {%- if output.exception_info %}, "exception_info": {{ output.exception_info | tojson }}{% endif %}
}
{%- else -%}
{
  "returncode": {{ output.returncode }},
  "output_head": {{ output.output[:5000] | tojson }},
  "output_tail": {{ output.output[-5000:] | tojson }},
  "elided_chars": {{ output.output | length - 10000 }},
  "warning": "Output too long."
  {%- if output.exception_info %}, "exception_info": {{ output.exception_info | tojson }}{% endif %}
}
{%- endif -%}
"""

NOT_EXECUTED = {"output": "", "returncode": -1, "exception_info": "action was not executed"}
SUBMIT_LINE = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"


def render(template: str, **values: Any) -> str:
    """mini-swe-agent renders every template so: jinja2.Template(t, undefined=StrictUndefined).render(...)."""
    return Template(template, undefined=StrictUndefined).render(**values)


def observation(output: dict[str, Any], template: str = OBSERVATION_TEMPLATE) -> str:
    """The tool message's content for one command's output {output, returncode, exception_info}."""
    return render(template, output=output)


def timeout_output(command: str, partial: str, timeout: int = 30) -> dict[str, Any]:
    """LocalEnvironment.execute after subprocess.TimeoutExpired (the text is CPython's TimeoutExpired.__str__)."""
    return {"output": partial, "returncode": -1,
            "exception_info": f"An error occurred while executing the command: Command '{command}' timed out after "
                              f"{timeout} seconds"}


def submitted(output: dict[str, Any]) -> str | None:
    """LocalEnvironment._check_finished: the submission when the output's first line is the submit line and the
    command exited 0, else None."""
    lines = output.get("output", "").lstrip().splitlines(keepends=True)
    if lines and lines[0].strip() == SUBMIT_LINE and output.get("returncode") == 0:
        return "".join(lines[1:])
    return None


def output_from_observation(text: str) -> dict[str, Any] | None:
    """The {output, returncode} an observation was rendered from, where it can be told (the short form)."""
    import json
    try:
        v = json.loads(text)
    except ValueError:
        return None
    if isinstance(v, dict) and "output" in v and "returncode" in v:
        return {"output": v["output"], "returncode": v["returncode"]}
    return None


def run_command(command: str) -> dict[str, Any]:
    raise RuntimeError("Mouseion's bare runner does not execute model-chosen commands (tools.py)")
