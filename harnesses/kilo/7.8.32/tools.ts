// Kilo CLI 7.8.32's 23 tools: stubs. Replay feeds the tool results Kilo sent; live runs answer every call with a
// fixed failure (the rebuild doesn't run model-chosen commands). How Kilo's own tools answer is in
// research/kilo-versions/tool-results.md. MIT, (c) 2026 Kilo Code, (c) 2025 opencode.
import type { Json } from "#fausth/values.js";

export const TOOL_IDS = ["agent_manager_models", "background_process", "bash", "board_post", "board_read", "cancel_wakeup",
  "cron_create", "cron_delete", "cron_list", "edit", "glob", "goal", "goal_report", "grep", "kilo_local_recall", "link_pr",
  "read", "schedule_wakeup", "skill", "task", "todowrite", "webfetch", "write"] as const;

export type ToolAnswer = { ok: true; result: string } | { ok: false; error: string };

/** A stub: the rebuild's tools are not built (NOTES.md). */
export async function runTool(id: string, _input: Json): Promise<ToolAnswer> {
  return { ok: false, error: `The ${id} tool is not rebuilt in Mouseion's Kilo CLI 7.8.32 runner.` };
}
