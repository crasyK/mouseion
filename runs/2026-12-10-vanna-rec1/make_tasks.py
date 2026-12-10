"""The world of Vanna's recording run 1: 12 BIRD dev questions on 5 of its SQLite databases.

    python3 -I make_tasks.py <BIRD dev dir> <out dir>

<BIRD dev dir> is dev.zip (https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip, no account; 346,207,293 bytes,
sha256 cdd6d19faeb45a23970b98d3ef6c40a87987c95459c2cf12076897a60cf5a630, Last-Modified 2024-06-29) unpacked, with
dev_20240627/dev_databases.zip unpacked inside it (dev_20240627/dev.json, dev_20240627/dev_databases/<db>/<db>.sqlite).
BIRD is CC BY-SA 4.0 (bird-bench.github.io); the databases are not committed, only tasks.json (questions, evidence and
gold SQL quoted from dev.json; attribution in the run README).

Writes <out>/tasks.json and <out>/<db>/<db>.sqlite for each database a task uses. The questions are drawn with
random.Random(35) (decision 35) from dev.json: the smoke is one `simple` question on superhero; the 10 tasks are one
`simple` and one `moderate` question on each of superhero, student_club, toxicology, california_schools and formula_1
(between 0.2 and 22 MB each; the smoke's and the tasks' questions are drawn in that order); `memory` is two
toxicology questions whose texts DemoAgentMemory's similarity puts at 0.956 (241 then 331), asked in one process so
the second can find what the first saved.

Each message is the question, then, when BIRD gives evidence, a blank line and `Hint: <evidence>`.
"""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import sys
from pathlib import Path

DBS = ["superhero", "student_club", "toxicology", "california_schools", "formula_1"]
MEMORY = [241, 331]


def message(q: dict) -> str:
    ev = q["evidence"].strip()
    return q["question"].strip() + (f"\n\nHint: {ev}" if ev else "")


def main(src: Path, out: Path) -> None:
    dev = json.loads((src / "dev_20240627" / "dev.json").read_text())
    rng = random.Random(35)
    plan = [("smoke", "superhero", "simple")]
    plan += [(f"{db}-{diff}", db, diff) for db in DBS for diff in ("simple", "moderate")]
    used: set[int] = set(MEMORY)
    tasks = []
    for name, db, diff in plan:
        pool = [q for q in dev if q["db_id"] == db and q["difficulty"] == diff and q["question_id"] not in used]
        q = rng.choice(pool)
        used.add(q["question_id"])
        tasks.append({"name": name, "db_id": db, "question_ids": [q["question_id"]], "difficulty": [diff],
                      "messages": [message(q)], "gold_sql": [q["SQL"]]})
    mem = [next(q for q in dev if q["question_id"] == i) for i in MEMORY]
    tasks.append({"name": "memory", "db_id": "toxicology", "question_ids": MEMORY,
                  "difficulty": [q["difficulty"] for q in mem], "messages": [message(q) for q in mem],
                  "gold_sql": [q["SQL"] for q in mem]})
    out.mkdir(parents=True, exist_ok=True)
    sums = {}
    for db in sorted({t["db_id"] for t in tasks}):
        d = out / db
        d.mkdir(exist_ok=True)
        shutil.copyfile(src / "dev_20240627" / "dev_databases" / db / f"{db}.sqlite", d / f"{db}.sqlite")
        sums[db] = hashlib.sha256((d / f"{db}.sqlite").read_bytes()).hexdigest()
    for t in tasks:
        t["db_sha256"] = sums[t["db_id"]]
    (out / "tasks.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
