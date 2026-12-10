# Trae Agent (e839e55): prompt assembly

Texts © 2025 ByteDance Ltd. and/or its affiliates, MIT (`README.md`, Licence). Source: `trae_agent/agent/trae_agent.py`
(`new_task`, `get_system_prompt`), `trae_agent/prompt/agent_prompt.py`, `trae_agent/agent/base_agent.py`,
`trae_agent/cli.py` (`run`). Captured in t1–t4 (both routes, identical texts).

## 1. The first request's messages

| # | Role | Text |
|---|---|---|
| 1 | `system` | `TRAE_AGENT_SYSTEM_PROMPT`, 3,736 chars, constant (`system-prompt-0.1.0-e839e55.txt`) |
| 2 | `user` | `[Project root path]:\n${CWD}\n\n[Problem statement]: We're currently solving the following issue within our repository. Here's the issue text:\n${TASK}\n` |

- `${CWD}`: `--working-dir .` made absolute (`os.path.abspath`) — Harbor runs in the task's working directory, `/app`
  for Terminal-Bench. With a Docker option (not used) it would be the literal `\workspace\n\n` (a raw string with a
  backslash-n, a Trae bug).
- `${TASK}`: the instruction exactly as passed (Harbor quotes it with `shlex.quote`); a final `\n` follows it.
- `must_patch` (off under Harbor) would add the "Your Patch is empty" check below.

The system prompt is a SWE-bench brief: absolute file paths, "resolve a given GitHub issue", seven steps (understand,
explore, reproduce, debug, fix, verify with tests, summarise), a guide for the "sequential_thinking" tool (spelled
with an underscore; the tool is `sequentialthinking`, and Trae's name normalisation makes both work), and "call the
`task_done` to finish the task". No date, OS, model or tool list in it: **nothing in the prompt depends on the host.**

## 2. Messages added later by Trae

| When | Message |
|---|---|
| a reply without tool calls | user `It seems that you have not completed the task.` (after the reply's text, if any) |
| `task_done` with `must_patch` and an empty `git diff` (never under Harbor) | user `ERROR! Your Patch is empty. Please provide a patch that fixes the problem.` |
| tool results | one per call (`request-assembly.md`), no reflection text (`TraeAgent.reflect_on_result` returns `None`; the base class's "The tool execution failed with error: …" reflection is not used) |

No context files, no skills, no memory, no reminders, no per-step changes.

## 3. Tools

From the config's `agents.trae_agent.tools`, in that order (Harbor: `bash`, `str_replace_based_edit_tool`,
`sequentialthinking`, `task_done`; Trae's default without a list would be five, with `json_edit_tool`). Descriptions
are constants; the **schemas depend on the provider**: on `openai` every parameter is listed in `required`, optional
ones get `["<type>", "null"]` and objects `additionalProperties: false` (strict mode); on other providers `required`
lists the parameters declared required — which for `str_replace_based_edit_tool` and `sequentialthinking` is all of
them, since their optional parameters never set `required=False`. Files: `tools-0.1.0-e839e55-responses.json`,
`tools-0.1.0-e839e55-chat.json`.
