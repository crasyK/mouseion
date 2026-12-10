// A recording: the lines Mouseion's proxy (proxy/recorder.py) writes for one trial, one JSON object per request
// (seq, method, url_path or older `path`, status, req_text, req_headers, resp_text, ts, latency_s, error,
// client_disconnected). The twin of lib/py/mouseion_lib/recording.py.
import { readFileSync } from "node:fs";

export type Obj = Record<string, unknown>;
export type Line = Obj & { seq?: number; method?: string; status?: number; req_text?: string; resp_text?: string };
/** A request line with its body parsed. */
export type RequestLine = Line & { body: Obj; req_text: string };

/** Every line of a recording, in order. */
export function readLines(path: string): Line[] {
  return readFileSync(path, "utf8").split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l) as Line);
}

/** The request's path at the endpoint (`/v1/chat/completions`), for old and new proxy lines alike. */
export function urlPath(e: Line): string {
  if (typeof e.url_path === "string" && e.url_path) return e.url_path;
  const p = typeof e.path === "string" ? e.path : "";
  return e.answered_by === "proxy" ? p : `/v1${p}`;
}

/** Whether the client got a whole answer with status 200 (no error, no hang-up). */
export function answered(e: Line): boolean {
  return !e.error && !e.client_disconnected && Number(e.status ?? 0) === 200;
}

/** The line as a report names a request it doesn't compare: `seq <n> <method> <path> (HTTP <status>)`. */
export function summary(e: Line): string {
  const field = (k: string) => (e[k] === undefined || e[k] === null ? "" : JSON.stringify(e[k]));
  return `seq ${field("seq")} ${String(e.method ?? "")} ${urlPath(e)} (HTTP ${field("status")})`;
}

/** The answer broke off (a timeout, a dropped connection): the client never got it. */
export function incomplete(e: Line): boolean {
  return Boolean(e.client_disconnected || e.error);
}

/** The lines of one kind of request (method and exact path or suffix) that carry a body, with the body parsed. */
export function requests(lines: Line[], sel: { method?: string; path?: string; suffix?: string; where?: (e: Line) => boolean } = {}): RequestLine[] {
  const out: RequestLine[] = [];
  for (const e of lines) {
    const p = urlPath(e);
    if (e.method !== (sel.method ?? "POST") || typeof e.req_text !== "string" || !e.req_text) continue;
    if ((sel.path !== undefined && p !== sel.path) || (sel.suffix !== undefined && !p.endsWith(sel.suffix))) continue;
    if (sel.where && !sel.where(e)) continue;
    out.push({ ...e, body: JSON.parse(e.req_text) as Obj, req_text: e.req_text });
  }
  return out;
}

/** Every recorded request as [method, path, body text]: what a wire comparison checks. */
export function sequence(lines: Line[]): [string, string, string][] {
  return lines.map((e) => [String(e.method ?? ""), urlPath(e), typeof e.req_text === "string" ? e.req_text : ""]);
}
