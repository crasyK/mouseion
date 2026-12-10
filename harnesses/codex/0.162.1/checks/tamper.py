#!/usr/bin/env python3
"""Make the static check's altered recordings from capture.py's recordings (scratch dir as for static_check.sh).

    python3 -I tamper.py <scratch dir>

- `onebyte/recording.jsonl`: s2-parallel with one byte changed in Codex's second request (an argument text of an
  earlier call: `ls -a` → `ls -b`); the replay must fail at that request and member.
- `synthetic-cut/recording.jsonl`: s7-cut with its first entry as the proxy writes a call whose client hung up
  (`client_disconnected`, `error`; Codex's stream idle timeout); the replay must pass.
- `synthetic-extra/recording.jsonl`: s1-basic plus a keyless `GET /v1/models` the proxy answered itself; Codex never
  sends one, so the replay must report it (wire not identical).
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
t = e[1]["req_text"]
old = '"arguments":"{\\"cmd\\":\\"ls -a\\"}"'
assert t.count(old) == 1, "the argument text to change is not in request 2"
e[1]["req_text"] = t.replace(old, old.replace("ls -a", "ls -b"))
put("onebyte", e)

e = lines(S / "s7-cut" / "recording.jsonl")
e[0]["client_disconnected"] = True
e[0]["error"] = "client hung up before the answer ended"
put("synthetic-cut", e)

e = lines(S / "s1-basic" / "recording.jsonl")
extra = {"seq": len(e) + 1, "ts": e[-1]["ts"] + 0.5, "method": "GET", "path": "/models", "url_path": "/v1/models",
         "req_headers": {"user-agent": "codex_exec/0.162.1"}, "req_text": "", "status": 401, "resp_headers": {},
         "resp_text": '{"error":"missing key"}', "answered_by": "proxy", "auth": "missing", "ttfb_s": 0.0, "latency_s": 0.0}
put("synthetic-extra", e + [extra])
print("onebyte, synthetic-cut, synthetic-extra written")
