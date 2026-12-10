// pine 0.85.0's Chat Completions wire: pi 1.8.0's openai-completions adapter (pi's own request, which pine's agents
// and its tool-less calls send) with pine's before_provider_request rewrite (agents.ts steady()) for an owner's
// conversation. MIT (c) pine's authors and Mario Zechner.
//
// pi 1.8.0 builds the body as pi 1.5.2 does (research/pine-versions/pi-1.5.2-to-1.8.0.md), so the pi entry's adapter
// is used as it is (harnesses/pi/1.5.2/wire.ts) and only what differs is changed here:
// - pine's models.json sets compat {supportsStore: false, maxTokensField: "max_tokens"} (models.ts addModelServer):
//   no `store`, and the output limit is `max_tokens`, at the place pi writes it;
// - a call without a system prompt (a route's `call` without `system`) has no system message;
// - an owner's conversation (steady()): the head, the first context message, is sent as a string, and pine's
//   acknowledgement follows it as an assistant message (the harness file's second context message, an assistant's;
//   Fausth 0.7.6). Both are pine's before_provider_request rewrite: pi's estimate for max_tokens counts pi's own context (files and folder in the system prompt, no head): the same
//   characters, so the estimate is the same up to a few separators; it only matters when the window is nearly full.
import type { Request } from "#fausth/render.js";
import { PiWire, type WireConfig } from "../../pi/1.5.2/wire.js";

import { parseStream as piParseStream, type Answer as PiAnswer } from "../../pi/1.5.2/wire.js";

export { toFausth, type WireConfig } from "../../pi/1.5.2/wire.js";

type Obj = Record<string, unknown>;

/** pi 1.8's answer: pi 1.5.2's plus the `reasoning_details` OpenRouter streams (openai-completions.js), merged as
 * pi-ai's appendOpenAIReasoningDetail merges them. */
export interface Answer extends PiAnswer { details?: Obj[] }

const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const commonOk = (d: Obj) => (d.id === undefined || d.id === null || typeof d.id === "string")
  && (d.format === undefined || typeof d.format === "string") && (d.index === undefined || typeof d.index === "number");

/** pi-ai's parseOpenAIReasoningDetail (openai-completions-reasoning.js). */
function parseDetail(d: unknown): Obj | undefined {
  if (!isObj(d) || !commonOk(d)) return undefined;
  if (d.type === "reasoning.summary" && typeof d.summary === "string") return d;
  if (d.type === "reasoning.encrypted" && typeof d.data === "string") return d;
  if (d.type === "reasoning.text") {
    if (typeof d.text === "string" && (d.signature === undefined || d.signature === null || typeof d.signature === "string")) return d;
    if ((d.text === undefined || d.text === null) && typeof d.signature === "string" && d.signature.length > 0) return { ...d, text: "" };
  }
  return undefined;
}

/** pi-ai's appendOpenAIReasoningDetail. */
function appendDetail(details: Obj[], d: Obj): void {
  const last = details[details.length - 1];
  const same = last !== undefined && (d.index === undefined || last.index === undefined || d.index === last.index);
  // As pi-ai's fillMissingCommonReasoningDetailFields; a field still undefined is left out (pi stores the details as
  // JSON in the thinking block's signature, which drops it).
  const fill = () => {
    if (last!.id == null && d.id !== undefined) last!.id = d.id;
    if (!last!.format && d.format !== undefined) last!.format = d.format;
    if (last!.index == null && d.index !== undefined) last!.index = d.index;
  };
  if (same && d.type === "reasoning.text" && last.type === "reasoning.text") {
    last.text = String(last.text) + String(d.text);
    if (d.signature) last.signature ||= d.signature;
    fill();
    return;
  }
  if (same && d.type === "reasoning.summary" && last.type === "reasoning.summary") {
    last.summary = String(last.summary) + String(d.summary);
    fill();
    return;
  }
  details.push({ ...d });
}

export function parseStream(body: string): Answer {
  const a: Answer = piParseStream(body);
  let details: Obj[] | undefined;
  for (const line of body.split("\n")) {
    if (!line.startsWith("data:")) continue;
    const data = line.slice(5).trim();
    if (data === "" || data === "[DONE]") continue;
    let chunk: unknown;
    try { chunk = JSON.parse(data); } catch { continue; }
    const choices = isObj(chunk) && Array.isArray(chunk.choices) ? chunk.choices : [];
    const delta = isObj(choices[0]) && isObj(choices[0].delta) ? choices[0].delta : undefined;
    if (!delta || !Array.isArray(delta.reasoning_details)) continue;
    for (const raw of delta.reasoning_details) {
      const d = parseDetail(raw);
      if (!d) continue;
      details ??= [];
      appendDetail(details, d);
    }
  }
  if (details) a.details = details;
  return a;
}

export class PineWire extends PiWire {
  /** `head`: the request's first message is the head of an owner's conversation (harness.yaml's session_start). */
  constructor(cfg: WireConfig, readonly opt: { head: boolean }) {
    super(cfg);
  }

  /** pi 1.8: an answer with reasoning_details replays them (after the tool calls) instead of a reasoning field. */
  protected override finishAssistant(msg: Obj, answer: PiAnswer | undefined): void {
    const details = (answer as Answer | undefined)?.details;
    if (!details) return;
    if (answer?.reasoningField) delete msg[answer.reasoningField];
    msg.reasoning_details = details;
  }

  override body(request: Request): Obj {
    // pi never sees the acknowledgement (pine adds it to pi's request): it is left out of pi's body and its estimate
    let ack: string | undefined;
    if (this.opt.head) {
      const at = request.messages.findIndex((m) => m.role === "user");
      const next = request.messages[at + 1];
      if (at < 0 || next?.role !== "assistant" || next.tool_calls.length > 0) throw new Error("an owner's conversation opens with the head and pine's acknowledgement");
      ack = next.text;
      request = { ...request, messages: [...request.messages.slice(0, at + 1), ...request.messages.slice(at + 2)] };
    }
    const pi = super.body(request);
    let messages = pi.messages as Obj[];
    if (request.system === "") messages = messages.slice(1);
    if (ack !== undefined) {
      const at = messages.findIndex((m) => m.role === "user");
      const head = messages[at]!;
      const text = Array.isArray(head.content) ? (head.content as Obj[]).map((p) => String(p.text ?? "")).join("") : String(head.content);
      messages = [...messages.slice(0, at), { role: "user", content: text }, { role: "assistant", content: ack }, ...messages.slice(at + 1)];
    }
    const out: Obj = {};
    for (const [k, v] of Object.entries(pi)) {
      if (k === "store") continue;
      if (k === "messages") out.messages = messages;
      else if (k === "max_completion_tokens") out.max_tokens = v;
      else out[k] = v;
    }
    return out;
  }
}

/**
 * The headers pine's requests carry (the OpenAI SDK 7.59.0 under pi 1.8.0), by name, lower case. `agent`: an agent's
 * request, which sets a timeout of 300 s (pine's request timeout); a tool-less call (route call, judge) sets none.
 * `node`: the Node version, a host value (the recording's). Not compared: content-length and what the proxy or the
 * network adds (host, connection, authorization).
 */
export function headers(kind: "agent" | "call", node: string, retry = 0): Record<string, string> {
  return {
    accept: "application/json",
    "x-stainless-retry-count": String(retry),
    ...(kind === "agent" ? { "x-stainless-timeout": "300" } : {}),
    "x-stainless-lang": "js",
    "x-stainless-package-version": "7.59.0",
    "x-stainless-os": "Linux",
    "x-stainless-arch": "x64",
    "x-stainless-runtime": "node",
    "x-stainless-runtime-version": node,
    "user-agent": `pi/1.8.0 (linux; node/${node}; x64)`,
    "content-type": "application/json",
  };
}
