"""side.py's parse and action names against AgentLab's own (MainPrompt._parse_answer, HighLevelActionSet), in
AgentLab's Python: <agentlab python> -I checks/parse_check.py. Prints one line per check and ALL OK, or what fails."""
from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bgym  # noqa: E402
from agentlab.agents.generic_agent.agent_configs import FLAGS_GPT_4o  # noqa: E402
from agentlab.agents.generic_agent.generic_agent import GenericAgentArgs  # noqa: E402
from agentlab.agents.generic_agent.generic_agent_prompt import MainPrompt  # noqa: E402
from agentlab.llm.chat_api import SelfHostedModelArgs  # noqa: E402
from agentlab.llm.llm_utils import ParseError, count_tokens  # noqa: E402
from agentlab.agents import dynamic_prompting as dp  # noqa: E402

import side  # noqa: E402

REPLIES = [
    "no tags", "<think>a</think>", "<action>click('1')</action>", "<think>x</think>\n<action>\nclick(\"a1\")\n</action>",
    "<action></action>", "<action>   </action>", "<action>None</action>", "<action>foo()</action>",
    "<action>click('1') click('2')</action>", "<action>click('1')</action><action>fill('2', 'x')</action>",
    "```python\nnoop()\n```", "```\nclick('1')\n```\n```\nnoop()\n```", "<action>click('1'</action>",
    "<action>click(\"a\", button='middle', modifiers=['Shift'])</action>", "<action>fill('3', \"é ✓\")</action>",
    "<action># comment\nclick('9')</action>", "<action>text before click('5') after</action>",
    "<think>t1</think><think>t2</think><action>noop(500)</action>", "<action>mouse_click(10.5, -3)</action>",
    "<action>click('1', {'a': [1, 2.0, None, True]})</action>", "<action>click('''x''')</action>",
    "<action>scroll(0, 1e3)</action>", "<action>keyboard_press('Control+A')</action>", "<ACTION>noop()</ACTION>",
    "<action>select_option('1', 'x')</action>", "<action>click(bid='12')</action>", "<action>click(1)</action>",
]


def main() -> int:
    fails = 0
    args = GenericAgentArgs(chat_model_args=SelfHostedModelArgs(model_name="m", backend="vllm"),
                            flags=deepcopy(FLAGS_GPT_4o))
    args.set_benchmark(bgym.DEFAULT_BENCHMARKS["miniwob"](), demo_mode=False)
    aset = args.flags.action.action_set.make_action_set()
    names = tuple(aset.action_set.keys())
    ok = names == side.ACTION_NAMES
    print(f"{'OK  ' if ok else 'FAIL'} action names: {names}")
    fails += not ok
    obs = {"goal_object": [{"type": "text", "text": "g"}], "pruned_html": "h", "axtree_txt": "a",
           "focused_element_bid": "", "last_action_error": "", "chat_messages": []}
    mp = MainPrompt(action_set=aset, obs_history=[obs], actions=[], memories=[], thoughts=[], previous_plan="",
                    step=-1, flags=args.flags)
    same = 0
    for t in REPLIES + [None]:
        try:
            theirs = {"result": mp._parse_answer(t)}
        except ParseError as e:
            theirs = {"error": str(e)}
        except Exception as e:  # noqa: BLE001
            theirs = {"exception": f"{type(e).__name__}: {e}"}
        mine = side.parse(t)
        if mine == theirs:
            same += 1
        else:
            print(f"FAIL parse {t!r}: {mine} vs {theirs}")
            fails += 1
    print(f"{'OK  ' if same == len(REPLIES) + 1 else 'FAIL'} parse: {same} of {len(REPLIES) + 1} replies as AgentLab parses them")
    n = count_tokens(dp.SystemPrompt().prompt, model="z-ai/glm-5.3-flash")
    print(f"{'OK  ' if n == 60 else 'FAIL'} the system prompt counts {n} tokens (run.py's PROMPT_BUDGET assumes 60)")
    fails += n != 60
    print("ALL OK" if not fails else f"{fails} FAILED")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
