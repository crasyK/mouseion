"""A capture (requests.jsonl of capture.py) as a recording in the proxy's format."""
import json, sys
src, dst = sys.argv[1], sys.argv[2]
out = open(dst, "w")
for seq, line in enumerate(open(src), 1):
    r = json.loads(line)
    p = r["path"].split("/r/trial", 1)[-1]
    rec = {"seq": seq, "method": r["method"], "path": p[3:] if p.startswith("/v1") else p, "url_path": p,
           "req_text": r["body"], "status": 200 if r["method"] == "POST" else 404, "resp_text": r.get("resp", '{"error":"not found"}')}
    if r.get("client_disconnected") is not None: rec["client_disconnected"] = True
    out.write(json.dumps(rec) + "\n")
