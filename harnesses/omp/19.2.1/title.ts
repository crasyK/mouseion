// omp 19.2.1's title and title-card inputs: session/messages.ts (buildReplanTitleContext, textFromContent,
// thinkingFromContent) and tiny/message-preproc.ts (formatTitleConversationContext, cleanTinyMessage,
// truncateTinyMessage, formatTitleUserMessage), ported. MIT: Copyright (c) 2025 Mario Zechner; Copyright (c) 2025-2026
// Can Bölük; Copyright (c) 2026 Stencil Labs, Inc. (notice in NOTES.md).

export interface Turn { role: "user" | "assistant"; text?: string; thinking?: string }

const REPLAN_TITLE_CONTEXT_TURN_LIMIT = 6;
const REPLAN_TITLE_ANCHOR_CHARS = 400;
const MAX_TINY_MESSAGE_CHARS = 2000;
const MIN_STRIPPED_TITLE_CHARS = 12;
const FENCED_CODE_BLOCK = /```+[\s\S]*?(?:```+|$)/g;
const ANSI_ESCAPE = /\u001b\[[0-9;]*m/g;
const XML_BLOCK = /<([a-zA-Z][\w-]*)(?:\s[^>]*)?>[\s\S]*?<\/\1>/g;
const LONG_HEX_RUN = /\b[0-9a-fA-F]{12,}\b/g;
const RAW_SCAN_EDGE_CHARS = 262_144;
const CLEAN_WINDOW_EDGE_CHARS = 16_384;
const WINDOW_SEPARATOR = "\n…\n";

const windowEdges = (m: string, edge: number) => (m.length <= edge * 2 ? m : `${m.slice(0, edge)}${WINDOW_SEPARATOR}${m.slice(-edge)}`);
const collapseWhitespace = (m: string) => m.replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();

function stripCodeBlocks(message: string): string {
  const cleaned = collapseWhitespace(message.replace(FENCED_CODE_BLOCK, " "));
  return cleaned.length >= MIN_STRIPPED_TITLE_CHARS ? cleaned : message;
}

export function cleanTinyMessage(message: string): string {
  const fenceStripped = stripCodeBlocks(windowEdges(message, RAW_SCAN_EDGE_CHARS).replace(ANSI_ESCAPE, ""));
  return collapseWhitespace(windowEdges(fenceStripped, CLEAN_WINDOW_EDGE_CHARS).replace(XML_BLOCK, " ").replace(LONG_HEX_RUN, (m) => m.slice(0, 7)));
}

export function truncateTinyMessage(message: string, max = MAX_TINY_MESSAGE_CHARS): string {
  if (message.length <= max) return message;
  let omitted = message.length - max;
  let marker = "";
  let headChars = 0;
  let tailChars = 0;
  for (let pass = 0; pass < 2; pass++) {
    marker = `\n[… ${omitted} chars omitted …]\n`;
    const kept = Math.max(0, max - marker.length);
    headChars = Math.ceil((kept * 2) / 3);
    tailChars = kept - headChars;
    omitted = message.length - headChars - tailChars;
  }
  marker = `\n[… ${omitted} chars omitted …]\n`;
  return `${message.slice(0, headChars)}${marker}${tailChars > 0 ? message.slice(-tailChars) : ""}`;
}

export function formatTitleConversationContext(turns: readonly Turn[]): string {
  const formatted: string[] = [];
  for (const turn of turns) {
    const sections: string[] = [];
    const text = cleanTinyMessage(turn.text ?? "").trim();
    if (text) sections.push(text);
    const thinking = turn.role === "assistant" ? cleanTinyMessage(turn.thinking ?? "").trim() : "";
    if (thinking) sections.push(`<think>\n${thinking}\n</think>`);
    if (sections.length === 0) continue;
    formatted.push(`<${turn.role}>\n${sections.join("\n\n")}\n</${turn.role}>`);
  }
  if (formatted.length === 0) return "";
  return truncateTinyMessage(`<chat>\n${formatted.join("\n\n")}\n</chat>`);
}

/** A message as the title sees it: the operator's prompts and assistant turns (trimmed text and thinking). */
export function turnOf(role: "user" | "assistant", text: string, thinking = ""): Turn | undefined {
  const t = text.trim();
  const k = role === "assistant" ? thinking.trim() : "";
  if (!t && !k) return undefined;
  return { role, ...(t ? { text: t } : {}), ...(k ? { thinking: k } : {}) };
}

/** buildReplanTitleContext over the session's messages, already reduced to turns (undefined: a message that makes none). */
export function replanTitleContext(messages: (Turn | undefined)[]): string {
  const recent: Turn[] = [];
  let i = messages.length - 1;
  for (; i >= 0 && recent.length < REPLAN_TITLE_CONTEXT_TURN_LIMIT; i--) {
    const t = messages[i];
    if (t) recent.push(t);
  }
  recent.reverse();
  const earlierUsers: Turn[] = [];
  for (let j = 0; j <= i; j++) {
    const t = messages[j];
    if (t?.role === "user") earlierUsers.push(t);
  }
  const anchors: Turn[] = [];
  const opening = earlierUsers[0];
  if (opening) anchors.push(opening);
  const latest = earlierUsers.at(-1);
  if (latest && latest !== opening && !recent.some((t) => t.role === "user")) anchors.push(latest);
  const bounded = anchors.map((t) => ({ ...t, text: t.text?.slice(0, REPLAN_TITLE_ANCHOR_CHARS) }));
  return formatTitleConversationContext([...bounded, ...recent]);
}

/** The card request's user message for a title (formatTitleUserMessage). */
export function cardInput(title: string): string {
  if (/^\s*<chat>[\s\S]*<\/chat>\s*$/.test(title)) return title;
  return `<user>\n${truncateTinyMessage(cleanTinyMessage(title))}\n</user>`;
}

/** The title in a title reply: `<title>…</title>`; null for `<title/>`, an empty title or none. */
export function parseTitle(reply: string): string | null {
  const m = /<title>([\s\S]*?)<\/title>/.exec(reply);
  const t = m?.[1]?.trim();
  return t ? t : null;
}
