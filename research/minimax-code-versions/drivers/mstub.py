# PRIVATE STUDY ONLY - never publish or quote these harnesses' prompts outside this local repo (proprietary harnesses).
"""Recording stub speaking three model formats on 127.0.0.1 (round 6 part 2: Antigravity CLI, Muse Code).

Records every request (seq, t, method, path, request line, headers in order, body as utf-8 and base64) to --out
(JSONL). A model request is a POST whose path contains one of: chat/completions, /responses, :generateContent,
:streamGenerateContent, :countTokens, /messages. Its format is told by the path:

  gemini     .../models/<m>:generateContent | :streamGenerateContent (SSE when ?alt=sse) | :countTokens
  responses  .../responses   (SSE events when body has "stream": true)
  chat       .../chat/completions

Without --script every model request is held open (never answered), except countTokens (answered with a count).
With --script, each model request takes the first unused entry whose `match` substring is in the body (null =
any) and whose `not` substring isn't, and whose optional `fmt` equals the request's format:

  {"match": str|null, "not": str|null, "fmt": "gemini"|"responses"|"chat"|null,
   "reply": {"content": str?, "reasoning_content": str?,
             "tool_calls": [{"id": str?, "name": str, "arguments": str (JSON text)}]?,
             "finish_reason": str?, "usage": {"prompt_tokens","completion_tokens","total_tokens"}?,
             "status": int?, "error": str?, "error_body": obj?, "raw_body": str?}}

`raw_body` sends those bytes as the whole answer (200, content type by format). A request with no entry left is held
open. Gemini answers carry each call complete (`functionCall` with `args` as an object; `id` if given). Responses
answers emit response.created, output_item.added/done per item (reasoning, message, function_call),
response.completed with usage. GET */models answered from --models-json if given, else 404. Nothing here runs a
command.
"""
import argparse, base64, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--out", required=True)
ap.add_argument("--script", default=None)
ap.add_argument("--models-json", default=None)
ap.add_argument("--crlf", action="store_true", help="Gemini SSE events end with \\r\\n\\r\\n (as Google's server)")
args = ap.parse_args()
script = json.load(open(args.script)) if args.script else []
used = [False] * len(script)
lock = threading.Lock()
seq = [0]

MODEL_KEYS = ("chat/completions", "/responses", ":generateContent", ":streamGenerateContent", ":countTokens",
              "/messages")


def fmt_of(path):
    if "generateContent" in path or "GenerateContent" in path or ":countTokens" in path:
        return "gemini"
    if "/responses" in path:
        return "responses"
    return "chat"


def pick(text, fmt):
    with lock:
        for i, e in enumerate(script):
            if used[i]:
                continue
            if e.get("fmt") not in (None, fmt):
                continue
            if e.get("match") is not None and e["match"] not in text:
                continue
            if e.get("not") is not None and e["not"] in text:
                continue
            used[i] = True
            return i, e["reply"]
    return None, None


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _body(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            out = b""
            while True:
                n = int(self.rfile.readline().strip().split(b";")[0], 16)
                if n == 0:
                    self.rfile.readline()
                    break
                out += self.rfile.read(n)
                self.rfile.readline()
            return out
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _rec(self, body, extra=None):
        with lock:
            seq[0] += 1
            rec = {"seq": seq[0], "t": time.time(), "method": self.command, "path": self.path,
                   "request_line": self.raw_requestline.decode("latin-1").rstrip("\r\n"),
                   "headers": [[k, v] for k, v in self.headers.items()],
                   "body_len": len(body), "body_b64": base64.b64encode(body).decode()}
            try:
                rec["body_text"] = body.decode("utf-8")
            except UnicodeDecodeError:
                pass
            if extra:
                rec.update(extra)
            with open(args.out, "a") as f:
                f.write(json.dumps(rec) + "\n")

    def _json(self, st, obj, ctype="application/json"):
        b = json.dumps(obj).encode()
        self.send_response(st)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._rec(b"")
        if args.models_json and self.path.split("?")[0].rstrip("/").endswith("/models"):
            b = open(args.models_json, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        self._json(404, {"error": {"code": 404, "message": "not found (stub)", "status": "NOT_FOUND"}})

    def do_HEAD(self):
        self._rec(b"")
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_POST(self):
        body = self._body()
        text = body.decode("utf-8", "replace")
        path = self.path
        if path.split("?")[0].endswith("/input_tokens"):
            # round 7: MiniMax Code's token-count probe; answered like a server without the Responses API
            self._rec(body, {"fmt": "input_tokens"})
            self._json(404, {"detail": "Not Found"})
            return
        if not any(k in path for k in MODEL_KEYS):
            self._rec(body)
            self._json(404, {"error": {"code": 404, "message": "not found (stub)", "status": "NOT_FOUND"}})
            return
        fmt = fmt_of(path)
        if ":countTokens" in path:
            self._rec(body, {"fmt": fmt})
            self._json(200, {"totalTokens": max(1, len(body) // 4)})
            return
        i, rep = pick(text, fmt)
        self._rec(body, {"script_entry": i, "fmt": fmt})
        if rep is None:
            while True:
                time.sleep(3600)
        if rep.get("status") and rep.get("error_body") is not None:
            self._json(rep["status"], rep["error_body"])
            return
        if rep.get("status"):
            st = rep["status"]
            self._json(st, {"error": {"code": st, "message": rep.get("error", "stub error"),
                                      "status": "UNAVAILABLE" if st >= 500 else "INVALID_ARGUMENT"}})
            return
        if rep.get("raw_body") is not None:
            b = rep["raw_body"].encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream" if "alt=sse" in path or '"stream":true' in text
                             else "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        try:
            req = json.loads(text)
        except Exception:
            req = {}
        getattr(self, "_answer_" + fmt)(i or 0, rep, req, path)

    # ---- Gemini generateContent -------------------------------------------------------------
    def _answer_gemini(self, i, rep, req, path):
        model = path.split("/models/")[-1].split(":")[0] if "/models/" in path else "stub-model"
        u = rep.get("usage", {"prompt_tokens": 1000, "completion_tokens": 20, "total_tokens": 1020})
        usage = {"promptTokenCount": u["prompt_tokens"], "candidatesTokenCount": u["completion_tokens"],
                 "totalTokenCount": u["total_tokens"]}
        calls = rep.get("tool_calls") or []
        fr = rep.get("finish_reason", "STOP")
        parts_seq = []
        if rep.get("reasoning_content"):
            parts_seq.append({"text": rep["reasoning_content"], "thought": True})
        if rep.get("content"):
            parts_seq.append({"text": rep["content"]})
        for c in calls:
            try:
                a = json.loads(c["arguments"])
            except Exception:
                a = {"_unparseable": c["arguments"]}
            fc = {"name": c["name"], "args": a}
            if c.get("id"):
                fc = {"id": c["id"], "name": c["name"], "args": a}
            parts_seq.append({"functionCall": fc})
        rid = "stubresp%04d" % i
        if "alt=sse" in path or ":streamGenerateContent" in path:
            self._sse_start()
            end = b"\r\n\r\n" if args.crlf else b"\n\n"
            if not parts_seq:
                parts_seq = [{"text": ""}]
            for k, p in enumerate(parts_seq):
                last = k == len(parts_seq) - 1
                cand = {"content": {"parts": [p], "role": "model"}, "index": 0}
                if last:
                    cand["finishReason"] = fr
                ev = {"candidates": [cand], "modelVersion": model, "responseId": rid}
                if last:
                    ev["usageMetadata"] = usage
                self.wfile.write(b"data: " + json.dumps(ev).encode() + end)
                self.wfile.flush()
            self.close_connection = True
        else:
            self._json(200, {"candidates": [{"content": {"parts": parts_seq or [{"text": ""}], "role": "model"},
                                             "finishReason": fr, "index": 0}],
                             "usageMetadata": usage, "modelVersion": model, "responseId": rid})

    # ---- OpenAI Responses -------------------------------------------------------------------
    def _answer_responses(self, i, rep, req, path):
        u = rep.get("usage", {"prompt_tokens": 1000, "completion_tokens": 20, "total_tokens": 1020})
        usage = {"input_tokens": u["prompt_tokens"], "input_tokens_details": {"cached_tokens": 0},
                 "output_tokens": u["completion_tokens"], "output_tokens_details": {"reasoning_tokens": 0},
                 "total_tokens": u["total_tokens"]}
        model = rep.get("model", req.get("model", "stub-model"))
        rid = "resp_stub%04d" % i
        items = []
        if rep.get("reasoning_content"):
            items.append({"type": "reasoning", "id": "rs_stub%04d" % i, "summary": [],
                          "content": [{"type": "reasoning_text", "text": rep["reasoning_content"]}]})
        if rep.get("content"):
            items.append({"type": "message", "id": "msg_stub%04d" % i, "status": "completed", "role": "assistant",
                          "content": [{"type": "output_text", "annotations": [], "text": rep["content"]}]})
        for k, c in enumerate(rep.get("tool_calls") or []):
            fc = {"type": "function_call", "id": "fc_stub%04d_%d" % (i, k), "status": "completed",
                  "arguments": c["arguments"], "call_id": c.get("id") or "call_stub%04d_%d" % (i, k),
                  "name": c["name"]}
            if c.get("namespace"):
                fc["namespace"] = c["namespace"]
            items.append(fc)
        resp = {"id": rid, "object": "response", "created_at": 1764000000, "status": "completed", "model": model,
                "output": items, "usage": usage}
        if not req.get("stream"):
            self._json(200, resp)
            return
        self._sse_start()
        n = [0]

        def ev(typ, obj):
            obj = dict({"type": typ, "sequence_number": n[0]}, **obj)
            n[0] += 1
            self.wfile.write(b"event: " + typ.encode() + b"\ndata: " + json.dumps(obj).encode() + b"\n\n")
            self.wfile.flush()

        pre = dict(resp, status="in_progress", output=[], usage=None)
        ev("response.created", {"response": pre})
        ev("response.in_progress", {"response": pre})
        for k, it in enumerate(items):
            added = dict(it)
            if it["type"] == "message":
                added = dict(it, status="in_progress", content=[])
            ev("response.output_item.added", {"output_index": k, "item": added})
            if it["type"] == "message":
                part = {"type": "output_text", "annotations": [], "text": ""}
                ev("response.content_part.added", {"item_id": it["id"], "output_index": k, "content_index": 0,
                                                   "part": part})
                ev("response.output_text.delta", {"item_id": it["id"], "output_index": k, "content_index": 0,
                                                  "delta": it["content"][0]["text"]})
                ev("response.output_text.done", {"item_id": it["id"], "output_index": k, "content_index": 0,
                                                 "text": it["content"][0]["text"]})
                ev("response.content_part.done", {"item_id": it["id"], "output_index": k, "content_index": 0,
                                                  "part": it["content"][0]})
            elif it["type"] == "function_call":
                ev("response.function_call_arguments.delta", {"item_id": it["id"], "output_index": k,
                                                              "delta": it["arguments"]})
                ev("response.function_call_arguments.done", {"item_id": it["id"], "output_index": k,
                                                             "arguments": it["arguments"]})
            elif it["type"] == "reasoning":
                ev("response.reasoning_text.delta", {"item_id": it["id"], "output_index": k, "content_index": 0,
                                                     "delta": it["content"][0]["text"]})
                ev("response.reasoning_text.done", {"item_id": it["id"], "output_index": k, "content_index": 0,
                                                    "text": it["content"][0]["text"]})
            ev("response.output_item.done", {"output_index": k, "item": it})
        ev("response.completed", {"response": resp})
        self.close_connection = True

    # ---- Chat Completions -------------------------------------------------------------------
    def _answer_chat(self, i, rep, req, path):
        model = rep.get("model", req.get("model", "stub-model"))
        calls = rep.get("tool_calls") or []
        finish = rep.get("finish_reason", "tool_calls" if calls else "stop")
        usage = rep.get("usage", {"prompt_tokens": 1000, "completion_tokens": 20, "total_tokens": 1020})
        cid = "chatcmpl-stub%04d" % i
        if req.get("stream"):
            self._sse_start()

            def ev(delta, fr=None, use=None):
                ch = {"id": cid, "object": "chat.completion.chunk", "created": 1764000000, "model": model,
                      "choices": [{"index": 0, "delta": delta, "finish_reason": fr}]}
                if use is not None:
                    ch = {"id": cid, "object": "chat.completion.chunk", "created": 1764000000, "model": model,
                          "choices": [], "usage": use}
                self.wfile.write(b"data: " + json.dumps(ch).encode() + b"\n\n")
                self.wfile.flush()

            ev({"role": "assistant", "content": ""})
            if rep.get("reasoning_content"):
                ev({"reasoning_content": rep["reasoning_content"]})
            if rep.get("content"):
                ev({"content": rep["content"]})
            for k, c in enumerate(calls):
                ev({"tool_calls": [{"index": k, "id": c.get("id") or "call_%d" % k, "type": "function",
                                    "function": {"name": c["name"], "arguments": ""}}]})
                ev({"tool_calls": [{"index": k, "function": {"arguments": c["arguments"]}}]})
            ev({}, finish)
            ev(None, use=usage)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.close_connection = True
        else:
            msg = {"role": "assistant", "content": rep.get("content")}
            if rep.get("reasoning_content"):
                msg["reasoning_content"] = rep["reasoning_content"]
            if calls:
                msg["tool_calls"] = [{"id": c.get("id") or "call_%d" % k, "type": "function",
                                      "function": {"name": c["name"], "arguments": c["arguments"]}}
                                     for k, c in enumerate(calls)]
            self._json(200, {"id": cid, "object": "chat.completion", "created": 1764000000, "model": model,
                             "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage})

    do_PUT = do_POST


srv = ThreadingHTTPServer((args.host, args.port), H)
srv.daemon_threads = True
print("stub listening", args.port, flush=True)
srv.serve_forever()
