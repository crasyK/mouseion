"""Write harness.yaml from mini-swe-agent 2.4.6's own config (the packaged mini.yaml, which Harbor's `-c mini` loads).

    python3 -I checks/build_yaml.py <minisweagent/config/mini.yaml> <out harness.yaml>

The templates are copied as YAML literal blocks, line for line, so the strings the file holds are mini.yaml's; the
first check (first_check.py) compares them after loading. Everything else is written here by hand. harness.yaml is
the file of record; this script only says where its texts came from.
"""
from __future__ import annotations

import sys
from pathlib import Path

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
lines = SRC.read_text("utf-8").split("\n")


def block(key: str, end: str, indent: int) -> str:
    """The literal block under `  <key>: |` (indented 4 in mini.yaml) re-indented to `indent` spaces."""
    s, e = lines.index(f"  {key}: |"), lines.index(end)
    out = []
    for line in lines[s + 1:e]:
        assert line == "" or line.startswith("    "), line
        out.append(" " * indent + line[4:] if line else "")
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def comment(key: str, end: str) -> str:
    s, e = lines.index(f"  {key}: |"), lines.index(end)
    return "\n".join(("    #   " + line[4:]).rstrip() for line in lines[s + 1:e] if line.strip())


INSTANCE = block("instance_template", "  step_limit: 0", 8)
FORMAT_ERROR = block("format_error_template", "  model_kwargs:", 8)
SYSTEM = lines[lines.index("  system_template: |") + 1][4:]
OBSERVATION = comment("observation_template", "  format_error_template: |")

HEAD = f"""\
# mini-swe-agent 2.4.6 (github.com/SWE-agent/mini-swe-agent, tag v2.4.6, commit a83fcae82d2a08f0ee0c688f9d137b3566c097f8;
# PyPI wheel sha256 a35463c553ac825c7773b03cfa69cd44958e3af20155dcc5711fdf9e4c67cd54), as Harbor 0.27.0 runs it:
# `mini-swe-agent --yolo --exit-immediately --cost-limit 0 -c mini -c ...` with LiteLLM's `openai/` client (NOTES.md).
# Its texts are mini.yaml's, copied by checks/build_yaml.py. MIT License, Copyright (c) 2025 Kilian A. Lieret and
# Carlos E. Jimenez (full notice in NOTES.md).
#
# How the file maps (NOTES.md has the gap table):
# - prompt: mini.yaml's system_template, rendered (Jinja drops its final newline).
# - The user's message is mini.yaml's instance_template, rendered with the task and the machine's uname: the
#   user_prompt hook `instance` carries the template and its handler answers `replace` with the rendered message
#   (Fausth 0.7 §5.4; gap 2).
# - A reply that isn't a valid set of bash calls (no call, unparseable arguments, another tool, no `command`) is
#   dropped and answered with format_error_template as a plain user message; the third in a row ends the run: the
#   post_response hook `format_error` answers `retry` with the error (`wrap: false`) or, the third time, `end`
#   (Fausth 0.7 §5.4; gap 3).
# - A command whose output's first line is COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT (exit 0) ends the run: the
#   post_tool hook `submitted` answers `end`, and the run ends with `harness_end` (gap 4).
spec: harness/0.7.7
name: mini-swe-agent-2.4.6
prompt: {SYSTEM}
argument_text: as_sent   # LiteLLM sends the model's own argument text back, byte for byte (gap 5)
# Only `command`'s presence is checked (Fausth 0.7.3 §8; gap 6, SPEC-DIFF M5): a `command` that isn't a string
# reaches the tool (Popen fails, returncode -1), and the format_error hook answers a missing one first (gap 3).
check_arguments: required
tools:
  bash:
    # LocalEnvironment (environments/local.py): `subprocess.Popen(command, shell=True)` in a fresh /bin/sh, cwd the
    # process's, env os.environ plus mini.yaml's environment.env (PAGER=cat, MANPAGER=cat, LESS=-R,
    # PIP_PROGRESS_BAR=off, TQDM_DISABLE=1), stdout and stderr merged, decoded as UTF-8 with errors=replace.
    # Timeout 30 s (LocalEnvironmentConfig's default; mini.yaml sets none): the process group is killed, the partial
    # output kept, returncode -1, exception_info "An error occurred while executing the command: Command '<command>'
    # timed out after 30 seconds". Any other exception: returncode -1, the same prefix and the exception's text.
    # Only `command` is read; other members of the arguments are ignored. Several calls in one reply run one after
    # another, each in its own shell. No state carries over (cd, exports), except files.
    # The tool message is mini.yaml's observation_template (Jinja; `tojson` escapes < > & ' as \\u003c \\u003e
    # \\u0026 \\u0027 and every non-ASCII character as \\uXXXX). Under 10,000 characters of output the whole output,
    # else the first and last 5,000 with the count of the rest (tools.py renders it):
{OBSERVATION}
    description: Execute a bash command
    input:
      type: object
      properties:
        command:
          type: string
          description: The bash command to execute
      required: [command]
handlers:
  mini_instance:
    description: >-
      Renders the user's first message from `instance_template` (Jinja, StrictUndefined) with `task` (the
      user's message) and the machine's `system`, `release`, `version`, `machine` (platform.uname), and answers
      `replace` with it (gap 2).
  mini_format_error:
    description: >-
      mini-swe-agent's check of every reply (parse_toolcall_actions): a reply without a valid bash call is
      answered with `retry`, the reply dropped and `format_error_template` (with `error`, `has_tool_calls`,
      `finish_reason`) sent as a plain user message (`wrap: false`); the `max_consecutive`-th in a row is answered
      with `end` (RepeatedFormatError); a valid reply with `allow` (gap 3).
  mini_submit:
    description: >-
      Answers `end` when a command's output starts with the `line` (after leading whitespace) and it exited 0: the
      run ends and the reply's remaining calls never run (LocalEnvironment._check_finished, raised as Submitted).
hooks:
  - id: instance
    on: user_prompt
    run: mini_instance
    with:
      instance_template: |
{INSTANCE}
  - id: format_error
    on: post_response
    run: mini_format_error
    with:
      max_consecutive: 3
      format_error_template: |
{FORMAT_ERROR}
  - id: submitted
    on: post_tool
    match: bash
    run: mini_submit
    with:
      line: COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT
texts:
  tool_error: "{{error}}"
limits:
  # mini-swe-agent under Harbor: no step limit (step_limit 0), no cost limit (--cost-limit 0), no wall-clock limit.
  max_steps: 1000000
  max_tool_calls: 1000000
"""
OUT.write_text(HEAD, "utf-8")
print(f"wrote {OUT}")
