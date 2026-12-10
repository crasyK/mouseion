"""Scenarios for checks/aide_side.py: scripted model answers and sandbox answers (nothing is executed).

    python3 -I checks/scenarios.py <out dir>

Writes:
  main.json    the bitcoin example through most of AIDE's paths with 2 drafts and 7 steps: a reply without a code
               fence (plan + code extraction fails, the same request again), single quotes black rewrites, two code
               blocks merged, an exception, a review that calls the code buggy, an integer metric (AIDE counts it as no
               metric: buggy), a timeout, output over 5,100 characters (the trim), non-ASCII output, a review with two
               calls (the first counts), reasoning_content beside the content; so the search policy drafts, debugs and
               improves, and the memory section grows
  house.json   the house-prices example with the recording run's settings (one step: the first draft and its review);
               its data preview is over 6,000 characters, so AIDE previews the CSVs in the simple form
  crash.json   a review answered with text instead of a call: AIDE indexes the text as a dict and dies (TypeError)
  retry.json   failed answers (500, 429) before a good one, backoff's re-sends; then a review refused with 400 naming
               "tools": AIDE sends it again without tools and tool_choice, gets text, and dies as in crash.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://192.0.2.1:8788/r/{}/v1"
MODEL = "kit.glm-5.3-flash"
# The recording run's overrides (runs/2026-12-10-aide-rec1/record-aide.sh), without data_dir/goal/eval/steps
RUN_ARGS = [f"agent.code.model={MODEL}", f"agent.feedback.model={MODEL}", "generate_report=False", "exec.timeout=300"]
n = [0]


def answer(message: dict, finish: str = "stop") -> dict:
    """An unstreamed answer shaped like KIT's (vLLM behind its proxy)."""
    n[0] += 1
    return {"body": {"id": f"chatcmpl-{n[0]:04x}", "created": 1795634855 + n[0], "model": MODEL,
                     "object": "chat.completion", "system_fingerprint": "vllm-0.1.dev21836+g6d66eed35-tp4-85a30f03",
                     "choices": [{"finish_reason": finish, "index": 0, "message": message,
                                  "provider_specific_fields": {"stop_reason": None}, "logprobs": None}],
                     "usage": {"completion_tokens": 420, "prompt_tokens": 1874, "total_tokens": 2294}}}


def code(plan: str, body: str, reasoning: str | None = None) -> dict:
    m = {"role": "assistant", "content": f"{plan}\n\n```python\n{body}\n```", "tool_calls": None}
    if reasoning:
        m["reasoning_content"] = reasoning
    return answer(m)


def review(args: dict | str, extra: list | None = None) -> dict:
    text = args if isinstance(args, str) else json.dumps(args)
    calls = [{"id": f"chatcmpl-tool-{n[0] + 1:04x}a", "type": "function",
              "function": {"name": "submit_review", "arguments": text}}]
    for e in extra or []:
        calls.append({"id": f"chatcmpl-tool-{n[0] + 1:04x}b", "type": "function",
                      "function": {"name": "submit_review", "arguments": json.dumps(e)}})
    return answer({"role": "assistant", "content": None, "tool_calls": calls}, "tool_calls")


def ok(lines: str, secs: float) -> dict:
    """Interpreter.run's answer for a script that finished: its writes, then the time line."""
    return {"term_out": [lines], "exec_time": secs, "exc_type": None, "exc_info": None, "exc_stack": None}


SCRIPT = "import pandas as pd\ndf = pd.read_csv('./input/BTC-USD.csv')\nprint('Validation RMSE: %.4f' % {})\n"
TB = ('Traceback (most recent call last):\n  File "runfile.py", line 3, in <module>\n'
      "    df['Close'].astype('category').cat.foo\nAttributeError: 'CategoricalAccessor' object has no attribute 'foo'\n")

main = {
    "name": "main", "seed": 20251105, "base_url": BASE.format("main"),
    "argv": ["data_dir=example_tasks/bitcoin_price",
             "goal=Build a timeseries forecasting model for bitcoin close price.",
             "eval=RMSE between the log of the predicted and the log of the observed price",
             "agent.steps=7", "agent.search.num_drafts=2", *RUN_ARGS],
    "answers": [
        # step 1: no fence, then a draft
        answer({"role": "assistant", "content": "I will fit a naive last-value model and report RMSE.",
                "tool_calls": None}),
        code("A naive persistence baseline: predict the previous day's close. Validate on the last 20% of days.",
             SCRIPT.format(0.0412), reasoning="Let me think about the data first."),
        review({"is_bug": False, "summary": "The persistence baseline reaches RMSE 0.0412 on the hold-out days.",
                "metric": 0.0412, "lower_is_better": True}),
        # step 2: an exception
        code("Use a categorical encoding of the weekday with a gradient-boosted model.",
             "import pandas as pd\ndf=pd.read_csv('./input/BTC-USD.csv')\ndf['Close'].astype('category').cat.foo\n"),
        review({"is_bug": True, "summary": "The script calls a missing accessor attribute; drop that line.",
                "metric": None, "lower_is_better": True}),
        # step 3 (search): long non-ASCII output, an integer metric
        code("Add lag features (1–7 days) and a ridge regression.",
             "import numpy as np\nfor i in range(400):\n    print('lag', i, 'θ =', np.round(0.5, 2))\nprint(1)\n"),
        review({"is_bug": False, "summary": "Ridge on lags: RMSE 1 (rounded).", "metric": 1,
                "lower_is_better": True}),
        # step 4 (search): a timeout
        code("Tune the ridge penalty with a grid search over 5 folds.",
             "import time\nwhile True:\n    time.sleep(1)\n"),
        review({"is_bug": True, "summary": "The script never finished; it loops forever.", "metric": None,
                "lower_is_better": True}),
        # step 5 (search): fine
        code("Switch the target to log returns and invert at prediction time.", SCRIPT.format(0.0398)),
        review({"is_bug": False, "summary": "Log-return target: RMSE 0.0398, better than the baseline.",
                "metric": 0.0398, "lower_is_better": True}),
        # step 6 (search): a review with two calls; the first counts
        code("Add a 7-day rolling mean as a feature.", SCRIPT.format(0.05)),
        review({"is_bug": False, "summary": "Rolling mean: RMSE 0.05, worse.", "metric": 0.05,
                "lower_is_better": True},
               extra=[{"is_bug": True, "summary": "ignored", "metric": None, "lower_is_better": True}]),
        # step 7 (search): two code blocks, merged
        answer({"role": "assistant", "content": "Blend two models.\n\n```python\nimport numpy as np\n"
                                                "a=np.array([1,2])\n```\nand then\n```\nprint('Validation RMSE: 0.0390')\n```",
                "tool_calls": None}),
        review({"is_bug": False, "summary": "Blend: RMSE 0.0390.", "metric": 0.039, "lower_is_better": True}),
    ],
    "outputs": [
        ok("Validation RMSE: 0.0412\n", 1.7),
        {"term_out": [TB], "exec_time": 0.4, "exc_type": "AttributeError",
         "exc_info": {"args": ["'CategoricalAccessor' object has no attribute 'foo'"], "name": "foo",
                      "obj": "<pandas.core.arrays.categorical.CategoricalAccessor object at 0x7f>"},
         "exc_stack": [["/ws/runfile.py", 3, "<module>", "df['Close'].astype('category').cat.foo"]]},
        {"term_out": [f"lag {i} θ = 0.5\n" for i in range(400)] + ["1\n"], "exec_time": 75.2, "exc_type": None,
         "exc_info": None, "exc_stack": None},
        {"term_out": ["TimeoutError: Execution exceeded the time limit of 5 minutes"], "exec_time": 300,
         "exc_type": "TimeoutError", "exc_info": {}, "exc_stack": []},
        ok("Validation RMSE: 0.0398\n", 2.2),
        ok("Validation RMSE: 0.0500\n", 0.9),
        ok("Validation RMSE: 0.0390\n", 3.0),
    ],
}
# Interpreter.run appends the time line itself; the scenario gives what it returns, so add it here.
for o in main["outputs"]:
    if o["exc_type"] != "TimeoutError":
        o["time_line"] = True

house = {
    "name": "house", "seed": 7, "base_url": BASE.format("house"),
    "argv": ["data_dir=example_tasks/house_prices", "goal=Predict the sales price for each house",
             "eval=Use the RMSE metric between the logarithm of the predicted and observed values.", "agent.steps=1",
             *RUN_ARGS],
    "answers": [code("Gradient boosting on numeric columns.",
                     "import pandas as pd\nprint('Validation RMSE: 0.1432')\n"),
                review({"is_bug": False, "summary": "GBM: 0.1432.", "metric": 0.1432, "lower_is_better": True})],
    "outputs": [ok("Validation RMSE: 0.1432\n", 12.0)],
}
house["outputs"][0]["time_line"] = True

crash = {
    "name": "crash", "seed": 1, "base_url": BASE.format("crash"),
    "argv": ["data_dir=example_tasks/bitcoin_price", "goal=Predict the close price.", "agent.steps=3", *RUN_ARGS],
    "answers": [code("Baseline.", SCRIPT.format(0.04)),
                answer({"role": "assistant", "content": "is_bug: false, metric 0.04", "tool_calls": None})],
    "outputs": [ok("Validation RMSE: 0.0400\n", 1.0)],
}
crash["outputs"][0]["time_line"] = True

retry = {
    "name": "retry", "seed": 2, "base_url": BASE.format("retry"),
    "argv": ["data_dir=example_tasks/bitcoin_price", "goal=Predict the close price.", "eval=RMSE", "agent.steps=2",
             *RUN_ARGS],
    "answers": [{"status": 500, "body": {"error": {"message": "upstream error", "type": "server_error"}}},
                {"status": 429, "body": {"error": {"message": "rate limited", "type": "rate_limit"}}},
                code("Baseline.", SCRIPT.format(0.04)),
                {"status": 400, "body": {"error": {"message": "tools are not supported for this model",
                                                   "type": "invalid_request_error"}}},
                answer({"role": "assistant", "content": "The code ran fine; RMSE 0.04.", "tool_calls": None})],
    "outputs": [ok("Validation RMSE: 0.0400\n", 1.0)],
}
retry["outputs"][0]["time_line"] = True

for s in (main, house, crash, retry):
    (OUT / f"{s['name']}.json").write_text(json.dumps(s, indent=1, ensure_ascii=False), "utf-8")
print(f"wrote {OUT}/{{main,house,crash,retry}}.json")
