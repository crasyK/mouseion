# Tool results: what the model sees

| Tool | Who offers it | Result text (tool message content) |
|---|---|---|
| `think_tool(reflection)` | supervisor, researcher | `Reflection recorded: <reflection>` |
| `ResearchComplete()` | supervisor (ends the research; no result is sent), researcher (runs: `""`) | `""` |
| `ConductResearch(research_topic)` | supervisor | the researcher's compressed research; `Error synthesizing research report: Maximum retries exceeded` after three failed compressions; for a call beyond the unit limit `Error: Did not run this research as you have already exceeded the maximum number of concurrent research units. Please try again with 3 or fewer research units.` |
| `search(query)` (MCP) | researcher | the MCP result's content as **a list of blocks**: `[{"type":"text","text":…}]`; `[]` when nothing was found; on an MCP error `Error executing tool: <message>` |

## The supervisor's order

The tool messages after a supervisor reply are not in call order: `think_tool` results first, then the run
`ConductResearch` results in call order, then the overflow errors. A `ResearchComplete` in a reply with other calls
ends the research before any of them runs. A call of an unknown name gets no tool message (the next request would
have an assistant call without a result; KIT may refuse it; not covered, gap 11).

## The MCP search's blocks

langchain-mcp-adapters 0.2.1 turns a `CallToolResult` into the tool's content: each `TextContent` becomes
`{"type":"text","text":…}` (only `type` and `text`; the MCP block's `annotations`/`_meta` are dropped), and the tool
returns the list as the ToolMessage content (`response_format="content_and_artifact"`). langchain-openai sends a
list content as is. BrowseComp-Plus's `search` returns a list of hits (`{"docid", "score", "snippet"}`, the snippet cut to 512 Qwen3
tokens), which FastMCP 2.9.2 serialises as one text block per hit, indented JSON (2 spaces, non-ASCII raw); no hit
gives no blocks, so the content is `[]`. `isError: true` from the server, or a JSON-RPC error, becomes a `ToolException`, which ODR's
`execute_tool_safely` turns into `Error executing tool: <text>` (a string). An argument the server's schema refuses
(e.g. `q` for `query`) comes back as such an error.

The copy (`world.py tool_result`) rebuilds exactly that from the raw MCP exchange in the world log, and the wire
writes the blocks back for the tool messages that had them (`wire.body(parts=…)`; Fausth's engine holds a tool
result as text, so the host keeps the text → blocks map: gap 6).

## Parallel calls

A researcher's calls run at once (`asyncio.gather`) and the tool messages follow in call order. The supervisor's
`ConductResearch` calls likewise, through `researcher_subgraph.ainvoke`.
