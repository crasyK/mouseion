// Server-sent events split as the recording proxy splits them (proxy/recorder.py SSEStats): events end at a blank
// line, lines at \r\n, \n or \r only, an event's `data:` lines joined by \n with the space after the colon dropped.
// The twin of lib/py/mouseion_lib/sse.py.
import type { Obj } from "./recording.js";

export interface Event { name: string; data: string }

/** Every event with data, in order (a last event without its blank line included). */
export function events(text: string): Event[] {
  const out: Event[] = [];
  for (const block of text.split(/\r?\n\r?\n/)) {
    let name = "";
    const data: string[] = [];
    for (const line of block.split(/\r\n|\n|\r/)) {
      if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ +/, ""));
      else if (line.startsWith("event:")) name = line.slice(6).trim();
    }
    if (data.length > 0) out.push({ name, data: data.join("\n") });
  }
  return out;
}

/** The events' JSON objects (data that isn't a JSON object skipped) and whether `[DONE]` came. */
export function objects(text: string): { objects: Obj[]; done: boolean } {
  const out: Obj[] = [];
  let done = false;
  for (const e of events(text)) {
    if (e.data.trim() === "[DONE]") { done = true; continue; }
    try {
      const v = JSON.parse(e.data) as unknown;
      if (v && typeof v === "object" && !Array.isArray(v)) out.push(v as Obj);
    } catch { /* not JSON: skipped */ }
  }
  return { objects: out, done };
}
