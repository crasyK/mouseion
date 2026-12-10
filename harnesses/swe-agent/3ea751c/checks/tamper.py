#!/usr/bin/env python3
"""Recordings made from the captured ones, for the static check's negative and edge cases:

    python3 -I tamper.py <capture dir>

- onebyte/: s01-basic with one byte changed in request 4 (the model's argument text `30.0` → `31.0` of call aa03 as
  sent back): both verdicts must fail there;
- synthetic-abandoned/: s02-reask with request 3 abandoned by the client first (`client_disconnected`, as the recorder
  writes a request it never answered) and then sent again: replays identical, the re-send counted;
- synthetic-extra/: s01-basic with its last request recorded twice more after the submission: the replay must report
  the request it never made.
"""
import json
import sys
from pathlib import Path

CAP = Path(sys.argv[1])


def lines(name):
    return [json.loads(x) for x in (CAP / name / "recording.jsonl").read_text().split("\n") if x.strip()]


def write(name, ls):
    (CAP / name).mkdir(exist_ok=True)
    (CAP / name / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ls))


ls = lines("s01-basic")
e = ls[3]
t = e["req_text"]
j = t.index("30.0 1E-5")
e["req_text"] = t[:j] + "31" + t[j + 2:]
write("onebyte", ls)

ls = lines("s02-reask")
gone = dict(ls[2], status=None, resp_text="", client_disconnected=True)
gone.pop("status")
write("synthetic-abandoned", ls[:2] + [gone] + ls[2:])

ls = lines("s01-basic")
write("synthetic-extra", ls + [dict(ls[-1], seq=len(ls) + 1)])
print("ok")
