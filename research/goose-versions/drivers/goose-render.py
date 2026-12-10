"""Write goose-versions artifacts from the offline captures. Usage: goose-render.py RUNS_DIR OUT_DIR
Host values: app dir → ${CWD}, current time → ${TIME} (minute precision), spill dir → ${TMPDIR_SPILL}."""
import json, sys, re
R, D = sys.argv[1], sys.argv[2]
def ph(s, lab):
    s = s.replace(f"{R}/{lab}/app", "${CWD}").replace(f"{R}/{lab}/home", "${HOME}")
    s = re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d:00 \+00:00", "${TIME}", s)
    return re.sub(r"/tmp/\.tmp[A-Za-z0-9]{6}", "${TMPDIR_SPILL}", s)
def reqs(lab): return [json.loads(l) for l in open(f"{R}/{lab}/requests.jsonl")]
def body(r, lab): return json.loads(ph(r["body_text"], lab))
s1, s2 = reqs("s1"), reqs("s2")
b1 = body(s1[1], "s1")
open(f"{D}/system-prompt-1.61.1.txt", "w").write(b1["messages"][0]["content"] + "\n")
with open(f"{D}/tools-1.61.1.json", "w") as f: json.dump(b1["tools"], f, indent=2, ensure_ascii=False); f.write("\n")
with open(f"{D}/first-messages-1.61.1.txt", "w") as f:
    f.write("# The first user message (JSON), then its text: the recipe's prompt + a <turn-context> block\n\n")
    f.write(json.dumps(b1["messages"][1], ensure_ascii=False) + "\n\n" + b1["messages"][1]["content"] + "\n")
SYS, TOOLS = b1["messages"][0]["content"], b1["tools"]
def strip(b):
    if b["messages"][0]["content"] == SYS: b["messages"][0]["content"] = "<system-prompt-1.61.1.txt>"
    if b.get("tools") == TOOLS: b["tools"] = "<tools-1.61.1.json: 8 tools>"
    for m in b["messages"]:
        if m["role"] == "tool" and len(m["content"]) > 600: m["content"] = m["content"][:60] + f"…({len(m['content'])} chars)…" + m["content"][-420:]
        if m["role"] == "user" and len(m.get("content") or "") > 1500: m["content"] = m["content"][:700] + "…" + m["content"][-300:]
    return b
def hdr(r): return [[k, {"authorization": "Bearer <key>", "host": "<host:port>"}.get(k, v)] for k, v in r["headers"]]
ex = {
  "_note": "Captured offline from the release binary goose 1.61.1 (x86_64-unknown-linux-gnu, archive sha256 f578c764…c4264b) under netjail with a scripted stub, started as Harbor's adapter starts it (config.yaml, recipe, env) but with OPENAI_HOST without /v1; host values as ${…}; system prompt and tools elided where unchanged. Key order as sent; compact JSON on the wire.",
  "probe_s1_1": {"request_line": s1[0]["request_line"], "headers": hdr(s1[0])},
  "headers_s1_2": hdr(s1[1]),
  "first_request_s1_2": strip(body(s1[1], "s1")),
  "last_request_s1_5": strip(body(s1[4], "s1")),
  "compaction_request_s2_2": strip(body(s2[1], "s2")),
  "after_compaction_s2_3": strip(body(s2[2], "s2")),
}
with open(f"{D}/example-request-1.61.1.json", "w") as f: json.dump(ex, f, indent=2, ensure_ascii=False); f.write("\n")
print("system chars", len(SYS), "tools bytes", len(json.dumps(TOOLS, separators=(",", ":"), ensure_ascii=False)), "first body", s1[1]["body_len"])
