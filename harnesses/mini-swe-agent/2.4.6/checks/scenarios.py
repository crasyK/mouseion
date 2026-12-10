"""Scenarios for checks/mini_side.py: scripted model answers and command outputs (nothing is executed).

    python3 -I checks/scenarios.py <out dir> [<board trajectory.json>]

Writes:
  main.json       a KIT-like exchange through most of mini's paths: parallel calls, a command timeout, output over
                  10,000 characters (head/tail), non-ASCII and HTML-ish characters in output and arguments, numbers
                  written as 30.0 and 1E-5, a reply without a call (format error), unparseable arguments, an unknown
                  tool, content null, reasoning under `reasoning_content`, under `reasoning` and inside <think>,
                  provider_specific_fields and refusal null as KIT's proxy sends them, then the submit command
  retry.json      failed answers (500 ×4, then 429) before a good one: the OpenAI SDK's and tenacity's re-sends
  format3.json    three format errors in a row: RepeatedFormatError, the run ends without a further request
  roundtrip.json  21 reply shapes, each with one valid call, for LiteLLM's re-send (checks/litellm_roundtrip.py)
  board.json      (with a trajectory) the board's mini-swe-agent trial replayed: its task, machine, answers and outputs
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://192.0.2.1:8788/r/{}/v1"
SUBMIT = '{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"}'


def answer(message: dict, finish: str = "tool_calls", rid: str = "chatcmpl-x") -> dict:
    """An unstreamed answer shaped like KIT's (its proxy before vLLM), see the title answers in Hermes's rec1."""
    return {"body": {"id": rid, "created": 1795634855, "model": "kit.glm-5.3-flash", "object": "chat.completion",
                     "system_fingerprint": "vllm-0.1.dev21836+g6d66eed35-tp4-85a30f03",
                     "choices": [{"finish_reason": finish, "index": 0, "message": message,
                                  "provider_specific_fields": {"stop_reason": None, "routed_experts": None,
                                                               "token_ids": None}, "logprobs": None}],
                     "usage": {"completion_tokens": 87, "prompt_tokens": 1274, "total_tokens": 1361,
                               "completion_tokens_details": {"reasoning_tokens": 13},
                               "prompt_tokens_details": {"cached_tokens": 954, "created_cache_tokens": 0}}}}


def call(cid: str, args: str, name: str = "bash", **extra) -> dict:
    d = {"id": cid, "function": {"arguments": args, "name": name}, "type": "function"}
    d.update(extra)
    return d


def kit(content, calls, reasoning=None, **extra) -> dict:
    m = {"content": content, "role": "assistant"}
    if calls is not None:
        m["tool_calls"] = calls
    if reasoning is not None:
        m["reasoning_content"] = reasoning
    m["provider_specific_fields"] = {"reasoning": reasoning}
    m["refusal"] = None
    m.update(extra)
    return m


def scenario(name: str, task: str, answers: list, outputs: list, **more) -> dict:
    return {"task": task, "model": "openai/kit.glm-5.3-flash", "effort": "high", "base_url": BASE.format(name),
            "session": f"{name}__agent", "answers": answers, "outputs": outputs,
            "uname": {"system": "Linux", "release": "6.6.87.2-microsoft-standard-WSL2",
                      "version": "#1 SMP PREEMPT_DYNAMIC Thu Jun  5 18:30:46 UTC 2025", "machine": "x86_64"},
            "env": {"MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT": "10"}, **more}


main = scenario(
    "synthetic-main",
    "Fix the repository in /app. Don't break {{ this }} or <that> & 'quote' ü — 漢字 🙂 \"q\"\n\nSecond paragraph.\n",
    [answer(kit("Let me look.", [call("chatcmpl-tool-aa01", '{"command": "ls -la /app"}')], "List <files> & ü.")),
     answer(kit(None, [call("chatcmpl-tool-aa02", '{"command":"cat a.txt"}'),
                       call("chatcmpl-tool-aa03", '{"command":"sleep 100"}')], "two at once")),
     answer(kit("I think I'm done.", None, "hmm"), finish="stop"),
     answer(kit("", [call("chatcmpl-tool-aa04", '{"command": "seq 1 5000"}')], "")),
     answer(kit("bad", [call("chatcmpl-tool-aa05", '{"command": "ls"')], "r5")),
     answer(kit("bad2", [call("chatcmpl-tool-aa06", '{"code": "1"}', name="python")], "r6")),
     answer({"content": "c7", "role": "assistant", "tool_calls": [call("chatcmpl-tool-aa07",
            '{"command": "echo 30.0 1E-5 \\u00fc", "timeout": 5}')], "reasoning": "vllm-style reasoning"}),
     answer({"content": "<think>inner</think>visible", "role": "assistant",
             "tool_calls": [call("chatcmpl-tool-aa08", '{ "command" : "printf \'%s\\\\n\' \\"x y\\"" }', index=0)]}),
     answer(kit("Submitting.", [call("chatcmpl-tool-aa09", SUBMIT)], "done"))],
    [{"stdout": "total 0\nfile <a> & 'b' ü 漢字 🙂\n", "returncode": 0},
     {"stdout": "hello\n", "returncode": 0},
     {"timeout": True, "stdout": "partial\n"},
     {"stdout": "".join(f"{i}\n" for i in range(1, 5001)), "returncode": 0},
     {"stdout": "30.0 1E-5 ü\n", "returncode": 0},
     {"stdout": "x y\n", "returncode": 2},
     {"stdout": "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n", "returncode": 0}])

retry = scenario(
    "synthetic-retry", "Retry test.",
    [{"status": 500, "body": {"error": {"message": "boom", "type": "server_error"}}}] * 4
    + [{"status": 429, "body": {"error": {"message": "slow down"}}}]
    + [answer(kit("Submitting.", [call("chatcmpl-tool-bb01", SUBMIT)], "r"))],
    [{"stdout": "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n", "returncode": 0}])

format3 = scenario(
    "synthetic-format3", "Three mistakes.",
    [answer(kit("ok", [call("chatcmpl-tool-cc01", '{"command": "true"}')], "r")),
     answer(kit("no call", None, "r"), finish="stop"),
     answer(kit("cut", None, "r"), finish="length"),
     answer(kit("x", [call("chatcmpl-tool-cc02", '{"command": "ls",}')], "r"))],
    [{"stdout": "", "returncode": 0}])

B = '{"command": "ls"}'


def tc(i, args=B, **extra):
    return call(f"chatcmpl-tool-v{i}", args, **extra)


VARIANTS = [
    {"content": "a", "role": "assistant", "tool_calls": [tc(1)]},
    {"content": None, "role": "assistant", "tool_calls": [tc(2)], "reasoning_content": "think ü <x>"},
    {"content": "", "role": "assistant", "tool_calls": [tc(3)], "reasoning_content": ""},
    {"content": "b", "role": "assistant", "tool_calls": [tc(4)], "reasoning_content": "r",
     "provider_specific_fields": {"reasoning": None}, "refusal": None},
    {"content": "c", "role": "assistant", "tool_calls": [tc(5)], "reasoning": "vllm-style reasoning"},
    {"content": "d", "role": "assistant", "tool_calls": [tc(6)], "reasoning_content": "r6", "reasoning": "r6"},
    {"content": "<think>inner</think>visible", "role": "assistant", "tool_calls": [tc(7)]},
    {"content": "e", "role": "assistant", "tool_calls": [tc(8, index=0)], "function_call": None, "audio": None,
     "annotations": []},
    {"content": "f", "role": "assistant", "tool_calls": [tc(9, '{"command":"a"}'),
                                                         tc(10, '{ "command" : "b\\u00e9" , "x":1.0}')], "foo": 1},
    {"content": "g", "role": "assistant", "tool_calls": [tc(11)], "provider_specific_fields": {"reasoning": "r11", "x": 1},
     "reasoning_content": "r11"},
    {"content": "h", "role": None, "tool_calls": [tc(12)], "refusal": "no"},
    {"content": "  spaced  \n", "role": "assistant", "tool_calls": [tc(13)], "reasoning_content": None,
     "provider_specific_fields": {}},
    {"content": "i", "role": "assistant", "tool_calls": [tc(14, type=None)],
     "annotations": [{"type": "url_citation", "url_citation": {"url": "u"}}]},
    {"content": "j", "role": "assistant", "tool_calls": [{"id": "x15", "function": {"arguments": B, "name": "bash"}}]},
    {"content": "k", "role": "assistant", "tool_calls": [tc(16)], "refusal": "no", "reasoning_content": "r",
     "provider_specific_fields": {"p": 1}, "annotations": []},
    {"content": "l", "role": "assistant", "tool_calls": [tc(17)], "provider_specific_fields": {"reasoning": None},
     "refusal": None},
    {"content": "m", "role": "assistant", "tool_calls": [tc(18)], "reasoning": None},
    {"content": "n", "role": "assistant", "tool_calls": [tc(19)], "reasoning_content": "r",
     "thinking_blocks": [{"type": "thinking", "thinking": "t", "signature": "s"}]},
    {"content": "o", "role": "assistant", "tool_calls": [tc(20)], "annotations": None, "images": None,
     "reasoning_items": None, "function_call": {"name": "bash", "arguments": "{}"}},
    {"content": "p", "role": "assistant", "tool_calls": [tc(21, index=0, extra={"a": 1})]},
    {"content": "q \u0000 \U0001f642", "role": "assistant", "tool_calls": [tc(22)], "reasoning_content": "\U0001f642"},
]
roundtrip = scenario(
    "synthetic-roundtrip", "t",
    [answer(m, rid=f"chatcmpl-{i}") for i, m in enumerate(VARIANTS)] + [answer(kit("", [call("end", SUBMIT)]))],
    [{"stdout": "ok\n", "returncode": 0}] * sum(len(m["tool_calls"]) for m in VARIANTS)
    + [{"stdout": "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n", "returncode": 0}], variants=VARIANTS)

for name, s in (("main", main), ("retry", retry), ("format3", format3), ("roundtrip", roundtrip)):
    (OUT / f"{name}.json").write_text(json.dumps(s, indent=1, ensure_ascii=False), "utf-8")

if len(sys.argv) > 2:  # the board's trial: research/mini-swe-agent-versions/README.md, "Ground truth"
    traj = json.loads(Path(sys.argv[2]).read_text("utf-8"))
    M = traj["messages"]
    u = M[1]["content"]
    task = u[len("Please solve this issue: "):u.index("\n\nYou can execute bash commands")]
    system, release, rest = re.search(r"<system_information>\n(.*)\n</system_information>", u).group(1).split(" ", 2)
    version, machine = rest.rsplit(" ", 1)
    answers, outputs = [], []
    for m in M[2:]:
        if m.get("role") in ("assistant", "user") and "response" in m.get("extra", {}):
            answers.append({"body": m["extra"]["response"]})
        elif m.get("role") == "tool":
            x = m["extra"]
            if x.get("exception_info") == "action was not executed":
                continue
            outputs.append({"timeout": True, "stdout": x.get("raw_output", "")} if x.get("exception_type") == "TimeoutExpired"
                           else {"stdout": x["raw_output"], "returncode": x["returncode"]})
    if traj["info"]["exit_status"] == "Submitted":
        outputs.append({"stdout": "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n" + traj["info"]["submission"], "returncode": 0})
    cfg = traj["info"]["config"]["model"]
    name = cfg["model_name"]
    board = {"task": task, "model": name, "effort": cfg["model_kwargs"]["reasoning_effort"],
             "base_url": "http://127.0.0.1:8787/v1", "session": cfg["model_kwargs"]["extra_headers"]["X-Session-ID"],
             "uname": {"system": system, "release": release, "version": version, "machine": machine},
             "env": {"OPENAI_BASE_URL": "http://127.0.0.1:8787/v1", "MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT": "1"},
             "files": {"/tmp/mswea-board/custom.yaml": "model:\n  model_kwargs:\n    reasoning_effort: low\n",
                       "/tmp/mswea-board/registry.json": json.dumps({name: {
                           "litellm_provider": "openai", "mode": "chat", "supports_reasoning": True,
                           "supports_function_calling": True}}, indent=2)},
             # the board adapter's specs (its trial.log): key and URL from the environment, effort from a config file
             "specs": ["mini", "model.model_kwargs.timeout=3600", "/tmp/mswea-board/custom.yaml",
                       "model.litellm_model_registry=/tmp/mswea-board/registry.json",
                       f"model.model_kwargs.extra_headers.X-Session-ID={cfg['model_kwargs']['extra_headers']['X-Session-ID']}"],
             "answers": answers, "outputs": outputs}
    (OUT / "board.json").write_text(json.dumps(board, indent=1, ensure_ascii=False), "utf-8")
print("scenarios in", OUT)
