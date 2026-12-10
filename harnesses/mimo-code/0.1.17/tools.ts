// MiMo Code 0.1.17's tools: stubs. Replay feeds the tool results MiMo sent; live runs answer every call with a fixed
// failure (the rebuild doesn't run model-chosen commands). How MiMo's own tools answer is in
// research/mimo-code-versions/tool-results.md. MIT, (c) 2026 MiMo Code, Xiaomi Corporation, (c) 2025 opencode.
import type { Json } from "#fausth/values.js";

export type ToolAnswer = { ok: true; result: string } | { ok: false; error: string };

/** The checkpoint writer's runtime whitelist (session/checkpoint.ts actor.spawn `tools`). */
export const WRITER_TOOLS = ["read", "write", "edit", "apply_patch", "glob", "grep", "task"];

/** MiMo's refusal of a writer call outside the whitelist (actor permission). */
export const notPermitted = (tool: string) =>
  `The "${tool}" tool is not in this actor's whitelist. Allowed tools: ${WRITER_TOOLS.join(", ")}.`;

/** tool/invalid.ts: the hidden tool's answer. */
export const invalidAnswer = (args: Json): ToolAnswer => {
  const error = typeof args === "object" && args !== null && !Array.isArray(args) ? String(args.error ?? "") : "";
  return { ok: false, error: `The tool call is invalid: ${error}` };
};

/** A stub: the rebuild's tools are not built (NOTES.md). */
export async function runTool(id: string, _input: Json): Promise<ToolAnswer> {
  return { ok: false, error: `The ${id} tool is not rebuilt in Mouseion's MiMo Code 0.1.17 runner.` };
}
