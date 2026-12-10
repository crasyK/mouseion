// Kimi Code 2.2.0's tools: stubs. Replay feeds the tool messages Kimi sent; live runs answer every call with an
// error (the rebuild doesn't run model-chosen commands). How Kimi's own tools answer is in harness.yaml's comments and
// research/kimi-code-versions/tool-results.md. MIT License, Copyright (c) 2026 Moonshot AI (the render rule below).
import type { Json } from "#fausth/values.js";

export type ToolAnswer = { ok: true; result: string } | { ok: false; error: string };

/** agent/contextMemory/toolResultRender.ts: the status line, the wall time of the timed tools, the note. */
const TIMED = new Set(["Agent", "AgentSwarm", "Bash", "FetchURL", "Glob", "Grep", "WebSearch"]);
export function renderToolResult(tool: string, output: string, isError: boolean, durationMs?: number, note?: string): string {
  let text = output;
  if (isError) text = text.length === 0 ? "<system>ERROR: Tool execution failed. Tool output is empty.</system>" : `<system>ERROR: Tool execution failed.</system>\n${text}`;
  else if (text.trim().length === 0 || text.trim() === "Tool output is empty.") text = "<system>Tool output is empty.</system>";
  if ((TIMED.has(tool) || tool.startsWith("mcp__")) && durationMs !== undefined) text = `Wall time: ${(durationMs / 1000).toFixed(3)} seconds\n${text}`;
  if (note) text += `\n${note}`;
  return text;
}

/** A stub: the rebuild's tools are not built (NOTES.md). */
export async function runTool(id: string, _input: Json): Promise<ToolAnswer> {
  return { ok: false, error: renderToolResult(id, `The ${id} tool is not rebuilt in Mouseion's Kimi Code 2.2.0 runner.`, true, 0) };
}
