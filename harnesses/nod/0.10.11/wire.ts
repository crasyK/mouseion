// Nod 0.10.11's Chat Completions wire: pi 1.7.0's openai-completions adapter (@earendil-works/pi-ai, which Nod's
// agent and its curators call), with what Nod's model entry and extensions change. Apache-2.0 (c) n8n; MIT (c) Mario
// Zechner for pi.
//
// pi 1.7.0 builds the body as pi 1.5.2 does, so the pi entry's adapter is used (harnesses/pi/1.5.2/wire.ts) and only
// what differs is changed here:
// - Nod's model entry for a compatible endpoint (src/providers/pi/models.ts) sets compat {supportsStore: false,
//   maxTokensField: "max_tokens"}: no `store`, the output limit is `max_tokens`, at the place pi writes it;
// - OpenRouter's streamed `reasoning_details` are replayed after the tool calls, in place of the reasoning field, as
//   pine's pi 1.8 does (harnesses/pine/0.85.0/wire.ts, whose parser and merge are used);
// - a curator's message (memory-curator.ts: completeSimple with `content: JSON.stringify(input)`) is a string, not
//   text parts;
// - the tools are offered in the order pi activates them (`order`, the host's): the direct tools as Nod declares
//   them, then each deferred tool where nod_tool_search or a companion loaded it (gap N2).
import type { Request } from "#fausth/render.js";
import { PiWire, type Answer as PiAnswer, type WireConfig } from "../../pi/1.5.2/wire.js";
import { parseStream, type Answer } from "../../pine/0.85.0/wire.js";

export { toFausth, type WireConfig } from "../../pi/1.5.2/wire.js";
export { parseStream, type Answer };

type Obj = Record<string, unknown>;

export class NodWire extends PiWire {
  /** The names of the active tools in pi's order (the agent's); undefined: the file's order (a curator has none). */
  order?: string[];

  constructor(cfg: WireConfig, readonly opt: { stringUser?: boolean } = {}) {
    super(cfg);
  }

  /** As pine's pi 1.8 (and pi-ai 1.7.0's openai-completions.js): reasoning_details replace the reasoning field. */
  protected override finishAssistant(msg: Obj, answer: PiAnswer | undefined): void {
    const details = (answer as Answer | undefined)?.details;
    if (!details) return;
    if (answer?.reasoningField) delete msg[answer.reasoningField];
    msg.reasoning_details = details;
  }

  override body(request: Request): Obj {
    const pi = super.body(request);
    let messages = pi.messages as Obj[];
    if (this.opt.stringUser) {
      messages = messages.map((m) => m.role === "user" && Array.isArray(m.content)
        ? { ...m, content: (m.content as Obj[]).map((p) => String(p.text ?? "")).join("") }
        : m);
    }
    const out: Obj = {};
    for (const [k, v] of Object.entries(pi)) {
      if (k === "store") continue;
      if (k === "messages") out.messages = messages;
      else if (k === "max_completion_tokens") out.max_tokens = v;
      else if (k === "tools" && this.order) out.tools = ordered(v as Obj[], this.order);
      else out[k] = v;
    }
    return out;
  }
}

/** The offered tools in pi's activation order; a tool the order doesn't name keeps its place after those it does. */
function ordered(tools: Obj[], order: string[]): Obj[] {
  const name = (t: Obj) => String((t.function as Obj).name);
  const at = (t: Obj) => { const i = order.indexOf(name(t)); return i < 0 ? order.length : i; };
  return tools.map((t, i) => ({ t, i })).sort((a, b) => at(a.t) - at(b.t) || a.i - b.i).map((x) => x.t);
}

/**
 * The headers of Nod's model requests (the OpenAI SDK 7.59.0 under pi 1.7.0, Nod's fetch), by name, lower case.
 * `timeout`: seconds, pi's default 1800 or a bounded curator's 10. `node`: the Node version (the recording's).
 * Not compared: content-length and what the network adds (host, connection, authorization).
 */
export function headers(node: string, timeout = 1800, retry = 0): Record<string, string> {
  return {
    accept: "application/json",
    "x-stainless-retry-count": String(retry),
    "x-stainless-timeout": String(timeout),
    "x-stainless-lang": "js",
    "x-stainless-package-version": "7.59.0",
    "x-stainless-os": "Linux",
    "x-stainless-arch": "x64",
    "x-stainless-runtime": "node",
    "x-stainless-runtime-version": node,
    "user-agent": "nod",
    "content-type": "application/json",
    "accept-language": "*",
    "sec-fetch-mode": "cors",
    "accept-encoding": "gzip, deflate",
  };
}
