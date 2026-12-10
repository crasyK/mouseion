// OpenClaw's tool-name resolution for a reply's calls (src/agents/embedded-agent-runner/run/
// attempt-tool-call-name-resolution.ts resolveToolCallName, src/agents/tool-policy-shared.ts normalizeToolPolicyName):
// a name is trimmed, then matched exactly, by its lower-case policy name (aliases `bash` -> `exec`, `apply-patch` ->
// `apply_patch`, `tool_call` -> `dispatch_action`, `cron` -> `automations`), case-insensitively, and as a structured
// name (`functions.exec`, `tools/exec`, `exec<…`). The resolved name is the one the call runs under and the one later
// requests show. MIT License, Copyright (c) 2026 OpenClaw Foundation.
const ALIASES = new Map([["bash", "exec"], ["apply-patch", "apply_patch"], ["tool_call", "dispatch_action"], ["cron", "automations"]]);
const lower = (s: string) => s.trim().toLowerCase();
const policyName = (s: string) => ALIASES.get(lower(s)) ?? lower(s);

function caseInsensitive(raw: string, allowed: Set<string>): string | null {
  const folded = lower(raw);
  let match: string | null = null;
  for (const name of allowed) {
    if (lower(name) !== folded) continue;
    if (match && match !== name) return null;
    match = name;
  }
  return match;
}

function exact(raw: string, allowed: Set<string>): string | null {
  if (allowed.has(raw)) return raw;
  const n = policyName(raw);
  if (allowed.has(n)) return n;
  return caseInsensitive(raw, allowed) ?? caseInsensitive(n, allowed);
}

function structuredCandidates(raw: string): string[] {
  const trimmed = raw.trim();
  if (!trimmed) return [];
  const out = new Set<string>();
  const add = (v: string) => {
    const c = v.trim();
    if (c) {
      out.add(c);
      out.add(policyName(c));
    }
  };
  add(trimmed);
  const seeds = [trimmed];
  const offsets = ['"', "'", "<"].map((s) => trimmed.indexOf(s)).filter((o) => o > 0);
  if (offsets.length > 0) {
    const prefix = trimmed.slice(0, Math.min(...offsets));
    add(prefix);
    seeds.push(prefix);
  }
  for (const seed of seeds) {
    const dotted = seed.replace(/\//g, ".");
    add(dotted);
    const parts = dotted.split(".").map((p) => p.trim()).filter(Boolean);
    for (let i = 1; i < parts.length; i++) add(parts.slice(i).join("."));
  }
  return [...out];
}

function structured(raw: string, allowed: Set<string>): string | null {
  const c = structuredCandidates(raw);
  for (const x of c) if (allowed.has(x)) return x;
  for (const x of c) {
    const m = caseInsensitive(x, allowed);
    if (m) return m;
  }
  return null;
}

const malformedCounter = (raw: string) => {
  const d = raw.trim().replace(/\//g, ".");
  return /^(?:functions?|tools?)[._-]?/i.test(d) && /(?:[:._-]\d+|\d+)$/.test(d);
};

/** The name a call runs under (inferring a name from the call id is not ported: a blank name fails the reply first). */
export function resolveToolCallName(raw: string, allowed: Set<string>): string {
  const trimmed = raw.trim();
  if (!trimmed) return raw;
  const r = exact(trimmed, allowed);
  if (r) return r;
  if (malformedCounter(trimmed)) return trimmed;
  return structured(trimmed, allowed) ?? trimmed;
}
