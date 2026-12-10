#!/usr/bin/env python3
"""The one-byte change and the synthetic recordings of the MiMo Code 0.1.17 static check.

    python3 -I tamper.py <scratch dir>

From the recordings capture.py made of MiMo's own binary (`<scratch>/<scenario>/recording.jsonl`), in the
recorder's format:
- onebyte/: s1-basic with one byte of an earlier call's argument text changed in main request 2 (`wc -l` → `wc -L`):
  the replay must report exactly that difference;
- synthetic-cut/: s1-basic cut where Harbor's agent timeout would kill MiMo: main request 3 abandoned (client gone,
  no answer, as the recorder writes it on a hang-up), nothing after: TOKEN-IDENTICAL AS FAR AS RECORDED;
- synthetic-extra/: s1-basic plus a keyless probe the copy never sends (`GET /v1/models`, answered 404 by the proxy):
  the tokens stay identical and the wire verdict names the extra request;
- synthetic-writer-gap/: s5-checkpoint without the writer's second request: the copy's second writer request then
  meets MiMo's third and differs (the writer's requests are compared like the main ones). A writer cut at its end
  can't be told from one the validator let go: the nudges come from the recording (NOTES.md gap 12).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def lines(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().split("\n") if l.strip()]


def write(scratch: Path, name: str, entries: list[dict]) -> None:
    d = scratch / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


def main() -> int:
    s = Path(sys.argv[1])
    base = lines(s / "s1-basic" / "recording.jsonl")
    assert len(base) == 5 and "Generate only a title" in base[0]["req_text"]
    e = base[2]
    old = 'wc -l notes.txt'
    assert e["req_text"].count(old) == 1, "main request 2 should carry the first call's command once"
    tampered = [dict(x) for x in base]
    tampered[2] = dict(e, req_text=e["req_text"].replace(old, "wc -L notes.txt"))
    write(s, "onebyte", tampered)
    cut = [dict(x) for x in base[:4]]
    cut[3].update(status=None, resp_text="", resp_headers=None, ttfb_s=None, client_disconnected=True)
    write(s, "synthetic-cut", cut)
    probe = {"seq": 6, "ts": base[-1]["ts"] + 0.5, "method": "GET", "path": "/models", "url_path": "/v1/models",
             "req_headers": {"User-Agent": "probe"}, "req_text": "", "status": 404, "resp_headers": {},
             "resp_text": "", "answered_by": "proxy", "keyless": True}
    write(s, "synthetic-extra", base + [probe])
    ck = lines(s / "s5-checkpoint" / "recording.jsonl")
    writer = [i for i, x in enumerate(ck) if "checkpoint-writer mode" in x["req_text"]]
    assert len(writer) == 6
    write(s, "synthetic-writer-gap", [x for i, x in enumerate(ck) if i != writer[1]])
    print("onebyte, synthetic-cut, synthetic-extra, synthetic-writer-gap written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
