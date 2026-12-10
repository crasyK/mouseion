"""The rebuild's stream reader (`wire.parse_stream`) against Hermes's own, answer by answer.

    .venv/bin/python harnesses/hermes/0.22.6/checks/stream_check.py <hermes-stream.jsonl> <recordings dir>
    .venv/bin/python harnesses/hermes/0.22.6/checks/stream_check.py --list <recordings dir>   # Hermes's recordings

Only Hermes's own recordings count: those its runs' manifests name (`runs/*/manifest.json`, entry `hermes/…`); the
shared recordings folder holds every entry's, and answers from other recordings in <hermes-stream.jsonl> are
skipped (counted). `--list` prints the paths of Hermes's recordings, the input for `hermes_stream.py`.

<hermes-stream.jsonl> is what `hermes_stream.py` wrote (Hermes's `_call_chat_completions` on every recorded
streamed answer). For each answer, the recorded stream is read again with `wire.parse_stream` and compared on
text, reasoning, finish_reason and tool calls (id, name, arguments). Two things Hermes's reader does that the
rebuild doesn't are listed apart, not as differences: `_assemble_tool_calls` repairs arguments that aren't JSON when
the stream finished (`args_repaired`; NOTES.md, gap 3), and `_finish_chat_stream` marks an answer cut off
(finish_reason `length`) when a call's arguments can't be repaired or the stream ended without a finish_reason,
which sends it down Hermes's truncation path (gap 10). Exit 0 when nothing else differs.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import wire  # noqa: E402

MOUSEION = Path(__file__).resolve().parents[4]


def hermes_recordings(recordings: str) -> list[Path]:
    """The recordings Hermes's runs' manifests name, as files in the recordings folder."""
    names = []
    for m in sorted((MOUSEION / "runs").glob("*/manifest.json")):
        d = json.loads(m.read_text("utf-8"))
        if str(d.get("entry", "")).startswith("hermes/"):
            names += [r["recording"] for r in d["recordings"] if r["recording"] not in names]
    return [Path(recordings) / f"{n}.jsonl" for n in names]


def main(hermes_out: str, recordings: str) -> int:
    answers = {}
    for path in hermes_recordings(recordings):
        for raw in path.read_text("utf-8").split("\n"):
            if raw.strip():
                e = json.loads(raw)
                answers[(path.name, e.get("seq"))] = e
    n = differ = repaired = cut_off = skipped = 0
    without_id: dict[str, int] = {}
    for raw in Path(hermes_out).read_text("utf-8").split("\n"):
        if not raw.strip():
            continue
        h = json.loads(raw)
        if (h["recording"], h["seq"]) not in answers:
            skipped += 1
            continue
        n += 1
        where = f"{h['recording']} seq {h['seq']}"
        if "error" in h:
            print(f"{where}: Hermes's reader raised {h['error']}")
            differ += 1
            continue
        a = wire.parse_stream(answers[(h["recording"], h["seq"])]["resp_text"])
        mine = {"content": a.text or None, "reasoning": a.reasoning or None, "finish_reason": a.finish_reason or "stop",
                "tool_calls": [{"id": c["id"], "name": c["name"], "arguments": c["arguments"]} for c in a.tool_calls]}
        theirs = {k: h[k] for k in ("content", "reasoning", "finish_reason")}
        theirs["tool_calls"] = [{k: c[k] for k in ("id", "name", "arguments")} for c in h["tool_calls"]]
        if any(c["args_repaired"] for c in h["tool_calls"]):
            repaired += 1
            print(f"{where}: Hermes repaired a call's arguments while reading the stream (not rebuilt)")
            continue
        lost = sum(1 for c in h["tool_calls"] if not c["id"])
        if lost:
            without_id[h["recording"]] = without_id.get(h["recording"], 0) + lost
        if theirs["finish_reason"] == "length" != mine["finish_reason"] and \
                {k: v for k, v in mine.items() if k != "finish_reason"} == {k: v for k, v in theirs.items() if k != "finish_reason"}:
            cut_off += 1
            print(f"{where}: Hermes's reader marked it cut off (length) where the stream said "
                  f"{mine['finish_reason']!r}: unrepairable arguments or no finish_reason (not rebuilt)")
            continue
        if mine != theirs:
            differ += 1
            keys = [k for k in theirs if mine[k] != theirs[k]]
            print(f"{where}: differs in {', '.join(keys)}")
            for k in keys:
                print(f"  rebuild {json.dumps(mine[k], ensure_ascii=False)[:300]}")
                print(f"  Hermes  {json.dumps(theirs[k], ensure_ascii=False)[:300]}")
    print(f"{n} streamed answers in {len({k[0] for k in answers})} Hermes recordings ({skipped} from other "
          f"recordings skipped)")
    print(f"{n} streamed answers: {n - differ - repaired - cut_off} read alike, {differ} differ; apart: {repaired} "
          f"with arguments Hermes repaired, {cut_off} Hermes marked cut off")
    print(f"calls without an id (Hermes's reader never fed their opening delta): {sum(without_id.values())} in "
          f"{len(without_id)} recording(s): " + ", ".join(f"{k} {v}" for k, v in sorted(without_id.items())))
    return 1 if differ else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--list"]:
        print("\n".join(str(p) for p in hermes_recordings(sys.argv[2])))
        sys.exit(0)
    sys.exit(main(*sys.argv[1:3]))
