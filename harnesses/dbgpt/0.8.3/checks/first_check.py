#!/usr/bin/env python3
"""The DB-GPT rebuild's static check, without a model and without DB-GPT:

1. harness.yaml is what checks/build_yaml.py writes from the smoke (`prompt` and `tools` are DB-GPT's as sent);
2. the smoke replays TOKEN- and WIRE-IDENTICAL;
3. mutations are caught: one byte changed in a recorded chat request (the artifact id in an observation), one in an
   embedding request, and a world-log row changed (a query's cell value).

    first_check.py [<recording.jsonl>]      (default: recordings/openrouter/smoke__pVKro6z.jsonl)

The ports against DB-GPT's own code (the ReAct text parser, terminate's output, the column split) are checked by
checks/port_check.py in DB-GPT's environment.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parents[2]
PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
SMOKE = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / "recordings" / "openrouter" / "smoke__pVKro6z.jsonl"


def replay(rec: Path, world: Path) -> tuple[int, str]:
    r = subprocess.run([PY, str(HERE / "run.py"), "replay", str(rec), "--world", str(world)], capture_output=True,
                       text=True, check=False)
    return r.returncode, r.stdout + r.stderr


def main(argv: list[str]) -> int:
    rec = Path(argv[0]) if argv else SMOKE
    world = Path(str(rec.with_suffix("")) + ".world.jsonl")
    ok = True

    r = subprocess.run([PY, str(HERE / "checks" / "build_yaml.py"), str(rec), str(world), "--check"],
                       capture_output=True, text=True, check=False)
    print(f"1. {r.stdout.strip() or r.stderr.strip()}")
    ok &= r.returncode == 0

    code, out = replay(rec, world)
    good = code == 0 and "\nTOKEN-IDENTICAL (" in out and "\nWIRE-IDENTICAL (" in out
    print(f"2. smoke replay: {'OK' if good else 'FAILED'}: "
          + " / ".join(x for x in out.splitlines() if x.startswith(("TOKEN", "WIRE", "NOT"))))
    ok &= good

    lines = [json.loads(x) for x in rec.read_text("utf-8").splitlines() if x.strip()]
    chats = [e for e in lines if e["url_path"].endswith("/chat/completions")]
    embeds = [e for e in lines if e["url_path"].endswith("/embeddings")]
    with tempfile.TemporaryDirectory() as d:
        def mutated(name: str, change_rec=None, change_world=None) -> None:
            nonlocal ok
            ls = [dict(e) for e in lines]
            if change_rec:
                change_rec(ls)
            ws = world.read_text("utf-8").splitlines()
            if change_world:
                ws = change_world(ws)
            p, w = Path(d) / f"{name}.jsonl", Path(d) / f"{name}.world.jsonl"
            p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ls), "utf-8")
            w.write_text("\n".join(ws) + "\n", "utf-8")
            c, o = replay(p, w)
            caught = c != 0
            print(f"3. mutation {name}: {'caught' if caught else 'NOT CAUGHT'}")
            ok &= caught

        target = chats[1]["seq"]

        def one_byte(ls):
            e = next(x for x in ls if x["seq"] == target)
            i = e["req_text"].index("sql-") + 4
            ch = e["req_text"][i]
            e["req_text"] = e["req_text"][:i] + ("0" if ch != "0" else "1") + e["req_text"][i + 1:]
        mutated("chat-byte", one_byte)

        etarget = embeds[0]["seq"]

        def emb_byte(ls):
            e = next(x for x in ls if x["seq"] == etarget)
            e["req_text"] = e["req_text"].replace("table_name: ", "table_name:  ", 1)
        mutated("embedding-byte", emb_byte)

        def world_cell(ws):
            out = []
            done = False
            for x in ws:
                e = json.loads(x)
                if not done and e.get("kind") == "db" and e.get("call") == "query_ex" and e.get("result", {}).get("rows"):
                    row = e["result"]["rows"][0]
                    row[-1] = (row[-1] + 1) if isinstance(row[-1], int) else f"{row[-1]}x"
                    done = True
                out.append(json.dumps(e, ensure_ascii=False))
            return out
        mutated("world-cell", change_world=world_cell)
    print("ALL OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
