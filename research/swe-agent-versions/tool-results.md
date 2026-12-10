# SWE-agent: tool results

Every tool is a shell command. The accepted call is turned into one command line and typed into **one persistent bash
session** (SWE-ReX, pexpect); whatever the session prints is the observation. So the rebuild's tools only need the
raw outputs from the recording; what SWE-agent adds around them is below.

## 1. From call to command (`FunctionCallingParser._parse_tool_call`)

- `bash`: the `command` argument verbatim (signature `<command>`).
- `str_replace_editor`: `str_replace_editor <command> <path> [--file_text …] [--view_range a b] [--old_str …]
  [--new_str …] [--insert_line n]` from the tool's signature and each argument's `argument_format`; string values are
  shell-quoted (`shlex.quote`) when needed, `None` becomes empty, `view_range` joined with spaces. E.g. `create` with
  `file_text "print(\"hi\")\n"` → `str_replace_editor create /app/fix.py --file_text 'print("hi")\n'` (real newline).
- `submit`: `submit`.
- Before running: `exit` alone ends the run; the blocklist (`harbor.md` §5) refuses; `guard_multiline_input` (no
  multi-line tools in this config); SWE-ReX runs `bash -n` on the command first and refuses it on a syntax error
  (`request-assembly.md` §4). Commands are run with `check="ignore"`: **no exit code is reported to the model**.

## 2. The observation as the model sees it

The session's output with ANSI escapes removed and `\r\n` → `\n` (SWE-ReX `_strip_control_chars`), then:

| Case | Text (one `role: tool` message, one-part list) |
|---|---|
| output not blank | `OBSERVATION:\n<output>` |
| blank (`strip() == ""`) | `Your command ran successfully and did not produce any output.` (no `OBSERVATION:`) |
| longer than 100,000 characters (`len`, Python characters) | `Observation: <first 100,000 characters><response clipped><NOTE>Observations should not exceeded 100000 characters. <n> characters were elided. Please try a different command that produces less output or use head/tail/grep/redirect the output to a file. Do not use interactive pagers.</NOTE>` (the code's default template: `Observation:` with one space, not `OBSERVATION:\n`; "exceeded" sic) |
| command took over 30 s | the session is interrupted (Ctrl-C) and the observation becomes `The command '<command>' was cancelled because it took more than 30 seconds. Please try a different command that completes more quickly. Note: A common source of this error is if the command is interactive or requires user input (it is impossible to receive user input in the current environment, so the command will never complete).` (v1.1.0 without the Note), wrapped as `OBSERVATION:\n…` |

Three timeouts in a row end the run; 1,800 s of command time in total ends it at the next step.

## 3. `str_replace_editor` (a Python script in the container, `tools/edit_anthropic/bin/`)

Its own texts reach the model as output. Main ones: `view` file → `Here's the result of running \`cat -n\` on <path>:\n`
plus `cat -n`-style lines (6-wide numbers, tab); directory → `Here's the files and directories up to 2 levels deep in
<path>, excluding hidden items:\n<find output>\n`; a `.py` file over 16,000 characters with `USE_FILEMAP: true` (set
in default.yaml) → a tree-sitter filemap with `... eliding lines a-b ...` (needs `tree_sitter_languages`, which
`install.sh` tries to pip-install); any output over 16,000 characters is cut with `<response clipped><NOTE>To save on
context only part of this file has been shown to you. You should retry this tool after you have searched inside the
file with \`grep -n\` in order to find the line numbers of what you are looking for.</NOTE>`. `create` → `File created
successfully at: <path>`; `str_replace`/`insert` → `The file <path> has been edited. Here's the result of running \`cat
-n\` on a snippet of …` + `Review the changes and make sure they are as expected. Edit the file again if necessary.`
(insert: "(correct indentation, no duplicate lines, etc)"); `undo_edit` → `Last edit to <path> undone successfully.
…`. Errors (each exits non-zero, which nobody reports): `The path <p> does not exist. Please provide a valid path.`,
`The path <p> is not an absolute path, it should start with \`/\`. Maybe you meant <cwd/p>?`, `File already exists at:
<p>. Cannot overwrite files using command \`create\`.`, `No replacement was performed, old_str \`…\` did not appear
verbatim in <p>.`, `No replacement was performed. Multiple occurrences of old_str \`…\` in lines […]. Please ensure it
is unique`, `Invalid \`view_range\`…`, `No edit history found for <p>.`, `Parameter \`file_text\` is required for
command: create`, and others in the script. It needs `python3` on the session's `PATH` (SWE-agent's venv provides one,
`harbor.md` §5); edit history lives in the registry file across calls.

## 4. `submit` (`tools/review_on_submit_m/bin/submit`): review, then submit

First call: `git add -A && git diff --cached > /root/model.patch` in `$ROOT`, then prints the registry's first
`SUBMIT_REVIEW_MESSAGES` entry with `{{diff}}` replaced by the patch (and `{{problem_statement}}` by the registry's,
unused): "Thank you for your work on this issue. Please carefully follow the steps below to help review your changes.
1. If you made any changes to your code after running the reproduction script, please run the reproduction script
again. … 2. Remove your reproduction script … 3. If you have modified any TEST files, please revert them … 4. Run the
submit command again to confirm.\n\nHere is a list of all of your changes:\n\n<diff>\n<patch>\n</diff>\n" (default.yaml
has the full text), and advances `SUBMIT_STAGE`. Second call: prints `<<SWE_AGENT_SUBMISSION>>\n<patch>\n
<<SWE_AGENT_SUBMISSION>>`; SWE-agent sees the marker, reads `/root/model.patch`, ends the run (`submitted`) and sends
nothing more. So a normal run's last two requests carry the review message as the last tool result, and the final
reply's `submit` gets no request after it. Without a git checkout the first `submit` prints a Python traceback
(`harbor.md` §4).

## 5. State after every action

After each executed action SWE-agent runs `_state_anthropic` in the session (output discarded) and reads
`/root/state.json`; the state isn't shown to the model after the first message (default.yaml's `next_step_template`
uses only `observation`).
