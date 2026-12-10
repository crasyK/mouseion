"""The static check's scenarios: scripted model answers and raw cell results that drive browser-use 1.0.12 through every
path the rebuild covers. Writes one <name>.json per scenario into <out dir>:

    python3 -I checks/scenarios.py <out dir>

Answers are KIT-shaped Chat Completions bodies (non-streamed: browser-use's OpenAIChatModel never streams), with
`reasoning_content` as KIT sends it. Cells are raw worker results: `stdout` (the cell file before clip), `exc` (the
traceback.format_exception lines before the worker's frame filter), `images`, `value` (finish_from_repl), `timeout`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = "http://192.0.2.1:8788/r/{trial}/v1"
MODEL = "kit.glm-5.3-flash"
N = [0]


def ans(content=None, calls=(), reasoning=None, finish=None, usage=(3000, 40)):
    N[0] += 1
    msg = {"role": "assistant", "content": content}
    if reasoning is not None:
        msg["reasoning_content"] = reasoning
    if calls:
        msg["tool_calls"] = [{"id": cid, "type": "function", "function": {"name": name, "arguments": args}}
                             for cid, name, args in calls]
    return {"id": f"chatcmpl-{N[0]}", "object": "chat.completion", "created": 1796000000 + N[0], "model": MODEL,
            "choices": [{"index": 0, "message": msg, "finish_reason": finish or ("tool_calls" if calls else "stop")}],
            "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1], "total_tokens": sum(usage)}}


def py(cid, code):
    return (cid, "python", json.dumps({"code": code}))


JUDGE_OK = json.dumps({"success": True, "failure_reason": None, "description": "The agent did it.",
                       "prompt_injection_detected": False, "bot_block_or_captcha_detected": False,
                       "gotchas": ["page_info() before the page loaded raised once"]})
PAGE_INFO = ("{'url': 'http://127.0.0.1:8000/miniwob/click-button.html', 'title': 'Click Button Task', 'w': 1280, "
             "'h': 720, 'sx': 0, 'sy': 0, 'pw': 1280, 'ph': 720}\n")
TB = ["Traceback (most recent call last):\n",
      '  File "<cell 2>", line 3, in <module>\n',
      '  File "/opt/agent/helpers_local.py", line 12, in read_box\n    return cdp(\'DOM.getBoxModel\', **kw)\n',
      '  File "{SITE}/browser_harness/helpers.py", line 210, in cdp\n'
      "    raise RuntimeError(r['error'])\n",
      "RuntimeError: {'code': -32000, 'message': 'No node with given id found'}\n"]
AX_DUMP = "\n".join(f"{i:5d} button 'Option {i}' backendDOMNodeId={1000 + i}" for i in range(700))


def scenarios() -> dict[str, dict]:
    s: dict[str, dict] = {}
    task = ("Open http://127.0.0.1:8000/miniwob/click-button.html, click the button the page's instruction names, and "
            "report the instruction text.")
    # main: page_info, an error, truncation, a screenshot with vision off, parallel calls, Unicode, finish_from_repl
    s["main"] = {
        "task": task,
        "answers": [
            ans(None, [py("call_1", "new_tab('http://127.0.0.1:8000/miniwob/click-button.html')\nprint(page_info())")],
                reasoning="Open the page first."),
            ans("Read the tree.", [py("call_2", "nodes = cdp('Accessibility.getFullAXTree')['nodes']\n"
                                                "q = cdp('DOM.getBoxModel', backendNodeId=99)\nq")],
                reasoning="Find the button."),
            ans(None, [py("call_3", "for n in nodes: print(n)")]),
            ans(None, [py("call_4", "screenshot()")], reasoning="Look at it."),
            ans("Both at once.", [py("call_5", "instr = js(\"document.querySelector('#query').innerText\")\ninstr"),
                                  py("call_6", "x = 1\n")]),
            ans(None, [("call_7", "finish_from_repl", json.dumps({"success": True, "expression": "instr"},
                                                                  ensure_ascii=False))],
                reasoning="Déjà vu — «fertig»."),
            ans(JUDGE_OK, usage=(9000, 80)),
        ],
        "cells": [
            {"stdout": PAGE_INFO},
            {"stdout": "", "exc": TB},
            {"stdout": AX_DUMP},
            {"stdout": "", "images": [{"media_type": "image/png"}]},
            {"stdout": "'Click on the \"ONE\" button. Grüße ✓'\n"},
            {"stdout": ""},
            {"value": "Click on the \"ONE\" button. Grüße ✓"},
        ],
    }
    # delivery: max_steps 3 -> the third request is the forced delivery-only turn; python there is refused
    s["delivery"] = {
        "task": task, "max_steps": 3,
        "answers": [
            ans(None, [py("call_1", "new_tab('http://127.0.0.1:8000/miniwob/click-button.html')\nprint(page_info())")]),
            ans(None, [py("call_2", "print(js('document.title'))")]),
            ans(None, [py("call_3", "print(1)")]),
            ans(None, [("call_4", "finish", json.dumps({"result": "Click Button Task", "success": False}))]),
            ans(JUDGE_OK),
        ],
        "cells": [{"stdout": PAGE_INFO}, {"stdout": "Click Button Task\n"}],
    }
    # text: a plain-text answer ends a str-schema run; the cached judge answers outside the schema -> judge_run
    s["text"] = {
        "task": task, "llm_kwargs": {"reasoning_effort": "medium"},
        "answers": [
            ans(None, [py("call_1", "print(page_info())")]),
            ans("The instruction reads: Click on the \"ONE\" button."),
            ans("I think it worked.", usage=(5000, 10)),
            ans(None, [("call_j", "final_result", json.dumps({
                "success": False, "failure_reason": "No click was made.", "description": "The agent only read the page.",
                "prompt_injection_detected": False, "bot_block_or_captcha_detected": False, "gotchas": []}))]),
        ],
        "cells": [{"stdout": PAGE_INFO}],
    }
    # repairs: a placeholder finish, a split delivery, a tool call written as text, an unknown tool, bad arguments
    s["repairs"] = {
        "task": task,
        "answers": [
            ans(None, [("call_1", "click", json.dumps({"id": 3}))]),
            ans(None, [("call_2", "python", "{\"cod\": \"print(1)\"}")]),
            ans(None, [py("call_3", "print(page_info())")]),
            ans(None, [("call_4", "finish", json.dumps({"result": "...", "success": True}))]),
            ans(None, [("call_5", "finish", json.dumps({"result": "stub", "success": False})),
                       ("call_6", "finish_from_repl", json.dumps({"expression": "answer", "success": True}))]),
            ans("<tool_call>{\"name\": \"finish\", \"arguments\": {\"result\": \"ONE\"}}</tool_call>"),
            ans(None, [("call_7", "finish", json.dumps({"result": "ONE", "success": True}))]),
            ans("not json at all"),
            ans(None, [("call_j", "final_result", "{\"success\": true}")]),
        ],
        "cells": [{"stdout": PAGE_INFO}],
    }
    # compaction: a small max_context_chars (16000: past 12000 characters with the system prompt) makes the client-side
    # checkpoint fire before the fourth step's request: a summary request, then the request with the checkpoint
    long = "\n".join(f"row {i}: " + "x" * 60 for i in range(60))
    s["compaction"] = {
        "task": task, "agent_kwargs": {"max_context_chars": 16000}, "llm_kwargs": {"reasoning_effort": "high"},
        "answers": [
            ans(None, [py("call_1", "rows = js('...')\nprint(rows)")]),
            ans(None, [py("call_2", "print(len(rows))")]),
            ans(None, [py("call_3", "print(rows[:1])")]),
            ans("## Goal\nClick ONE.\n\n## Progress\n### Done\n- [x] Read 60 rows", reasoning="Summarize.", usage=(4000, 30)),
            ans(None, [("call_4", "finish", json.dumps({"result": "done", "success": True}))]),
            ans(JUDGE_OK),
        ],
        "cells": [{"stdout": long}, {"stdout": "60\n"}, {"stdout": "row 0\n"}],
    }
    # errors: a 500 the SDK sends again, a cell timeout, SystemExit, a lost browser
    s["errors"] = {
        "task": task,
        "answers": [
            {"status": 500, "body": {"error": {"message": "upstream", "type": "server_error"}}},
            ans(None, [py("call_1", "import time\ntime.sleep(999)")]),
            ans(None, [py("call_2", "raise SystemExit")]),
            ans(None, [("call_3", "finish", json.dumps({"result": "gave up", "success": False}))]),
            ans(JUDGE_OK),
        ],
        "cells": [{"stdout": "partial line\n", "timeout": True},
                  {"stdout": "", "error_text": "SystemExit ignored; the REPL keeps running."}],
    }
    # nojudge: Agent(judge=False) and an extended system message, with reasoning_effort passed to ChatOpenAI
    s["options"] = {
        "task": task, "agent_kwargs": {"judge": False, "extend_system_message": "Answer in English."},
        "llm_kwargs": {"reasoning_effort": "high"},
        "answers": [ans(None, [py("call_1", "print(page_info())")], reasoning="Look."),
                    ans(None, [("call_2", "finish", json.dumps({"result": "ONE ✓", "success": True}, ensure_ascii=False))])],
        "cells": [{"stdout": PAGE_INFO}],
    }
    # mixed: python before a delivery in one response runs, then delivers; a call after a delivery refuses it
    s["mixed"] = {
        "task": task,
        "answers": [
            ans(None, [("call_1", "finish", json.dumps({"result": "early", "success": True})), py("call_2", "print(2)")]),
            ans(None, [py("call_3", "answer = 'ONE'\nprint(answer)"),
                       ("call_4", "finish_from_repl", json.dumps({"expression": "answer", "success": True}))]),
            ans(JUDGE_OK),
        ],
        "cells": [{"stdout": "2\n"}, {"stdout": "ONE\n"}, {"value": "ONE"}],
    }
    for name, sc in s.items():
        sc.setdefault("model", MODEL)
        sc["base_url"] = BASE.format(trial=f"bu-check-{name}")
    return s


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, sc in scenarios().items():
        (out / f"{name}.json").write_text(json.dumps(sc, indent=1, ensure_ascii=False), "utf-8")
    print(f"{len(scenarios())} scenarios -> {out}")
