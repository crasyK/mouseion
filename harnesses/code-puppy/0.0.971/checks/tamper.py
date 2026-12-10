"""Derived recordings for the static check, from the scenario captures in <scratch>:

    python3 -I checks/tamper.py <scratch cap dir>

- onebyte/: s02-tools with one byte of request 3's argument text changed (`echo hello; seq 1 3` → `echo hellp; seq
  1 3` in the call Code Puppy sent back): both verdicts must fail there;
- cut/: s02-tools without its last request: the replay may only say "as far as recorded";
- synthetic-abandoned/: s01-text with an abandoned attempt (no status, `client_disconnected`) before its request:
  Code Puppy's SDK retries a dropped connection with the same body, so the replay must stay identical;
- synthetic-extra/: s04-empty with one more chat request after the last: it must be reported as not replayed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

S = Path(sys.argv[1])


def read(name: str) -> list[dict]:
    return [json.loads(x) for x in (S / name / "recording.jsonl").read_text().split("\n") if x.strip()]


def write(name: str, lines: list[dict]) -> None:
    (S / name).mkdir(exist_ok=True)
    (S / name / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lines))


lines = read("s02-tools")
old = "echo hello; seq 1 3\\\",\\\"cwd"
assert lines[2]["req_text"].count(old) == 1, "the argument text to change is not in request 3"
lines[2]["req_text"] = lines[2]["req_text"].replace(old, old.replace("hello", "hellp"))
write("onebyte", lines)
write("cut", read("s02-tools")[:-1])
lines = read("s01-text")
ab = dict(lines[0])
for k in ("status", "resp_text", "resp_headers", "ttfb_s", "latency_s"):
    ab.pop(k, None)
ab["client_disconnected"] = True
ab["error"] = "client disconnected (synthetic)"
second = dict(lines[0], seq=lines[0]["seq"] + 1)
write("synthetic-abandoned", [ab, second])
lines = read("s04-empty")
write("synthetic-extra", lines + [dict(lines[-1], seq=lines[-1]["seq"] + 1)])
print("wrote onebyte, cut, synthetic-abandoned, synthetic-extra")
