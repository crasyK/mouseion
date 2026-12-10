"""The rebuild's texts and ported logic against SWE-agent's own (run with the SWE-agent venv's Python, inside netjail):

    <venv>/bin/python -I port_check.py <runtime-effective.yaml>

1. Texts: harness.yaml's prompt, instance template (`{{working_dir}}` written as `${WORKING_DIR}`), tools as sent,
   re-ask templates, blocklists and `max_requeries`, and tools.py's observation, truncation and timeout templates
   and limits, against the config SWE-agent builds from Harbor's command line (BasicCLI(RunSingleConfig)), its
   DefaultAgent and ToolHandler.
2. Logic: tools.parse_reply / action_of / format_error_texts / should_block against FunctionCallingParser,
   ToolHandler.should_block_action and the agent's re-ask rendering (get_model_requery_history's Jinja) on a set of
   calls, and tools.observation against the agent's own templates.
Prints one line per check and ALL OK, or what fails.
"""
import json
import re
import sys
from pathlib import Path

import yaml
from jinja2 import Template

ENTRY = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENTRY))
import tools  # noqa: E402  (the rebuild's port; it needs only jinja2)

sys.path.pop(0)
from sweagent.agent.agents import DefaultAgent  # noqa: E402
from sweagent.exceptions import FormatError  # noqa: E402
from sweagent.run.common import BasicCLI  # noqa: E402
from sweagent.run.run_single import RunSingleConfig  # noqa: E402
from sweagent.tools.tools import ToolHandler  # noqa: E402

RT = sys.argv[1]
fails = []


def ok(name, cond, detail=""):
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


h = yaml.safe_load((ENTRY / "harness.yaml").read_text("utf-8"))
withs = {x["id"]: x.get("with", {}) for x in h["hooks"]}
whens = {x["id"]: x.get("when", {}) for x in h["hooks"]}  # the end rules' conditions (Fausth 0.7.4 §5.5)
args = ["--agent.model.name=openai/kit.glm-5.3-flash", "--problem_statement.path=/dev/null",
        "--env.deployment.type=local", "--output_dir=/tmp/x", "--env.repo.type=preexisting",
        "--env.repo.repo_name=/app", f"--config={RT}", "--agent.model.per_instance_cost_limit", "0",
        "--agent.model.completion_kwargs", '{"custom_llm_provider": "openai", "reasoning_effort": "high"}',
        "--agent.model.api_key=sk-DUMMY", "--agent.model.api_base=http://127.0.0.1:9/v1", "--env.repo.reset=False"]
config = BasicCLI(RunSingleConfig).get_config(args)
agent = DefaultAgent.from_config(config.agent)
T, tc = agent.templates, agent.tools.config

# 1. texts
ok("system prompt = system_template", Template(T.system_template).render() == h["prompt"])
ok("instance_template = default.yaml's (working_dir as ${WORKING_DIR})",
   T.instance_template.replace("{{working_dir}}", "${WORKING_DIR}") == withs["instance"]["instance_template"])
mine = [{"type": "function", "function": {"name": k, "description": v["description"], "parameters": v["input"]}}
        for k, v in h["tools"].items()]
ok("tools = ToolHandler's tools as sent, in order", json.dumps(mine) == json.dumps(tc.tools))
ok("format_error_template = the parser's error_message", tc.format_error_template == withs["reask"]["format_error_template"])
ok("blocklist_error_template", tc.filter.blocklist_error_template == withs["reask"]["blocklist_error_template"])
ok("shell_check_error_template", T.shell_check_error_template == withs["reask"]["shell_check_error_template"])
ok("blocklists", tc.filter.blocklist == withs["reask"]["blocklist"]
   and tc.filter.blocklist_standalone == withs["reask"]["standalone"]
   and tc.filter.block_unless_regex == withs["reask"]["unless"])
ok("max_requeries", agent.max_requeries == withs["reask"]["max_requeries"])
ok("observation templates and limit", T.next_step_template == tools.NEXT_STEP_TEMPLATE
   and T.next_step_no_output_template == tools.NEXT_STEP_NO_OUTPUT_TEMPLATE
   and T.next_step_truncated_observation_template == tools.TRUNCATED_TEMPLATE
   and T.max_observation_length == tools.MAX_OBSERVATION_LENGTH)
ok("timeout template, 30 s, 3 in a row", T.command_cancelled_timeout_template == tools.TIMEOUT_TEMPLATE
   and tc.execution_timeout == tools.EXECUTION_TIMEOUT
   and tc.max_consecutive_execution_timeouts == whens["timeouts"]["min"])
ok("history processors: cache_control, last 2", [type(p).__name__ for p in agent.history_processors]
   == ["CacheControlHistoryProcessor"] and agent.history_processors[0].last_n_messages == 2)
ok("submission mark", whens["submitted"]["where"]["matches"] == tools.SUBMISSION_MARK)

# 2. logic: the parser, the action, the blocklist, the re-ask text
handler = ToolHandler(tc)
cases = [
    [],
    [{"function": {"name": "bash", "arguments": '{"command": "ls"}'}, "id": "a"}] * 2,
    [{"function": {"name": "python", "arguments": "{}"}, "id": "a"}],
    [{"function": {"name": "bash", "arguments": '{"command": "ls"'}, "id": "a"}],
    [{"function": {"name": "bash", "arguments": "{}"}, "id": "a"}],
    [{"function": {"name": "str_replace_editor", "arguments": "{}"}, "id": "a"}],
    [{"function": {"name": "bash", "arguments": '{"command": "ls", "x": 1}'}, "id": "a"}],
    [{"function": {"name": "bash", "arguments": '{"command": "ls", "x": 1, "y": 2, "z": 3}'}, "id": "a"}],
    [{"function": {"name": "submit", "arguments": '{"force": true}'}, "id": "a"}],
    [{"function": {"name": "bash", "arguments": '{"command": "  vim a.txt "}'}, "id": "a"}],
]
commands = ['ls -la', 'vim x', 'vi', 'view /x', 'makeinfo', 'make', 'python', 'python3 x.py', 'python -m venv v',
            'tail -f log', 'tail -n 3 log', 'radare2 bin', 'radare2 -c "pd 3" bin', 'r2 bin', 'nohup x &', 'su',
            'exit', ' exit ', 'bash', 'bash -c "ls"', 'echo "a b" | less', "less", "", "  ", "gdb -batch x",
            'emacs', 'printf "%s\\n" ü', "sudo make", "nanosleep"]
for c in commands:
    cases.append([{"function": {"name": "bash", "arguments": json.dumps({"command": c})}, "id": "a"}])
editor = [
    {"command": "view", "path": "/app/a b.txt", "view_range": [1, -1]},
    {"command": "create", "path": "/app/x.py", "file_text": "it's \"q\" $HOME\n\tü\n"},
    {"command": "str_replace", "path": "/app/x.py", "old_str": "a", "new_str": ""},
    {"command": "insert", "path": "/app/x.py", "new_str": "x", "insert_line": 3},
    {"command": "insert", "path": "/app/x.py", "new_str": None, "insert_line": "3"},
    {"command": "view", "path": "/app", "view_range": "1,5"},
    {"command": "undo_edit", "path": "/app/x.py"},
    {"command": 5, "path": "/app/x.py", "file_text": 1.5},
]
for e in editor:
    cases.append([{"function": {"name": "str_replace_editor", "arguments": json.dumps(e)}, "id": "a"}])
cases.append([{"function": {"name": "str_replace_editor", "arguments": {"command": "view", "path": "/x"}}, "id": "a"}])
cases.append([{"function": {"name": "submit", "arguments": "{}"}, "id": "a"}])
bad = []
for i, calls in enumerate(cases):
    output = {"message": "thought", "tool_calls": calls}
    try:
        _thought, action = handler.parse_actions(output)
        theirs = ("action", action, handler.should_block_action(action))
    except FormatError as e:
        text = Template(tc.format_error_template).render(error_code=e.extra_info["error_code"],
                                                         exception_message=e.message)
        theirs = ("error", text, None)
    except Exception as e:  # noqa: BLE001
        theirs = ("fatal", type(e).__name__, None)
    try:
        _tool, action = tools.parse_reply(calls)
        w = withs["reask"]
        mine_ = ("action", action, tools.should_block(action, w["blocklist"], w["standalone"], w["unless"]))
    except tools.FormatError as e:
        texts = tools.format_error_texts(withs["reask"]["format_error_template"], e)
        mine_ = ("error", theirs[1] if theirs[1] in texts else texts[0], None)
    except tools.FatalReply as e:
        mine_ = ("fatal", str(e).split(":")[0], None)
    if mine_ != theirs:
        bad.append(f"case {i}: {mine_!r} vs {theirs!r}")
ok(f"parser, action, blocklist and re-ask text on {len(cases)} calls", not bad, "; ".join(bad[:3]))
blocked = Template(tc.filter.blocklist_error_template).render(action="vim a.txt")
ok("blocklist text", tools.render(withs["reask"]["blocklist_error_template"], action="vim a.txt") == blocked)

outs = ["", " \n", "x", "a\n" * 10, "ü" * 100_001, "y" * 100_000, "z" * 100_000 + "\n"]
badobs = []
for o in outs:
    if o.strip() == "":
        t = Template(T.next_step_no_output_template).render(observation=o)
    elif len(o) > T.max_observation_length:
        t = Template(T.next_step_truncated_observation_template).render(
            observation=o, max_observation_length=T.max_observation_length,
            elided_chars=len(o) - T.max_observation_length)
    else:
        t = Template(T.next_step_template).render(observation=o)
    if t != tools.observation(o):
        badobs.append(repr(o[:10]))
ok(f"observation rendering on {len(outs)} outputs", not badobs, ", ".join(badobs))
ok("timeout text", tools.timeout_output("sleep 100") == Template(T.command_cancelled_timeout_template).render(
    timeout=30, command="sleep 100") and tools.is_timeout(tools.observation(tools.timeout_output("sleep 100"))))
# the end rule's pattern (an ECMA-262 pattern that Python's `re` reads alike) agrees with is_timeout
pattern = whens["timeouts"]["where"]["matches"]
samples = [tools.observation(tools.timeout_output(c)) for c in ("sleep 100", "x' was cancelled because it took", "")]
samples += [tools.observation(o) for o in ("", "ok\n", "The command 'a' was cancelled because it took more than 30 seconds. ")]
ok("timeout end rule's pattern", all(bool(re.search(pattern, t)) == tools.is_timeout(t) for t in samples))
print("ALL OK" if not fails else "FAILED: " + ", ".join(fails))
sys.exit(1 if fails else 0)
