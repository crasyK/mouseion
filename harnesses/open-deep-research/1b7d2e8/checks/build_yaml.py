"""Writes the entry's five harness files from Open Deep Research's own code: every model-facing text is made by ODR's
prompt templates (`open_deep_research/prompts.py`, `str.format`) with a sentinel for every value, the sentinels then
written as Fausth host-value placeholders; every tool schema is made by LangChain's own conversion
(`convert_to_openai_tool`, and for the MCP search tool `langchain_mcp_adapters.tools.convert_mcp_tool_to_langchain_tool`
over the `tools/list` answer of BrowseComp-Plus's server, read from a world log).

    <odr python> -I checks/build_yaml.py <odr checkout> <world.jsonl with a tools/list answer> <out dir>

Host values (NOTES.md): ODR_DATE (get_today_str(): "Wed Dec 9, 2026"), MAX_CONCURRENT_RESEARCH_UNITS,
MAX_RESEARCHER_ITERATIONS (the run's configurable), MCP_PROMPT (configurable `mcp_prompt`, "" in the run), MESSAGES
(get_buffer_string of the user's messages: "Human: <question>"), RESEARCH_BRIEF (the brief's answer), FINDINGS (the
supervisor's tool results joined by "\\n").

Generated files are written with a header saying so; do not edit them, edit this script.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ODR, WORLD, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(ODR / "src"))

from langchain_core.tools import tool  # noqa: E402
from langchain_core.utils.function_calling import convert_to_openai_tool  # noqa: E402
from langchain_mcp_adapters.tools import convert_mcp_tool_to_langchain_tool  # noqa: E402
from mcp.types import Tool as MCPTool  # noqa: E402

from open_deep_research import prompts as P  # noqa: E402
from open_deep_research.state import ConductResearch, ResearchComplete, ResearchQuestion  # noqa: E402
from openai.lib._pydantic import to_strict_json_schema  # noqa: E402
from open_deep_research.utils import think_tool  # noqa: E402

NAMES = ("ODR_DATE", "MAX_CONCURRENT_RESEARCH_UNITS", "MAX_RESEARCHER_ITERATIONS", "MCP_PROMPT", "MESSAGES",
         "RESEARCH_BRIEF", "FINDINGS")
S = {k: f"\x00{k}\x00" for k in NAMES}


def placeholders(text: str) -> str:
    assert "${" not in text and "$" not in text, "a literal $ would need $${ escaping"
    for k, v in S.items():
        text = text.replace(v, "${" + k + "}")
    assert "\x00" not in text
    return text


TEXTS = {
    "supervisor_prompt": P.lead_researcher_prompt.format(date=S["ODR_DATE"], max_concurrent_research_units=S[
        "MAX_CONCURRENT_RESEARCH_UNITS"], max_researcher_iterations=S["MAX_RESEARCHER_ITERATIONS"]),
    "researcher_prompt": P.research_system_prompt.format(mcp_prompt=S["MCP_PROMPT"], date=S["ODR_DATE"]),
    "compress_prompt": P.compress_research_system_prompt.format(date=S["ODR_DATE"]),
    "compress_task": P.compress_research_simple_human_message,
    "brief_task": P.transform_messages_into_research_topic_prompt.format(messages=S["MESSAGES"], date=S["ODR_DATE"]),
    "report_task": P.final_report_generation_prompt.format(research_brief=S["RESEARCH_BRIEF"], messages=S["MESSAGES"],
                                                           findings=S["FINDINGS"], date=S["ODR_DATE"]),
}
TEXTS = {k: placeholders(v) for k, v in TEXTS.items()}


def fausth_tool(t: dict) -> dict:
    f = t["function"]
    return {"description": f["description"], "input": f["parameters"]}


def mcp_search() -> dict:
    for line in WORLD.read_text("utf-8").splitlines():
        e = json.loads(line)
        if e.get("kind") == "mcp" and e.get("status") == 200 and '"tools/list"' in e.get("req_text", ""):
            data = next(x[len("data: "):] for x in e["resp_text"].splitlines() if x.startswith("data: "))
            tools = json.loads(data)["result"]["tools"]
            out = {}
            for t in tools:
                lc = convert_mcp_tool_to_langchain_tool(None, MCPTool(**t), connection={"transport": "streamable_http",
                                                                                         "url": "http://x/mcp"})
                out[t["name"]] = fausth_tool(convert_to_openai_tool(lc))
            return out
    raise SystemExit("no tools/list answer in the world log")


SUPERVISOR_TOOLS = {t["function"]["name"]: fausth_tool(t) for t in
                    (convert_to_openai_tool(x) for x in (ConductResearch, ResearchComplete, think_tool))}
RESEARCHER_TOOLS = {t["function"]["name"]: fausth_tool(t) for t in
                    (convert_to_openai_tool(x) for x in (tool(ResearchComplete), think_tool))}
RESEARCHER_TOOLS.update(mcp_search())


def y(v: object, indent: int) -> str:
    """A YAML value: a text as a literal block when that keeps its bytes, else a JSON string (YAML reads JSON)."""
    pad = " " * indent
    if isinstance(v, str):
        plain = ("\n" in v and not v.startswith((" ", "\n")) and not any(l != l.rstrip(" \t") for l in v.split("\n"))
                 and not v.endswith("\n") and "\t" not in v and "\r" not in v)
        if plain:
            return "|-\n" + "\n".join((pad + l) if l else "" for l in v.split("\n"))
        return json.dumps(v, ensure_ascii=False)
    return json.dumps(v, ensure_ascii=False)


def tools_yaml(tools: dict) -> str:
    out = ["tools:"]
    for name, t in tools.items():
        out += [f"  {name}:", f"    description: {y(t['description'], 6)}", f"    input: {json.dumps(t['input'])}"]
        if name == "ConductResearch":   # supervisor_tools runs the first max_concurrent_research_units of a reply
            out.append("    max_per_reply: 5   # max_concurrent_research_units (the runner sets the run's)")
            out.append("    launch: {$include: researcher.yaml}   # ODR's researcher subgraph, a run per call (§13.1)")
            out.append("    task: research_topic")
    return "\n".join(out)


HEADER = """# Generated by checks/build_yaml.py from Open Deep Research's own code (langchain-ai/open_deep_research
# 1b7d2e80db9faa586165c60e09096dbbfd483a64, src/open_deep_research/prompts.py; tool schemas by LangChain's
# convert_to_openai_tool). Do not edit; edit the script. MIT License, Copyright (c) 2025 LangChain (NOTES.md).
"""

FILES = {}

FILES["harness.yaml"] = HEADER + f"""#
# The research supervisor: ODR's `research_supervisor` subgraph (supervisor ⇄ supervisor_tools), with the stages
# around it as launched runs (spec §13.1): the brief before its first request (`user_prompt` hook `brief`, whose
# answer `replace`s the user's question with the research brief) and the final report after its last reply
# (`post_response` hook `exit`, which ends the run where ODR's supervisor_tools goes to END). ConductResearch
# launches researcher.yaml (§13.1 `launch`, D4): each call a run with its `research_topic` as the task, the run's
# answer (its compression, `end`'s `result`) the call's result; the calls of one reply side by side
# (`tool_concurrency: parallel`; ODR's asyncio.gather). Gaps and stand-ins: NOTES.md.
spec: harness/0.7.8
name: open-deep-research-1b7d2e8
host_values: [ODR_DATE, MAX_CONCURRENT_RESEARCH_UNITS, MAX_RESEARCHER_ITERATIONS, MCP_PROMPT, MESSAGES, RESEARCH_BRIEF,
  FINDINGS]
prompt: {y(TEXTS["supervisor_prompt"], 2)}
request:
  max_tokens: 10000       # research_model_max_tokens (sent as max_completion_tokens, gap 9)
argument_text: {{form: python_dumps, ascii: false}}   # ODR writes json.dumps(args, ensure_ascii=False)
check_arguments: none         # ODR reads the arguments itself (tool_call["args"]["research_topic"], ...)
tool_concurrency: parallel
{tools_yaml(SUPERVISOR_TOOLS)}
handlers:
  odr_brief:
    description: >-
      write_research_brief: launches the harness in `with` on `with.task` (one request, structured output) and
      answers `replace` with its `research_brief`.
  odr_exit:
    description: >-
      supervisor_tools' exit check after a reply: more than `max_researcher_iterations` replies, a reply without
      calls, or a ResearchComplete call (the reply's other calls never run). Then the final report: launches the
      harness in `with` on `with.task` and answers `end`. Else allow.
hooks:
  - id: brief
    on: user_prompt
    run: odr_brief
    with:
      harness: {{$include: brief.yaml}}
      task: {y(TEXTS["brief_task"], 8)}
  - id: exit
    on: post_response
    run: odr_exit
    with:
      harness: {{$include: report.yaml}}
      task: {y(TEXTS["report_task"], 8)}
texts:
  tool_error: "{{error}}"
  over_reply_limit: "Error: Did not run this research as you have already exceeded the maximum number of concurrent research units. Please try again with {{max}} or fewer research units."
limits:
  max_steps: 1000000
  max_tool_calls: 1000000
  max_hook_text: 100000000   # ODR caps no text: the brief, the findings and the compressed research go in whole
"""

FILES["researcher.yaml"] = HEADER + f"""#
# A sub-researcher: ODR's researcher subgraph (researcher ⇄ researcher_tools → compress_research), launched for
# each ConductResearch call (the supervisor's `launch`) with its research_topic as the task. Its end: a reply without
# calls (`stop`), or before the next request when `max_react_tool_calls` replies have run their calls or a
# ResearchComplete ran (`pre_request` hooks). Each end launches compress.yaml from the researcher's conversation
# (spec §13.1, `history`) and answers `end` with the compressed text as `result`: the researcher's answer, the
# ConductResearch result (§5.4, D1).
spec: harness/0.7.8
name: open-deep-research-1b7d2e8-researcher
host_values: [ODR_DATE, MCP_PROMPT]
prompt: {y(TEXTS["researcher_prompt"], 2)}
request:
  max_tokens: 10000       # research_model_max_tokens
argument_text: {{form: python_dumps, ascii: false}}
check_arguments: none     # think_tool's pydantic check and the MCP server's own check give ODR's texts (the host's)
{tools_yaml(RESEARCHER_TOOLS)}
handlers:
  odr_compress:
    description: >-
      compress_research: launches the harness in `with` from the researcher's conversation, with `with.task` as its
      user message; answers `end` with its text as `result` (ODR's error text after 3 failed attempts).
    history: {{reasoning: false}}
hooks:
  - id: compress_after_answer
    on: stop
    run: odr_compress
    with:
      harness: {{$include: compress.yaml}}
      task: {y(TEXTS["compress_task"], 8)}
  - id: compress_at_limit
    on: pre_request
    when: {{count: steps, min: 5}}      # max_react_tool_calls (the run's 5; ODR's default 10)
    run: odr_compress
    with:
      harness: {{$include: compress.yaml}}
      task: {y(TEXTS["compress_task"], 8)}
  - id: compress_on_complete
    on: pre_request
    when: [{{count: steps, min: 1}}, {{count: steps, since: ResearchComplete, max: 0}}]
    run: odr_compress
    with:
      harness: {{$include: compress.yaml}}
      task: {y(TEXTS["compress_task"], 8)}
texts:
  tool_error: "{{error}}"
limits:
  max_steps: 1000000
  max_tool_calls: 1000000
  max_hook_text: 100000000   # ODR caps no text: the brief, the findings and the compressed research go in whole
"""

FILES["compress.yaml"] = HEADER + f"""#
# compress_research's request: the compression model on the researcher's conversation (its `history`) and one user
# message (the task), no tools. A failed answer is asked again up to 3 requests in all; a token-limit failure first
# drops the conversation from its last assistant message on, the task included (remove_up_to_last_ai_message).
spec: harness/0.7.8
name: open-deep-research-1b7d2e8-compress
host_values: [ODR_DATE]
prompt: {y(TEXTS["compress_prompt"], 2)}
request:
  max_tokens: 8192        # compression_model_max_tokens
argument_text: {{form: python_dumps, ascii: false}}
handlers:
  odr_compress_retry:
    description: >-
      compress_research's loop: after a failed answer, `retry` (a token-limit failure with `replace_context`, the
      messages before the last assistant message) while fewer than `attempts` requests were made, else `end`.
hooks:
  - id: failed_answer
    on: post_response
    run: odr_compress_retry
    with:
      attempts: 3
limits:
  max_steps: 1000000
  max_hook_text: 100000000
"""

FILES["brief.yaml"] = HEADER + f"""#
# write_research_brief's request: one user message (the task the supervisor's `brief` hook hands over), no system
# prompt, structured output ResearchQuestion (response_format json_schema, strict; gap 8). An answer that isn't the
# schema's JSON is asked again (with_retry, max_structured_output_retries 3); the third failure ends ODR's process.
spec: harness/0.7.8
name: open-deep-research-1b7d2e8-brief
prompt: ""
request:
  max_tokens: 10000       # research_model_max_tokens
  response_format:          # with_structured_output(ResearchQuestion): openai's to_strict_json_schema
    name: ResearchQuestion
    schema: {json.dumps(to_strict_json_schema(ResearchQuestion))}
    strict: true
handlers:
  odr_structured:
    description: >-
      The structured output's parse (openai's chat.completions.parse into ResearchQuestion): `retry` while the reply
      has no `output` (a failure, or `invalid_output`) and fewer than `attempts` requests were made; else allow.
hooks:
  - id: parse
    on: post_response
    run: odr_structured
    with:
      attempts: 3
limits:
  max_steps: 1000000
  max_hook_text: 100000000
"""

FILES["report.yaml"] = HEADER + f"""#
# final_report_generation's request: one user message (the task the supervisor's `exit` hook hands over), no system
# prompt, no tools. A failed answer ends it: ODR writes an error report without asking again (a token-limit failure
# would be retried with shorter findings only for a model in its MODEL_TOKEN_LIMITS table, which kit.glm-5.3-flash
# is not, gap 22).
spec: harness/0.7.8
name: open-deep-research-1b7d2e8-report
prompt: ""
request:
  max_tokens: 10000       # final_report_model_max_tokens
handlers:
  odr_report_failed:
    description: final_report_generation's error report after a failed answer; `end`.
hooks:
  - id: failed_answer
    on: post_response
    run: odr_report_failed
limits:
  max_steps: 1000000
  max_hook_text: 100000000
"""

OUT.mkdir(parents=True, exist_ok=True)
for name, text in FILES.items():
    (OUT / name).write_text(text, "utf-8")
print("wrote", ", ".join(FILES))
