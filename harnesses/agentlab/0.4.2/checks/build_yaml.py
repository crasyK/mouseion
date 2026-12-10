"""step.yaml from AgentLab 0.4.2's own prompt code: the texts of a GenericAgent step's user message, with host-value
placeholders where the observation and history go, for AGENT_4o's flags as set_benchmark(miniwob) leaves them.

    <agentlab python> -I checks/build_yaml.py <out step.yaml> [<out system.txt>]

AgentLab's MainPrompt is built for sentinel observations, its parts are cut at the sentinels and the placeholders put
in; then the template is checked against MainPrompt for eight variants (error or none, focused element or none,
history of zero, one or three steps, non-ASCII and `$` in the values). Runs offline; nothing is sent.
"""
from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bgym  # noqa: E402
from agentlab.agents import dynamic_prompting as dp  # noqa: E402
from agentlab.agents.generic_agent.agent_configs import FLAGS_GPT_4o  # noqa: E402
from agentlab.agents.generic_agent.generic_agent import GenericAgentArgs  # noqa: E402
from agentlab.agents.generic_agent.generic_agent_prompt import MainPrompt  # noqa: E402
from agentlab.llm.chat_api import SelfHostedModelArgs  # noqa: E402

import texts as T  # noqa: E402  (the entry's own filler: the same four steps as Fausth's, for this check)

HTML, AX = "\x01HTML\x01", "\x01AXTREE\x01"
FOCUSED_NONE = "\n## Focused element:\nNone\n"
PARTS = ("instructions", "goal", "main", "abstract", "concrete")   # the message's content parts, in order


def agent_flags():
    args = GenericAgentArgs(chat_model_args=SelfHostedModelArgs(model_name="m", backend="vllm"),
                            flags=deepcopy(FLAGS_GPT_4o))
    args.set_benchmark(bgym.DEFAULT_BENCHMARKS["miniwob"](), demo_mode=False)
    return args.flags


def obs(html: str, ax: str, focused: str = "", error: str = "", goal: str = "G") -> dict:
    return {"goal_object": [{"type": "text", "text": goal}], "pruned_html": html, "axtree_txt": ax,
            "focused_element_bid": focused, "last_action_error": error, "chat_messages": []}


def prompt(flags, history: list[dict], actions: list[str]):
    action_set = flags.action.action_set.make_action_set()
    mp = MainPrompt(action_set=action_set, obs_history=history, actions=actions, memories=[None] * len(actions),
                    thoughts=["t"] * len(actions), previous_plan="No plan yet", step=-1, flags=flags)
    return mp.prompt


def build() -> tuple[dict, str]:
    flags = agent_flags()
    parts = prompt(flags, [obs(HTML, AX)], [])["content"]
    assert [p["type"] for p in parts] == ["text"] * 5, parts
    instr, goal, main, abstract, concrete = (p["text"] for p in parts)
    assert goal == "G"
    for s in (instr, main, abstract, concrete):
        assert "${" not in s and "\x01" not in s.replace(HTML, "").replace(AX, "")
    assert main.count(FOCUSED_NONE) == 1 and main.count(HTML) == 1 and main.count(AX) == 1
    hist = "# History of interaction with the task:\n\n"
    assert main.count(hist) == 1
    main = (main.replace(HTML, "${HTML}").replace(AX, "${AXTREE:keep}")
            .replace(FOCUSED_NONE, "\n## Focused element:\n${FOCUSED}\n${if ERROR}\n\n## Error from previous action:\n"
                                   "${ERROR}\n${end}\n")
            .replace(hist, "# History of interaction with the task:\n${HISTORY}\n"))
    step = dict(zip(PARTS, [instr, "${GOAL}", main, abstract, concrete]))
    return step, dp.SystemPrompt().prompt


def check(step: dict) -> int:
    """MainPrompt against the template filled by texts.fill (the copy's values, made as run.py makes them)."""
    flags = agent_flags()
    n = 0
    cases = [
        ([obs("<b>x</b>", "[a] button 'x'")], []),
        ([obs("h", "a", focused="12")], []),
        ([obs("h", "a", error="Timeout 500ms exceeded.\nCall log:\n" + "\n".join(f"l{i}" for i in range(15)))], []),
        ([obs("h0", "a0"), obs("h1 é ${X} $", "a1 ✓", focused="b'q", error="E")], ["click('1')"]),
        ([obs("h0", "a0"), obs("h1", "a1"), obs("h2", "a2"), obs("h3", "a3", error="err ünï")],
         ["click('1')", "fill('2', 'x')", "noop()"]),
        ([obs("", "a")], []),   # an empty AXTree is gap 4 (Fausth's slot rule drops its paragraph)
        ([obs("h", "a", error="TypeError: x")], []),
        ([obs("h", "a", focused="a\"b")], []),
    ]
    for history, actions in cases:
        theirs = [p["text"] for p in prompt(flags, history, actions)["content"]]
        last = history[-1]
        vals = T.values(goal=last["goal_object"], html=last["pruned_html"], axtree=last["axtree_txt"],
                        focused=last["focused_element_bid"], error=last["last_action_error"], actions=actions)
        mine = [T.fill(step[k], vals) for k in PARTS]
        if mine != theirs:
            for i, (a, b) in enumerate(zip(mine, theirs)):
                if a != b:
                    print(f"part {i} differs:\n{a!r}\n{b!r}", file=sys.stderr)
            return -1
        n += 1
    return n


def main() -> int:
    step, system = build()
    out = Path(sys.argv[1])
    header = ("# GenericAgent's step message (agentlab/agents/generic_agent/generic_agent_prompt.py MainPrompt with\n"
              "# AGENT_4o's flags after set_benchmark(miniwob)): its five content parts, in this order. Made by checks/build_yaml.py\n"
              "# from AgentLab 0.4.2's own code (Apache License 2.0, Copyright 2024 ServiceNow). Do not edit.\n")
    import yaml
    body = yaml.safe_dump(step, sort_keys=False, allow_unicode=True, width=1_000_000, default_style="|")
    out.write_text(header + body, encoding="utf-8")
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(system, encoding="utf-8")
    back = yaml.safe_load(out.read_text("utf-8"))
    assert back == step, "step.yaml doesn't read back as built"
    n = check(step)
    print(json.dumps({"variants": n, "system": system}))
    return 0 if n > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
