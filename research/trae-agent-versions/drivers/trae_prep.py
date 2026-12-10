"""Prepare a Trae Agent offline run: RUN/home, RUN/app/notes.txt, RUN/logs/trae_config.yaml as Harbor 0.27.0 writes it
(provider and base URL given), RUN/script.json for mstub.py from a scenario name.
argv: RUN PROVIDER(openai|openrouter) PORT SCENARIO"""
import json, sys
from pathlib import Path
import yaml
run, prov, port, scen = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]
for d in ("home", "app", "logs", "tmp"):
    (run / d).mkdir(parents=True, exist_ok=True)
(run / "app" / "notes.txt").write_text("hello world\nsecond line\n")
cfg = {"agents": {"trae_agent": {"enable_lakeview": False, "model": "runtime_model", "max_steps": 200,
                                 "tools": ["bash", "str_replace_based_edit_tool", "sequentialthinking", "task_done"]}},
       "model_providers": {prov: {"api_key": "sk-DUMMY-KEY", "provider": prov,
                                  "base_url": f"http://127.0.0.1:{port}/v1"}},
       "models": {"runtime_model": {"model_provider": prov, "model": "kit.glm-5.3-flash", "max_tokens": 16384,
                                    "temperature": 0.7, "top_p": 0.95, "top_k": 20, "max_retries": 10,
                                    "parallel_tool_calls": True}}}
(run / "logs" / "trae_config.yaml").write_text(yaml.dump(cfg, default_flow_style=False, sort_keys=False))
A = str(run / "app")
res = prov == "openai"
TOOLOUT = "function_call_output" if res else "tool_call_id"
u = {"prompt_tokens": 3000, "completion_tokens": 40, "total_tokens": 3040}
if scen == "basic":
    calls = [
        {"id": "call_e1", "name": "str_replace_based_edit_tool",
         "arguments": json.dumps({"command": "view", "path": A + "/notes.txt"})},
        {"id": "call_b1", "name": "bash", "arguments": json.dumps({"command": "echo hi"})},
        {"id": "call_s1", "name": "sequentialthinking",
         "arguments": json.dumps({"thought": "Check the file.", "thought_number": 1, "total_thoughts": 2,
                                  "next_thought_needed": True}, ensure_ascii=False)},
        {"id": "call_e2", "name": "str_replace_based_edit_tool",
         "arguments": json.dumps({"command": "view", "path": A + "/missing.txt"})},
        {"id": "call_x1", "name": "read_file", "arguments": '{"path":"%s/notes.txt"}' % A},
    ]
    script = [
        {"match": "[Problem statement]", "not": TOOLOUT,
         "reply": {"reasoning_content": "Let me look.", "content": "Viewing ü.", "tool_calls": calls, "usage": u}},
        {"match": TOOLOUT, "not": "It seems that",
         "reply": {"reasoning_content": "Done.", "content": "The file says hello world.", "usage": u}},
        {"match": "It seems that",
         "reply": {"tool_calls": [{"id": "call_d1", "name": "task_done", "arguments": "{}"}], "usage": u}},
    ]
elif scen == "args":
    calls = [
        {"id": "call_b2", "name": "bash", "arguments": '{"command":"echo \u00fc-ok; echo err >&2; exit 3"}'},
        {"id": "call_e3", "name": "Str_Replace_Based_Edit_Tool", "arguments": '{"path":"%s/notes.txt","command":"view"}' % A},
    ]
    script = [
        {"match": "[Problem statement]", "not": TOOLOUT, "reply": {"tool_calls": calls, "usage": u}},
        {"match": TOOLOUT, "reply": {"tool_calls": [{"id": "call_bad", "name": "bash", "arguments": '{"command": "echo hi"'}],
                                     "usage": u}},
        {"match": TOOLOUT, "reply": {"content": "after the bad call", "usage": u}},
    ]
elif scen == "hold":
    script = []
json.dump(script, open(run / "script.json", "w"))
