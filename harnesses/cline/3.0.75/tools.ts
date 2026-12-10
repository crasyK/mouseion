// Cline CLI 3.0.75's tools: stubs. The replay feeds the tool messages Cline sent; live answers every call with an
// error, as the rebuild doesn't run model-chosen commands (NOTES.md gap 9). How Cline's own executors answer (records
// `{query, result, error?, success}`, run_commands' concurrency and 48,000-char cut, read_files' numbered lines and
// 2,000-line / ~48k cap, the editor's create/replace/insert texts) is in research/cline-versions/tool-results.md and
// in the static check's recordings; the per-string 8,000-char cut every request applies is in wire.ts.
import type { Json } from "#fausth/values.js";

export type ToolAnswer = { ok: true; result: string } | { ok: false; error: string };

export async function runTool(id: string, _input: Json): Promise<ToolAnswer> {
  return { ok: false, error: `the ${id} tool is not rebuilt in Mouseion's Cline 3.0.75 runner` };
}
