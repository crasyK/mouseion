"""Write omp-versions artifacts from the offline captures. Usage: omp-render.py RUNS_DIR OUT_DIR
Host values become placeholders: the scenario's app dir → ${CWD}, the date → ${DATE}, the kernel release → ${OS_RELEASE}."""
import json, sys, re, platform
R, D = sys.argv[1], sys.argv[2]
REL = platform.release()
def ph(s):
    s = re.sub(r"/[^'\"\s]*?/runs/(r1|r2|s[0-9])/app", "${CWD}", s)
    return re.sub(r"20\d\d-\d\d-\d\d", "${DATE}", s).replace(REL, "${OS_RELEASE}")
def reqs(label):
    return [json.loads(l) for l in open(f"{R}/{label}/requests.jsonl")]
s1, s2, s3, s4, s5 = (reqs(x) for x in ("s1", "s2", "s3", "s4", "s5"))
b1 = json.loads(s1[0]["body_text"])
open(f"{D}/system-prompt-19.2.1.txt", "w").write(ph(b1["messages"][0]["content"]) + "\n")
with open(f"{D}/tools-19.2.1.json", "w") as f:
    json.dump(b1["tools"], f, indent=2, ensure_ascii=False); f.write("\n")
fm = b1["messages"][1]["content"]
open(f"{D}/first-messages-19.2.1.txt", "w").write(
    "# The first user message: one message, two text parts (JSON below, then each part's text)\n\n"
    + ph(json.dumps(b1["messages"][1], ensure_ascii=False)) + "\n\n## part 1\n" + ph(fm[0]["text"])
    + "\n\n## part 2 (the task as given)\n" + fm[1]["text"] + "\n")
def strip(b):
    b = json.loads(ph(json.dumps(b, ensure_ascii=False)))
    if b.get("messages") and b["messages"][0]["role"] == "system" and b["messages"][0]["content"].startswith("You are omp"):
        b["messages"][0]["content"] = "<system-prompt-19.2.1.txt>"
    if isinstance(b.get("tools"), list) and len(b["tools"]) == 11: b["tools"] = "<tools-19.2.1.json: 11 tools>"
    return b
def body(r): return json.loads(r["body_text"])
def sid(r): return dict(r["headers"]).get("x-session-id")
def note(rs):
    m = sid(rs[0]); return [[r["seq"], r.get("note"), "main" if sid(r) == m else ("main:side:<16 hex>" if sid(r).startswith(m + ":side:") else "other (title session)")] for r in rs]
ex = {
  "_note": "Captured offline from the release binary omp-linux-x64 19.2.1 (sha256 e8b937f9…ca94feca) under netjail with a scripted stub (drivers/); host values as ${…}; the main system prompt and the 11 tools elided where unchanged (see the files). Key order as sent; the wire is compact JSON (no spaces).",
  "headers_s1_1": [[k, ("Bearer <key>" if k == "Authorization" else ("<uuidv7 session id>" if k == "x-session-id" else ("<host:port>" if k == "Host" else v)))] for k, v in s1[0]["headers"]],
  "first_request_s1_1": strip(body(s1[0])),
  "third_request_s1_3": strip(body(s1[2])),
  "quirks_request_s2_7": strip(body(s2[6])),
  "title_side_call_s2_3": json.loads(ph(s2[2]["body_text"])),
  "title_card_side_call_s2_6": json.loads(ph(s2[5]["body_text"])),
  "session_ids_s2": note(s2),
  "handoff_compaction_request_s3_2": strip(body(s3[1])),
  "after_handoff_s3_3": strip(body(s3[2])),
  "retry_injections_s4_3": strip(body(s4[2])),
  "speculative_handoffs_s5": note(s5),
}
for m in ex["quirks_request_s2_7"]["messages"]:
    if m.get("tool_call_id") == "call_q6": m["content"] = m["content"][:40] + "…(13,893 chars, untruncated)…" + m["content"][-20:]
with open(f"{D}/example-request-19.2.1.json", "w") as f:
    json.dump(ex, f, indent=2, ensure_ascii=False); f.write("\n")
print("system", len(b1["messages"][0]["content"]), "tools bytes compact", len(json.dumps(b1["tools"], separators=(",", ":"), ensure_ascii=False)), "first body", s1[0]["body_len"])
