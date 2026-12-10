"""The world log of an Open Deep Research recording (runs/2026-12-10-open-deep-research-rec1): the launcher's `start`
and `end` lines and every HTTP exchange of BrowseComp-Plus's MCP server, and what ODR's own code makes of them
(decision 32: the raw answers are recorded, the copy rebuilds the text the model sees).

ODR's MCP path (utils.load_mcp_tools, langchain-mcp-adapters 0.2.1, mcp 1.28.1): every researcher step opens two MCP
sessions to list the tools (the `researcher` node binds them, `researcher_tools` runs them), each tool call a session
of its own; FastMCP 2.9.2 answers each POST to `/mcp` with a 307 to `/mcp/` first. A `tools/call` answer becomes the
ToolMessage's content (`_convert_call_tool_result`): every TextContent a block `{"type": "text", "text": …}` (FastMCP
writes each hit of the search's list as a TextContent of its own, indent 2; no hit, no content); `isError` raises
ToolException with the texts joined by "\\n"; a JSON-RPC error raises McpError; either becomes ODR's
`"Error executing tool: <message>"` (execute_tool_safely).

Ported from langchain-mcp-adapters 0.2.1 (MIT License, Copyright (c) LangChain, Inc.).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fausth.values import canonical


def sse_messages(text: str) -> list[dict[str, Any]]:
    out = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        data = [ln[len("data:"):].lstrip(" ") for ln in block.split("\n") if ln.startswith("data:")]
        if data:
            out.append(json.loads("\n".join(data)))
    return out


def jsonrpc_answer(e: dict[str, Any]) -> dict[str, Any] | None:
    ctype = (e.get("resp_headers") or {}).get("content-type", "")
    if "text/event-stream" in ctype:
        msgs = [m for m in sse_messages(e.get("resp_text", "")) if "id" in m]
        return msgs[-1] if msgs else None
    try:
        return json.loads(e.get("resp_text") or "")
    except ValueError:
        return None


class World:
    def __init__(self, path: str | Path) -> None:
        self.entries = [json.loads(x) for x in Path(path).read_text("utf-8").splitlines() if x.strip()]
        self.start = next((e for e in self.entries if e.get("kind") == "start"), None)
        self.end = next((e for e in self.entries if e.get("kind") == "end"), None)
        if self.start is None:
            raise SystemExit("the world log has no start line (odr_run.py)")
        self.calls: list[dict[str, Any]] = []
        self.lists: list[Any] = []
        self.failed_lists = 0
        for e in self.entries:
            if e.get("kind") != "mcp" or e.get("method") != "POST" or not e.get("req_text"):
                continue
            try:
                req = json.loads(e["req_text"])
            except ValueError:
                continue
            method = req.get("method") if isinstance(req, dict) else None
            ans = jsonrpc_answer(e) if e.get("status") == 200 else None
            if method == "tools/call":
                self.calls.append({"name": req["params"]["name"], "arguments": req["params"].get("arguments"),
                                   "answer": ans, "status": e.get("status"), "seq": e.get("seq"), "used": False})
            elif method == "tools/list":
                if ans and "result" in ans:
                    self.lists.append(ans["result"]["tools"])
                else:
                    self.failed_lists += 1

    def take(self, name: str, args: Any) -> dict[str, Any] | None:
        """The first unused tools/call of this tool with these arguments (canonical form), in the log's order."""
        for c in self.calls:
            if not c["used"] and c["name"] == name and canonical(c["arguments"] or {}) == canonical(args):
                c["used"] = True
                return c
        return None

    def unused(self) -> int:
        return sum(1 for c in self.calls if not c["used"])


def tool_result(call: dict[str, Any]) -> tuple[Any, str]:
    """(the ToolMessage content, its text for the engine): a list of text blocks, or ODR's error string."""
    ans = call["answer"]
    if ans is None:
        raise ValueError(f"tools/call seq {call['seq']}: no JSON-RPC answer (HTTP {call['status']})")
    if "error" in ans:
        msg = (ans["error"] or {}).get("message", "")
        text = f"Error executing tool: {msg}"
        return text, text
    res = ans["result"]
    blocks = []
    for c in res.get("content") or []:
        if c.get("type") != "text":
            raise ValueError(f"tools/call seq {call['seq']}: a {c.get('type')} content block (not covered)")
        blocks.append({"type": "text", "text": c["text"]})
    if res.get("isError"):
        msg = "\n".join(b["text"] for b in blocks) if blocks else str(blocks)
        text = f"Error executing tool: {msg}"
        return text, text
    return blocks, json.dumps(blocks, ensure_ascii=False)
