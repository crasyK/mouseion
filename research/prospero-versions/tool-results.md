# Prospero 0.24.0: tool results, checks and nudges

**Tools** (17, in order): read, write, edit (`old_string`/`new_string`), shell, grep, glob, todo_write, jobs,
job_output, job_kill, task, skill, enter_plan_mode, exit_plan_mode, sessions, send_message, memory.

**Shell** (`tools.cpp` shellresult): the output cleaned (ANSI sequences removed, carriage returns resolved), stdout
and stderr together; over 50 KiB the first 20 KiB and last 30 KiB (cut at UTF-8 boundaries) with
`... [N bytes omitted; the full output is in <session dir>/out/<call>.log] ...` between; then
`[exit code N, after <elapsed>]` (`46 ms`, `3.2 s`, `3 min 12 s`, `2 h 5 min`) or the signal. The raw output is kept
in the session's `out/<call>.log` (the spill file). Default timeout 120 s; then the command moves to a background
job and a notice reports its end later.

**Argument check** (parseargs/argserror, Prospero's own; no schema check):
`Invalid arguments for tool "X", so it was not run:\n- key: message` (at most five) `\nArguments received: <raw,
first 400 bytes + "...">\nUpdate the arguments and call the tool again.` Text that isn't JSON: `- the arguments are
not a valid JSON object`. Aliases accepted for read's range keys and a few others.

**Unknown tool:** `No tool named "X" is available, so nothing was run. The tools are: …`, with `Did you mean "Y"?`
for known aliases (bash → shell, …) and a note for tools not offered here (desktop, web_search, …).

**Repeat guard** (finalstep): the same set of calls (name + repaired arguments, order-free) five replies in a row →
none runs; each gets `This exact set of tool calls was already made 4 times in a row…`; then the guard nudge
(`<system-interrupt reason="tool_call_loop_detected">…`, cap 2), and past its cap the turn ends.

**Nudges** (user messages ending ` (automatic reminder n/cap)`), counters per turn:
- a reply without calls: cut at `length` (visible text: continue, cap 3; none: length, cap 3), empty (cap 2),
  announcing more work ("let me", "I'll now", … without "let me know", "if" …: stop, cap 3), todo items left (cap 3);
- after tools: any call that succeeded resets the counters except todo's; the guard nudge; the todo reminder after
  12 changing calls (write, edit, shell) since the list last changed (cap 2);
- then notices (deliver()): a background job ended, memory or instructions changed, each its own user message.

Not ported (the replay reports them if a recording has them): `task` (sub-agent), the cycle (loop) nudge, the
continue nudge after an interrupted stream, images.
