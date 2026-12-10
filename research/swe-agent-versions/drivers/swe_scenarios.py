"""Scenarios for swe_side.py. python3 -I swe_scenarios.py <out dir> <runtime-effective.yaml>"""
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
CFG = sys.argv[2]


def answer(message, finish="tool_calls", rid="chatcmpl-x"):
    return {"body": {"id": rid, "created": 1795634855, "model": "kit.glm-5.3-flash", "object": "chat.completion",
                     "system_fingerprint": "vllm-0.1.dev21836+g6d66eed35-tp4-85a30f03",
                     "choices": [{"finish_reason": finish, "index": 0, "message": message,
                                  "provider_specific_fields": {"stop_reason": None, "routed_experts": None,
                                                               "token_ids": None}, "logprobs": None}],
                     "usage": {"completion_tokens": 87, "prompt_tokens": 1274, "total_tokens": 1361,
                               "completion_tokens_details": {"reasoning_tokens": 13},
                               "prompt_tokens_details": {"cached_tokens": 954, "created_cache_tokens": 0}}}}


def call(cid, args, name="bash", **extra):
    d = {"id": cid, "function": {"arguments": args, "name": name}, "type": "function"}
    d.update(extra)
    return d


def kit(content, calls, reasoning=None):
    m = {"content": content, "role": "assistant"}
    if calls is not None:
        m["tool_calls"] = calls
    if reasoning is not None:
        m["reasoning_content"] = reasoning
    m["provider_specific_fields"] = {"reasoning": reasoning}
    m["refusal"] = None
    return m


TASK = "Fix the repository in /app. Don't break {{ this }} or <that> & 'quote' ü — 漢字 🙂 \"q\"\n\nSecond paragraph."
REVIEW = None  # filled by SWE-agent's registry text; the fake env answers the first submit with this
review_text = ("Thank you for your work on this issue. Please carefully follow the steps below to help review your "
               "changes.\n\n...\n<diff>\ndiff --git a/a.txt b/a.txt\n</diff>\n\n")

base = {"instruction": TASK, "config": CFG, "repo": "/app", "working_dir": "/app"}

# 1. exactly as Harbor 0.27.0 starts it (per_instance_cost_limit stays 3.0)
(OUT / "harbor-default.json").write_text(json.dumps({**base, "answers": [
    answer(kit("Let me look.", [call("chatcmpl-tool-aa01", '{"command": "ls -la /app"}')], "List files.")),
    answer(kit("next", [call("chatcmpl-tool-aa02", '{"command": "pwd"}')], "r2")),
], "outputs": [{"stdout": "total 0\n"}, {"stdout": "/app\n"}, {"stdout": ""}]}, ensure_ascii=False, indent=1))

# 2. the main path set, with --agent.model.per_instance_cost_limit=0 (the wrapper's change)
main_answers = [
    answer(kit("Let me look.", [call("chatcmpl-tool-aa01", '{"command": "ls -la /app"}')], "List <files> & ü.")),
    answer(kit(None, [call("chatcmpl-tool-aa02", '{"command":"view","path":"/app/a.txt","view_range":[1, 5]}',
                           name="str_replace_editor")], "view")),
    answer(kit("I think I'm done.", None, "hmm"), finish="stop"),              # format error: missing
    answer(kit("two", [call("chatcmpl-tool-aa03", '{"command":"ls"}'), call("chatcmpl-tool-aa04", '{"command":"pwd"}')],
               "r")),                                                          # format error: multiple (2nd requery)
    answer(kit("ok", [call("chatcmpl-tool-aa05", '{"command": "touch x"}')], "r5")),  # empty output
    answer(kit("", [call("chatcmpl-tool-aa06", '{"command": "seq 1 30000"}')], "")),  # > 100,000 chars
    answer(kit("blocked", [call("chatcmpl-tool-aa07", '{"command": "vim a.txt"}')], "r7")),  # blocklist requery
    answer(kit("syntax", [call("chatcmpl-tool-aa08", '{"command": "echo (("}')], "r8")),  # bash -n requery
    answer(kit("bad json", [call("chatcmpl-tool-aa09", '{"command": "ls"')], "r9")),  # invalid json requery
    answer(kit("unknown", [call("chatcmpl-tool-aa10", '{"code": "1"}', name="python")], "r10")),  # 3rd fail -> exit?
]
(OUT / "main.json").write_text(json.dumps({**base, "extra_args": ["--agent.model.per_instance_cost_limit=0"],
    "answers": main_answers,
    "outputs": [{"stdout": "total 8\n-rw-r--r-- 1 root root 6 a.txt <ü>\n"},
                {"stdout": "Here's the result of running `cat -n` on /app/a.txt:\n     1\thello\n"},
                {"stdout": ""},
                {"stdout": "\n".join(str(i) for i in range(1, 30001)) + "\n"},
                {"syntax": "bash: -c: line 1: syntax error near unexpected token `('"},
                {"stdout": "x"}, {"stdout": "y"}, {"stdout": "z"}]}, ensure_ascii=False, indent=1))

PATCH = "diff --git a/fix.py b/fix.py\nnew file mode 100644\nindex 0000000..11b15b1\n--- /dev/null\n+++ b/fix.py\n@@ -0,0 +1 @@\n+print(\"hi\")\n"
# 3. timeout, review-on-submit, final submit
sub_answers = [
    answer(kit("Run it.", [call("chatcmpl-tool-bb01", '{"command": "sleep 100"}')], "t")),
    answer(kit("Create.", [call("chatcmpl-tool-bb02",
            '{"command": "create", "path": "/app/fix.py", "file_text": "print(\\"hi\\")\\n"}',
            name="str_replace_editor")], "c")),
    answer(kit("Submit.", [call("chatcmpl-tool-bb03", '{}', name="submit")], "s1")),
    answer(kit("Submit again.", [call("chatcmpl-tool-bb04", '{}', name="submit")], "s2")),
]
(OUT / "submit.json").write_text(json.dumps({**base, "extra_args": ["--agent.model.per_instance_cost_limit=0"],
    "answers": sub_answers,
    "outputs": [{"timeout": True},
                {"stdout": "File created successfully at: /app/fix.py\n"},
                {"stdout": review_text},
                {"stdout": "<<SWE_AGENT_SUBMISSION>>\n" + PATCH + "<<SWE_AGENT_SUBMISSION>>\n",
                 "patch": PATCH}]}, ensure_ascii=False, indent=1))

# 4. retries: 500, 500, 500, 429, then 200
(OUT / "retry.json").write_text(json.dumps({**base, "extra_args": ["--agent.model.per_instance_cost_limit=0"],
    "answers": [{"status": 500, "body": {"error": {"message": "boom"}}}] * 3 +
               [{"status": 429, "body": {"error": {"message": "slow"}}}] +
               [{"status": 500, "body": {"error": {"message": "boom"}}}] * 2 +
               [answer(kit("ok", [call("chatcmpl-tool-cc01", '{"command": "exit"}')], "e"))],
    "outputs": []}, ensure_ascii=False, indent=1))
print("ok")
