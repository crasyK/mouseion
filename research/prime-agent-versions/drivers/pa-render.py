"""Write prime-agent-versions artifacts from the offline captures. Usage: pa-render.py RUNS_DIR INSTALL_DIR OUT_DIR
Host values become placeholders: the run's app dir → ${CWD}, its home → ${HOME}, the install dir → ${INSTALL_DIR},
the date → ${DATE}, session ids (UUIDv7) → ${SESSION_ID}, per-request ids → ${REQUEST_ID}."""
import json, sys, re
R, X, D = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3]
def ph(s, lab):
    s = s.replace(f"{R}/{lab}/app", "${CWD}").replace(f"{R}/{lab}/home", "${HOME}").replace(X, "${INSTALL_DIR}")
    s = re.sub(r"01a2[0-9a-f]{4}-[0-9a-f]{4}-7[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}", "${SESSION_ID}", s)
    return re.sub(r"20\d\d-\d\d-\d\d", "${DATE}", s)
def reqs(lab): return [json.loads(l) for l in open(f"{R}/{lab}/requests.jsonl")]
def body(r, lab): return json.loads(ph(r["body_text"], lab))
s1, s2, s5 = reqs("s1"), reqs("s2"), reqs("s5")
b1 = body(s1[0], "s1")
open(f"{D}/system-prompt-0.10.5.txt", "w").write(b1["messages"][0]["content"] + "\n")
with open(f"{D}/tools-0.10.5.json", "w") as f: json.dump(b1["tools"], f, indent=2, ensure_ascii=False); f.write("\n")
with open(f"{D}/first-messages-0.10.5.txt", "w") as f:
    f.write("# The two user messages before the first reply (JSON), then each text\n\n")
    for m in b1["messages"][1:]: f.write(json.dumps(m, ensure_ascii=False) + "\n")
    for i, m in enumerate(b1["messages"][1:], 1): f.write(f"\n## user message {i}\n" + m["content"][0]["text"] + "\n")
SYS = b1["messages"][0]["content"]
def strip(b):
    if b["messages"][0]["content"] == SYS: b["messages"][0]["content"] = "<system-prompt-0.10.5.txt>"
    if b.get("tools") == b1["tools"]: b["tools"] = "<tools-0.10.5.json>"
    for m in b["messages"]:
        if m["role"] == "user" and isinstance(m["content"], list) and m["content"][0]["text"].startswith("[harness-digest]"):
            m["content"][0]["text"] = "<first-messages-0.10.5.txt, user message 1>"
        if m["role"] == "tool" and len(m["content"]) > 400: m["content"] = m["content"][:60] + f"…({len(m['content'])} chars)…" + m["content"][-30:]
    return b
def hdr(r): return [[k, {"authorization": "Bearer <key>", "idempotency-key": "<32 hex, new per request>", "x-acp-model-request-id": "<same as idempotency-key>", "x-pi-session-id": "<session id, UUIDv7>", "host": "<host:port>"}.get(k, v)] for k, v in r["headers"]]
def sumuser(b):
    for m in b["messages"]:
        if m["role"] == "user" and isinstance(m["content"], str) and "<conversation>" in m["content"]:
            m["content"] = re.sub(r"(<conversation>\n)(.*?)(\n</conversation>)", lambda g: g.group(1) + g.group(2)[:400] + "…" + g.group(3), m["content"], flags=re.S)
    return b
ex = {
  "_note": "Captured offline from the release binary prime-agent 0.10.5 (linux-x64, executable sha256 610d957b…2464da3) under netjail with a scripted stub and a kernel bootstrapped from a local uv cache (drivers/); host values as ${…}; system prompt, tools and the harness digest elided where unchanged. Key order as sent; compact JSON on the wire.",
  "headers_s1_1": hdr(s1[0]),
  "first_request_s1_1": strip(body(s1[0], "s1")),
  "fourth_request_s1_4": strip(body(s1[3], "s1")),
  "quirks_request_s2_3": strip(body(s2[2], "s2")),
  "post_run_compaction_summary_s5_8": sumuser(body(s5[7], "s5")),
  "post_run_refine_review_s5_9": sumuser(body(s5[8], "s5")),
  "headers_s5_9": hdr(s5[8]),
}
with open(f"{D}/example-request-0.10.5.json", "w") as f: json.dump(ex, f, indent=2, ensure_ascii=False); f.write("\n")
print("system chars", len(SYS), "tools bytes", len(json.dumps(b1["tools"], separators=(",", ":"))), "first body", s1[0]["body_len"])
