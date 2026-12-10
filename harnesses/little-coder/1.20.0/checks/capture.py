"""Offline capture of little-coder's Terminal-Bench path: a mock OpenAI endpoint on 127.0.0.1 (scripted, OpenRouter-
style SSE), pi --mode rpc spawned the way benchmarks/rpc_client.py spawns it (re-written here, not imported), every
other socket refused (block.mjs), ShellSession answered with canned text in the adapter's footer format.
    python3 -I capture.py <script.json> <outdir> [--pkg <little-coder package dir>]
"""
import json, os, socket, subprocess, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

script = json.load(open(sys.argv[1])); out = os.path.abspath(sys.argv[2]); os.makedirs(out, exist_ok=True)
PKG = sys.argv[sys.argv.index("--pkg") + 1] if "--pkg" in sys.argv else os.environ["LC_PKG"]
NODE_MODULES = os.path.dirname(PKG)
PI = os.path.join(NODE_MODULES, "@earendil-works", "pi-coding-agent", "dist", "cli.js")
HERE = os.path.dirname(os.path.abspath(__file__))
reqlog = open(os.path.join(out, "requests.jsonl"), "w")
answers = list(script["answers"]); lock = threading.Lock(); n = [0]

def sse(ans, gid):
    def chunk(delta, finish=None, usage=None):
        d = {"id": gid, "object": "chat.completion.chunk", "created": 1796860521, "model": "z-ai/glm-5.3-flash",
             "provider": "Mock", "choices": [{"index": 0, "delta": delta, "finish_reason": finish, "native_finish_reason": finish}]}
        if usage: d["usage"] = usage
        return "data: " + json.dumps(d, separators=(",", ":")) + "\n\n"
    yield ": OPENROUTER PROCESSING\n\n"
    r = ans.get("reasoning", "")
    step = ans.get("chunk", 40)
    for i in range(0, len(r), step):
        piece = r[i:i+step]
        yield chunk({"content": "", "role": "assistant", "reasoning": piece,
                     "reasoning_details": [{"type": "reasoning.text", "text": piece, "format": "unknown", "index": 0}]})
        if ans.get("slow"): time.sleep(0.002)
    c = ans.get("content", "")
    for i in range(0, len(c), step):
        yield chunk({"content": c[i:i+step], "role": "assistant"})
    for k, tc in enumerate(ans.get("tool_calls", [])):
        cid = tc.get("id", f"call_{uuid.uuid4().hex[:24]}")
        yield chunk({"content": None, "role": "assistant", "tool_calls": [{"index": k, "id": cid, "type": "function", "function": {"name": tc["name"], "arguments": ""}}]})
        a = tc.get("raw", json.dumps(tc.get("args", {})))
        for i in range(0, len(a), 12):
            yield chunk({"content": None, "role": "assistant", "tool_calls": [{"index": k, "function": {"arguments": a[i:i+12]}}]})
    fin = ans.get("finish", "tool_calls" if ans.get("tool_calls") else "stop")
    yield chunk({"content": "", "role": "assistant", "reasoning": None}, fin)
    yield chunk({"content": "", "role": "assistant"}, fin, {"prompt_tokens": ans.get("pt", 1000), "completion_tokens": ans.get("ct", 50), "total_tokens": ans.get("pt", 1000) + ans.get("ct", 50),
        "prompt_tokens_details": {"cached_tokens": 0}, "completion_tokens_details": {"reasoning_tokens": 10}})
    yield "data: [DONE]\n\n"

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def handle_any(self):
        ln = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(ln).decode() if ln else ""
        rec = {"t": time.time(), "method": self.command, "path": self.path, "headers": dict(self.headers.items()), "body": body}
        if self.command == "POST" and self.path.endswith("/chat/completions"):
            with lock:
                i = n[0]; n[0] += 1
                ans = answers[i] if i < len(answers) else {"content": "done"}
            rec["answer_index"] = i
            self.send_response(200); self.send_header("content-type", "text/event-stream"); self.send_header("transfer-encoding", "chunked"); self.end_headers()
            sent = []
            try:
                for piece in sse(ans, f"gen-mock-{i}"):
                    b = piece.encode(); self.wfile.write(b"%x\r\n" % len(b) + b + b"\r\n"); self.wfile.flush(); sent.append(piece)
                self.wfile.write(b"0\r\n\r\n"); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                rec["client_disconnected"] = len(sent)
            rec["resp"] = "".join(sent)
        else:
            b = b'{"error":"not found"}'
            self.send_response(404); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
        reqlog.write(json.dumps(rec) + "\n"); reqlog.flush()
    do_GET = do_POST = do_HEAD = handle_any

srv = ThreadingHTTPServer(("127.0.0.1", 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

home = os.path.join(out, "home"); os.makedirs(home, exist_ok=True)
cwd = script.get("cwd") or os.path.join(out, "cwd"); os.makedirs(cwd, exist_ok=True)
models = {"providers": {"llamacpp": {"api": "openai-completions", "baseUrl": f"http://127.0.0.1:{port}/r/trial/v1", "apiKey": "$LLAMACPP_API_KEY",
          "models": [script.get("model_entry", {"id": "z-ai/glm-5.3-flash", "reasoning": True})]}}}
mf = os.path.join(out, "models.json"); json.dump(models, open(mf, "w"))
env = {"PATH": os.environ["PATH"], "HOME": home, "MOCK_PORT": str(port), "NODE_OPTIONS": f"--import {HERE}/block.mjs",
       "LLAMACPP_API_KEY": "sk-test-key", "OLLAMA_API_KEY": "noop", "LITTLE_CODER_MODELS_FILE": mf,
       "LITTLE_CODER_BENCHMARK": "terminal_bench", "LITTLE_CODER_ALLOWED_TOOLS": "ShellSession,ShellSessionCwd,ShellSessionReset",
       "LITTLE_CODER_SESSION_ID": "hb-0123456789", "LITTLE_CODER_TB_MODE": "1", "LITTLE_CODER_MAX_TURNS": str(script.get("max_turns", 40)),
       "TZ": "UTC", "LITTLE_CODER_PERMISSION_MODE": "accept-all"}
env.update(script.get("env", {}))
cmd = ["node", PI, "--mode", "rpc", "--no-session", "--model", script.get("model", "llamacpp/z-ai/glm-5.3-flash")]
ext = os.path.join(PKG, ".pi", "extensions")
for d in sorted(os.listdir(ext)):
    if os.path.exists(os.path.join(ext, d, "index.ts")): cmd += ["-e", os.path.join(ext, d, "index.ts")]
cmd += ["--tools", "ShellSession,ShellSessionCwd,ShellSessionReset", "--no-context-files", "--system-prompt", os.path.join(PKG, "AGENTS.md")]
cmd += script.get("extra_args", [])
p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(os.path.join(out, "stderr.txt"), "w"), cwd=cwd, env=env, text=True, bufsize=1)
events = open(os.path.join(out, "events.jsonl"), "w")
shell = list(script.get("shell", [])); si = [0]
def send(o): p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
done = threading.Event()
def reader():
    for line in p.stdout:
        line = line.strip()
        if not line: continue
        try: m = json.loads(line)
        except Exception: events.write(json.dumps({"raw": line}) + "\n"); continue
        events.write(json.dumps(m) + "\n"); events.flush()
        if m.get("type") == "extension_ui_request":
            meth = m.get("method")
            if meth == "input":
                title = m.get("title", "")
                if title.startswith("__LC_TB_SHELL__:"):
                    pl = json.loads(title[len("__LC_TB_SHELL__:"):])
                    if pl.get("op") == "reset": v = "shell reset (cwd → /app)"
                    else:
                        v = shell[si[0]] if si[0] < len(shell) else "[exit=0 cwd=/app timed_out=false backend=harbor-env]"; si[0] += 1
                    send({"type": "extension_ui_response", "id": m["id"], "value": v})
                else: send({"type": "extension_ui_response", "id": m["id"], "value": ""})
            elif meth == "confirm": send({"type": "extension_ui_response", "id": m["id"], "confirmed": True})
            elif meth == "select": o = m.get("options", []); send({"type": "extension_ui_response", "id": m["id"], "value": o[0] if o else ""})
            elif meth == "editor": send({"type": "extension_ui_response", "id": m["id"], "value": m.get("prefill", "") or ""})
        if m.get("type") == "agent_end": done.set()
threading.Thread(target=reader, daemon=True).start()
time.sleep(script.get("startup_wait", 3))
for k, prompt in enumerate(script["prompts"]):
    done.clear()
    send({"id": f"p{k}", "type": "prompt", "message": prompt})
    done.wait(script.get("timeout", 120))
time.sleep(1)
p.stdin.close()
try: p.wait(10)
except subprocess.TimeoutExpired: p.kill()
print("requests:", n[0], "exit:", p.returncode)
