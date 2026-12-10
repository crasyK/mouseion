"""Write Trae Agent's research files from the offline captures (argv: RUNS OUTDIR). Host values become ${...}."""
import json, sys
from pathlib import Path
runs, out = Path(sys.argv[1]), Path(sys.argv[2])
V = "0.1.0-e839e55"
def reqs(label):
    return [json.loads(l) for l in open(runs / label / "requests.jsonl")]
def body(r, label):
    return json.loads(r["body_text"].replace(str(runs / label / "app"), "${CWD}"))
t1, t2 = reqs("t1"), reqs("t2")
r1, r3 = body(t1[0], "t1"), body(t1[2], "t1")
c1, c3 = body(t2[0], "t2"), body(t2[2], "t2")
sysmsg = r1["input"][0]["content"]
assert sysmsg == c1["messages"][0]["content"]
(out / f"system-prompt-{V}.txt").write_text(sysmsg)
user = r1["input"][1]["content"].replace("Print the contents of notes.txt.", "${TASK}")
(out / f"first-messages-{V}.txt").write_text(
    "===== message 2 of 2: role \"user\" (the task inside Trae's template; ${CWD} = --working-dir made absolute) =====\n"
    + user)
json.dump(r1["tools"], open(out / f"tools-{V}-responses.json", "w"), indent=2, ensure_ascii=False)
json.dump(c1["tools"], open(out / f"tools-{V}-chat.json", "w"), indent=2, ensure_ascii=False)
t3, t4 = reqs("t3"), reqs("t4")
ex = {
    "_note": ("Trae Agent main e839e559 (trae-agent 0.1.0) installed as Harbor 0.27.0 installs it but with the repo's "
              "uv.lock versions (openai 1.86.0, httpx 0.28.1; harbor.md), driven offline (drivers/): Harbor's "
              "trae_config.yaml (max_tokens 16384, temperature 0.7, top_p 0.95, top_k 20, max_retries 10, "
              "parallel_tool_calls true, tools bash, str_replace_based_edit_tool, sequentialthinking, task_done), "
              "`trae-cli run --config-file … --working-dir . --trajectory-file … --patch-path … --console-type simple "
              "'<task>'`. Two routes: provider `openai` (Harbor's default for openai/<model>: the Responses API) and "
              "provider `openrouter` (Chat Completions). ${CWD} = the working directory. Bodies in the exact key order "
              "sent; bytes are compact JSON with raw UTF-8 (request-assembly.md §6). Non-streaming."),
    "responses_route": {
        "first_request": r1,
        "third_request_input_after_the_first_two": r3["input"][2:],
        "third_request_other_keys_equal_first": all(r3[k] == r1[k] for k in r1 if k != "input"),
        "argument_text_and_name_case_request_input_after_the_first_two (t4)": body(t4[1], "t4")["input"][2:],
    },
    "chat_completions_route": {
        "first_request_without_tools": {k: v for k, v in c1.items() if k != "tools"},
        "third_request_messages_after_the_first_two": c3["messages"][2:],
        "third_request_other_keys_equal_first": all(c3[k] == c1[k] for k in c1 if k != "messages"),
        "argument_text_and_name_case_request_messages_after_the_first_two (t3)": body(t3[1], "t3")["messages"][2:],
    },
}
json.dump(ex, open(out / f"example-request-{V}.json", "w"), indent=2, ensure_ascii=False)
print(len(sysmsg), len(r1["tools"]), len(json.dumps(r1["tools"], separators=(",", ":"), ensure_ascii=False)),
      len(json.dumps(c1["tools"], separators=(",", ":"), ensure_ascii=False)))
