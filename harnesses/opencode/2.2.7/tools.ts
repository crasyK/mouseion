// OpenCode 2.2.7's 13 tools: stubs. Replay feeds the tool results OpenCode sent; live runs answer every call with
// OpenCode's error envelope (the rebuild doesn't run model-chosen commands). How OpenCode's own tools answer is in
// harness.yaml's comments and research/opencode-versions/tool-results.md. MIT, (c) 2025 opencode.
import type { Json } from "#fausth/values.js";
import { errorEnvelope } from "./wire.js";

export const TOOL_IDS = ["edit", "experimental_image_generate", "glob", "grep", "question", "read", "shell", "skill",
  "subagent", "webfetch", "websearch", "write", "execute"] as const;

export type ToolAnswer = { ok: true; result: string } | { ok: false; error: string };

/** A stub: the rebuild's tools are not built (NOTES.md). */
export async function runTool(id: string, _input: Json): Promise<ToolAnswer> {
  return { ok: false, error: errorEnvelope("unknown", `The ${id} tool is not rebuilt in Mouseion's OpenCode 2.2.7 runner.`) };
}
