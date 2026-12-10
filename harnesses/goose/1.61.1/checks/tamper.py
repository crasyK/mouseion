#!/usr/bin/env python3
"""Make the static check's altered recordings from capture.py's recordings (scratch dir as for static_check.sh).

    python3 -I tamper.py <scratch dir>

- `onebyte/`: s2-parallel with one byte changed in Goose's second chat request (the argument text of an earlier call:
  `echo hi` → `echo hj`); the replay must fail at that request and member.
- `synthetic-extra/`: s1-basic plus a `GET /v1/models` after the last reply; Goose sends one only at start, so the
  replay must report it (wire not identical).
- `synthetic-noprobe/`: s1-basic without its `GET /v1/models` probe; the replay must report the missing probe.
- `synthetic-unanswered/`: s2-parallel with its last request as the proxy writes one whose client hung up before
  anything came back (`status: null`, `client_disconnected`, as when Harbor's timeout kills Goose); must pass "as far
  as recorded".
"""
import json
import sys
from pathlib import Path

S = Path(sys.argv[1])


def lines(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().split("\n") if l.strip()]


def put(name: str, entries: list[dict]) -> None:
    (S / name).mkdir(exist_ok=True)
    (S / name / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


e = lines(S / "s2-parallel" / "recording.jsonl")
posts = [x for x in e if x.get("url_path") == "/v1/chat/completions"]
t = posts[1]["req_text"]
old = "echo hi && ls"
assert t.count(old) == 1, "the argument text to change is not in the second chat request"
posts[1]["req_text"] = t.replace(old, "echo hj && ls")
put("onebyte", e)

e = lines(S / "s1-basic" / "recording.jsonl")
extra = {"seq": len(e) + 1, "ts": e[-1]["ts"] + 0.5, "method": "GET", "path": "/models", "url_path": "/v1/models",
         "req_headers": {"accept": "*/*"}, "req_text": "", "status": 200, "resp_headers": {}, "resp_text": "{}",
         "ttfb_s": 0.0, "latency_s": 0.0}
put("synthetic-extra", e + [extra])

e = lines(S / "s1-basic" / "recording.jsonl")
put("synthetic-noprobe", [x for x in e if x.get("method") != "GET"])

e = lines(S / "s2-parallel" / "recording.jsonl")
e[-1].update({"status": None, "resp_headers": None, "resp_text": "", "client_disconnected": True})
put("synthetic-unanswered", e)
print("onebyte, synthetic-extra, synthetic-noprobe, synthetic-unanswered written")
