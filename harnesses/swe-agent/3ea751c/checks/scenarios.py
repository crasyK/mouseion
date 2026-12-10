#!/usr/bin/env python3
"""Writes the static check's scenarios (checks/scenarios/*.json) for capture.py: scripted KIT replies and the outputs
SWE-agent's scripted runtime gives each command (nothing is executed). Re-run after changing a scenario:

    python3 -I scenarios.py <out dir>

The `cmd` of each output is the command line SWE-agent types for the call; it is written here by hand from the
call, and swe_launch.py answers only a command that equals it exactly, so a wrong one shows as outputs left over.
"""
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
TASK = ("Fix the repository in /app. Don't break {{ this }} or <that> & 'quote' ü — 漢字 🙂 \"q\" ${HOME} $${X}\n\n"
        "Second paragraph.")
PATCH = ("diff --git a/fix.py b/fix.py\nnew file mode 100644\nindex 0000000..11b15b1\n--- /dev/null\n+++ b/fix.py\n"
         "@@ -0,0 +1 @@\n+print(\"hi\")\n")
REVIEW = ("Thank you for your work on this issue. Please carefully follow the steps below to help review your changes."
          "\n\n1. If you made any changes to your code after running the reproduction script, please run the "
          "reproduction script again.\n  If the reproduction script is failing, please revisit your changes and make "
          "sure they are correct.\n  If you have already removed your reproduction script, please ignore this step."
          "\n2. Remove your reproduction script (if you haven't done so already).\n3. If you have modified any TEST "
          "files, please revert them to the state they had before you started fixing the issue.\n  You can do this "
          "with `git checkout -- /path/to/test/file.py`. Use below <diff> to find the files you need to revert.\n4. "
          "Run the submit command again to confirm.\n\nHere is a list of all of your changes:\n\n<diff>\n"
          + PATCH + "</diff>\n\n")


def call(cid, name, args, **extra):
    return {"id": cid, "name": name, "arguments": args, **extra}


def r(content, calls=None, reasoning="r", **kw):
    d = {"content": content, "reasoning": reasoning}
    if calls:
        d["calls"] = calls
    d.update(kw)
    return d


def write(name, **scen):
    scen = {"name": name, "task": TASK, **scen}
    (OUT / f"{name}.json").write_text(json.dumps(scen, ensure_ascii=False, indent=1) + "\n")


# s01: accepted calls of all three tools, reply shapes, output templates, review and submission
write("s01-basic", patch=PATCH, replies=[
    r("Let me look.", [call("chatcmpl-tool-aa01", "bash", '{"command": "ls -la /app"}')], "List <files> & ü."),
    r(None, [call("chatcmpl-tool-aa02", "str_replace_editor",
                  '{"command":"view","path":"/app/a.txt","view_range":[1, 5]}')], "view"),
    {"message": {"content": "<think>inner</think>visible", "role": "assistant",
                 "tool_calls": [{"id": "chatcmpl-tool-aa03", "function": {
                     "arguments": "{ \"command\" : \"echo \\u00fc  30.0 1E-5\" }", "name": "bash"},
                     "type": "function", "index": 0}]}},
    {"message": {"content": None, "role": "assistant", "reasoning": "vllm-style",
                 "tool_calls": [{"id": "chatcmpl-tool-aa04", "function": {"arguments": "{\"command\":\"touch x\"}",
                                                                          "name": "bash"}, "type": "function"}]}},
    r("", [call("chatcmpl-tool-aa05", "bash", '{"command": "seq 1 30000"}')], ""),
    r("Create.", [call("chatcmpl-tool-aa06", "str_replace_editor",
                       '{"command": "create", "path": "/app/fix.py", "file_text": "print(\\"hi\\")\\n"}')], "c"),
    r("Submit.", [call("chatcmpl-tool-aa07", "submit", "{}")], "s1"),
    r("Submit again.", [call("chatcmpl-tool-aa08", "submit", "{}")], "s2"),
], outputs=[
    {"cmd": "ls -la /app", "stdout": "total 8\n-rw-r--r-- 1 root root 6 a.txt <ü>\n"},
    {"cmd": "str_replace_editor view /app/a.txt  --view_range 1 5",
     "stdout": "Here's the result of running `cat -n` on /app/a.txt:\n     1\thello\n"},
    {"cmd": "echo ü  30.0 1E-5", "stdout": "ü 30.0 1E-5\n"},
    {"cmd": "touch x", "stdout": ""},
    {"cmd": "seq 1 30000", "stdout": "\n".join(str(i) for i in range(1, 30001)) + "\n"},
    {"cmd": "str_replace_editor create /app/fix.py --file_text 'print(\"hi\")\n'",
     "stdout": "File created successfully at: /app/fix.py\n"},
    {"cmd": "submit", "stdout": REVIEW},
    {"cmd": "submit", "stdout": "<<SWE_AGENT_SUBMISSION>>\n" + PATCH + "<<SWE_AGENT_SUBMISSION>>\n"},
])

# s02: every re-ask cause; two runs of two, then three in a row (exit_format)
write("s02-reask", replies=[
    r("I think I'm done.", None, "hmm", finish="stop"),
    r("two", [call("chatcmpl-tool-bb01", "bash", '{"command":"ls"}'),
              call("chatcmpl-tool-bb02", "bash", '{"command":"echo 2"}')]),
    r("ok", [call("chatcmpl-tool-bb03", "bash", '{"command": "echo hi"}')]),
    r("blocked", [call("chatcmpl-tool-bb04", "bash", '{"command": "vim a.txt"}')]),
    r("syntax", [call("chatcmpl-tool-bb05", "bash", '{"command": "echo (("}')]),
    r("fixed", [call("chatcmpl-tool-bb06", "bash", '{"command": "echo ok"}')]),
    r("bad json", [call("chatcmpl-tool-bb07", "bash", '{"command": "ls"')]),
    r("unknown", [call("chatcmpl-tool-bb08", "python", '{"code": "1"}')]),
    r("extra", [call("chatcmpl-tool-bb09", "bash", '{"command": "ls", "timeout": 5}')]),
], outputs=[
    {"cmd": "echo hi", "stdout": "hi\n"},
    {"cmd": "echo ((", "syntax": "bash: line 2: syntax error near unexpected token `('\nbash: line 2: `echo (('\n"},
    {"cmd": "echo ok", "stdout": "ok\n"},
])

# s03: argument names in a Python set's order, types SWE-agent doesn't check, /testbed, `exit`
write("s03-args", working_dir="/testbed", replies=[
    r("empty", [call("chatcmpl-tool-cc01", "str_replace_editor", "{}")]),
    r("extras", [call("chatcmpl-tool-cc02", "bash", '{"command": "ls", "cwd": "/", "timeout": 5}')]),
    r("insert", [call("chatcmpl-tool-cc03", "str_replace_editor",
                      '{"command": "insert", "path": "/testbed/a.txt", "new_str": "x y", "insert_line": "3"}')]),
    r("range", [call("chatcmpl-tool-cc04", "str_replace_editor",
                     '{"command": "view", "path": "/testbed/a.txt", "view_range": "1,5"}')]),
    r("enum", [call("chatcmpl-tool-cc05", "str_replace_editor", '{"command": "show", "path": "/testbed"}')]),
    r("bye", [call("chatcmpl-tool-cc06", "bash", '{"command": "exit"}')]),
], outputs=[
    {"cmd": "str_replace_editor insert /testbed/a.txt    --new_str 'x y' --insert_line 3",
     "stdout": "The file /testbed/a.txt has been edited. Here's the result of running `cat -n` on a snippet of the "
               "edited file:\n     1\ta\n     2\tb\n     3\tc\n     4\tx y\nReview the changes and make sure they are "
               "as expected (correct indentation, no duplicate lines, etc). Edit the file again if necessary.\n"},
    {"cmd": "str_replace_editor view /testbed/a.txt  --view_range 1 , 5",
     "stdout": "usage: str_replace_editor [-h] ...\nstr_replace_editor: error: argument --view_range: invalid int "
               "value: ','\n"},
    {"cmd": "str_replace_editor show /testbed", "stdout": "usage: str_replace_editor [-h] ...\nstr_replace_editor: "
               "error: argument command: invalid choice: 'show'\n"},
])

# s04: command timeouts: one, a success, then three in a row (exit_command_timeout)
write("s04-timeouts", replies=[
    r("wait", [call("chatcmpl-tool-dd01", "bash", '{"command": "sleep 100"}')]),
    r("ok", [call("chatcmpl-tool-dd02", "bash", '{"command": "echo ok"}')]),
    r("wait", [call("chatcmpl-tool-dd03", "bash", '{"command": "sleep 101"}')]),
    r("wait", [call("chatcmpl-tool-dd04", "bash", '{"command": "sleep 102"}')]),
    r("wait", [call("chatcmpl-tool-dd05", "bash", '{"command": "sleep 103"}')]),
], outputs=[
    {"cmd": "sleep 100", "timeout": True}, {"cmd": "echo ok", "stdout": "ok\n"},
    {"cmd": "sleep 101", "timeout": True}, {"cmd": "sleep 102", "timeout": True}, {"cmd": "sleep 103", "timeout": True},
])

# s05: HTTP errors: the OpenAI SDK's two re-sends, then tenacity's (10-120 s apart; about a minute)
write("s05-retry", timeout=600, replies=[
    {"status": 500, "error": "boom"}, {"status": 500, "error": "boom"}, {"status": 500, "error": "boom"},
    {"status": 429, "error": "slow down"}, {"status": 500, "error": "boom"}, {"status": 500, "error": "boom"},
    r("ok", [call("chatcmpl-tool-ee01", "bash", '{"command": "exit"}')]),
])

# s06: a 400 that LiteLLM maps to a context-window error: exit_context after one request
write("s06-context", replies=[
    {"status": 400, "error": "This model's maximum context length is 524288 tokens. However, you requested 600000 "
                             "tokens. Please reduce the length of the messages."},
])

# s07: arguments that are JSON but not an object: SWE-agent's parser fails outside its format errors (exit_error)
write("s07-nonobject", replies=[
    r("list", [call("chatcmpl-tool-ff01", "bash", "[1, 2]")]),
])

# s08: as Harbor ships it (per_instance_cost_limit 3.0): LiteLLM can't price the model, the run ends after one reply
write("s08-costlimit", drop_args=["--agent.model.per_instance_cost_limit"], replies=[
    r("Let me look.", [call("chatcmpl-tool-gg01", "bash", '{"command": "ls -la /app"}')]),
    r("again", [call("chatcmpl-tool-gg02", "bash", '{"command": "ls"}')]),
], outputs=[{"cmd": "ls -la /app", "stdout": "total 0\n"}])
print("ok")
