// The tools of the OpenClaw 2026.11.1 rebuild: stubs. Replay feeds every call the result OpenClaw recorded (run.ts);
// live answers with a fixed text unless a real tool pack is plugged in here. OpenClaw's own tools (exec with its shell
// snapshot and background sessions, process, read/write/edit/apply_patch, the deferred tools behind dispatch_action)
// are environment, described as comments in harness.yaml (design.md §3).
import type { Json } from "#fausth/values.js";

export async function runTool(id: string, _input: Json): Promise<{ ok: true; result: Json } | { ok: false; error: string }> {
  return { ok: false, error: `Tool ${id} is a stub in this rebuild (tools.ts).` };
}
