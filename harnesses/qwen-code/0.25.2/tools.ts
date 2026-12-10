// Qwen Code 0.25.2's ten model-facing tools: stubs. Replay feeds the tool results Qwen sent; live answers every call
// with a fixed failure (the rebuild doesn't run model-chosen commands). How Qwen's own tools answer is in
// harness.yaml's comments and research/qwen-code-versions/tool-results.md. Apache-2.0 texts: Qwen Code's.
import type { Json } from "#fausth/values.js";

export const TOOL_IDS = ["edit", "glob", "grep_search", "notebook_edit", "read_file", "run_shell_command", "skill",
  "tool_call", "tool_search", "write_file"] as const;

export type ToolAnswer = { ok: true; result: string } | { ok: false; error: string };

/** A stub: the rebuild's tools are not built (NOTES.md). */
export async function runTool(id: string, _input: Json): Promise<ToolAnswer> {
  return { ok: false, error: `The ${id} tool is not rebuilt in Mouseion's Qwen Code 0.25.2 runner.` };
}
