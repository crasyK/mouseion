// Stub tools for `run.ts live` (never run here): run_shell_command, read_file, write_file, list_directory with Gemini
// CLI's result wording for the plain cases; every other tool answers that it isn't implemented. A replay never calls
// these: it takes every result from the recording. Wording from Gemini CLI 0.71.1 (Apache-2.0, Copyright 2025 Google
// LLC; the notice is in NOTES.md).
import { execFile } from "node:child_process";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { isAbsolute, join } from "node:path";
import type { Json } from "#fausth/values.js";

type Obj = Record<string, any>;
type Result = { ok: true; result: string } | { ok: false; error: string };

/** The first error of ajv 8 (allErrors off) as `errorsText(errors, {dataVar: "params"})` words it, for the cases
 * Gemini CLI's schemas can produce: required, type, enum, minimum, additionalProperties. Approximate: a replay uses
 * the recorded text (NOTES gap 5). */
export function ajvMessage(schema: Obj, args: Json): string | null {
  if (typeof args !== "object" || args === null || Array.isArray(args)) return "params must be object";
  const a = args as Obj;
  for (const r of (schema.required ?? []) as string[]) if (!(r in a)) return `params must have required property '${r}'`;
  if (schema.additionalProperties === false) {
    for (const k of Object.keys(a)) if (!(k in (schema.properties ?? {}))) return "params must NOT have additional properties";
  }
  for (const [k, v] of Object.entries(a)) {
    const p = schema.properties?.[k] as Obj | undefined;
    if (!p) continue;
    const t = p.type;
    const is = (ty: string) => ty === "integer" ? Number.isInteger(v) : ty === "number" ? typeof v === "number" : ty === "array" ? Array.isArray(v)
      : ty === "object" ? typeof v === "object" && v !== null && !Array.isArray(v) : ty === "null" ? v === null : typeof v === ty;
    if (t && !(Array.isArray(t) ? t.some(is) : is(t))) return `params/${k} must be ${Array.isArray(t) ? t.join(",") : t}`;
    if (p.enum && !p.enum.some((e: unknown) => JSON.stringify(e) === JSON.stringify(v))) return `params/${k} must be equal to one of the allowed values`;
    if (typeof p.minimum === "number" && typeof v === "number" && v < p.minimum) return `params/${k} must be >= ${p.minimum}`;
  }
  return null;
}

export async function runTool(id: string, args: Obj, cwd: string): Promise<Result> {
  const abs = (p: string) => (isAbsolute(p) ? p : join(cwd, p));
  if (id === "run_shell_command") {
    return new Promise((resolve) => {
      const child = execFile("bash", ["-c", String(args.command)], { cwd, maxBuffer: 1 << 26 }, (err, stdout, stderr) => {
        const out = `${stdout}${stderr}` || "(empty)";
        const code = err && typeof (err as Obj).code === "number" ? (err as Obj).code : 0;
        const lines = [`Output: ${out.replace(/\n$/, "")}`];
        if (code) lines.push(`Exit Code: ${code}`);
        lines.push(`Process Group PGID: ${child.pid}`);
        resolve({ ok: true, result: `<untrusted_context>\n${lines.join("\n").replaceAll("</untrusted_context>", "&lt;/untrusted_context&gt;")}\n</untrusted_context>` });
      });
    });
  }
  if (id === "read_file") {
    const p = abs(String(args.file_path));
    if (!existsSync(p)) return { ok: false, error: `File not found: ${p}` };
    return { ok: true, result: readFileSync(p, "utf8") };
  }
  if (id === "write_file") {
    const p = abs(String(args.file_path));
    const existed = existsSync(p);
    writeFileSync(p, String(args.content));
    return { ok: true, result: existed ? `Successfully overwrote file: ${p}.` : `Successfully created and wrote to new file: ${p}.` };
  }
  if (id === "list_directory") {
    const p = abs(String(args.dir_path ?? "."));
    const names = readdirSync(p);
    return { ok: true, result: names.length === 0 ? `Directory ${p} is empty.` : `Directory listing for ${p}:\n${names.join("\n")}` };
  }
  return { ok: false, error: `Tool "${id}" is not implemented in this rebuild's stub tools.` };
}
