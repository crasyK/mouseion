"""Write research/cline-versions/ artifacts from the offline captures (runs/c1, c2: the 3.0.75 binary; cw1, cw2: the
@cline/llms 0.2.1 gateway driver). Scratch paths become Harbor's /app; the date becomes ${DATE} in placeholder files."""
import json, pathlib
S = pathlib.Path("/tmp/claude-1000/-home-mark-research/2afae0b1-d0ce-466e-bd43-ec4677d169a0/scratchpad")
OUT = pathlib.Path(__file__).resolve().parents[1]
def req(label): return json.loads(open(S / "runs" / label / "requests.jsonl").readline())
def sub(text, label, ph):
    text = text.replace(str(S / "runs" / label / "app"), "${CWD}" if ph else "/app")
    text = text.replace(str(S / "runs" / "c1" / "app"), "${CWD}" if ph else "/app")
    if ph: text = text.replace("Date: 11/26/2026", "Date: ${DATE}")
    return text
b1 = json.loads(sub(req("c1")["body_text"], "c1", True))
(OUT / "system-prompt-3.0.75.txt").write_text(b1["messages"][0]["content"])
b2 = json.loads(sub(req("c2")["body_text"], "c2", True))
(OUT / "system-prompt-3.0.75-agents-md.txt").write_text(b2["messages"][0]["content"])
(OUT / "tools-3.0.75.json").write_text(json.dumps(b1["tools"], indent=2, ensure_ascii=False) + "\n")
def entry(label, note):
    r = req(label); raw = sub(r["body_text"], label, False)
    return {"note": note, "request_line": r["request_line"].replace("/r/TRIAL/v1", "/r/<trial>/v1"),
            "headers": [[k, "<redacted>" if k.lower() == "authorization" else v] for k, v in r["headers"]],
            "body_bytes_as_captured": r["body_len"], "body_bytes_with_harbor_paths": len(raw.encode()), "body": json.loads(raw)}
ex = {"what": "Cline CLI 3.0.75 requests to an openai-compatible provider, task regex-log, effort high (--thinking high), --yolo --json; "
              "paths rewritten to /app; sent compact (JSON.stringify), shown pretty here",
      "first_request": entry("c1", "first request, produced by the shipped linux-x64 binary (empty /app)"),
      "first_request_agents_md": entry("c2", "the same with /app a git repo holding AGENTS.md ('Use tabs.'), README.md, src/main.py"),
      "first_request_gateway_driver": entry("cw1", "the first request rebuilt by drivers/cline-wire.mjs through @cline/llms 0.2.1's own gateway: byte-identical to first_request"),
      "history_request": entry("cw2", "a later request from a synthetic history through the same gateway: assistant turn with reasoning, text and two tool calls; two tool results (one an error inside the JSON); a text-only assistant turn; the completion reminder")}
(OUT / "example-request-3.0.75.json").write_text(json.dumps(ex, indent=1, ensure_ascii=False) + "\n")
print(ex["first_request"]["body_bytes_with_harbor_paths"], ex["history_request"]["body_bytes_with_harbor_paths"])
