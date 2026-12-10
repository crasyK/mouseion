#!/usr/bin/env python3
"""PC-side build step: the run's questions as files, outside the repository. The smoke question is ours (tasks.json);
the BrowseComp-Plus questions are decrypted from the Hugging Face dataset at the pinned revision with
BrowseComp-Plus's own `decrypt_string` (its scripts_build_index/decrypt_dataset.py, the dataset's canary password),
only the rows tasks.json names.

    /opt/bcp-venv/bin/python -I prepare-tasks.py /opt/bcp <tasks.json> <out dir>     (in the image: record-odr.sh)

Writes <out dir>/<name>.txt per task and <out dir>/sha256.json ({name: sha256 of the file's bytes}). The questions
must never be committed or published (the dataset's canary asks that they never appear as plain text online): only
the hashes go into the run's README. Needs Hugging Face access (the dataset is about 2.8 GB; it is cached in HF_HOME).
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BCP, TASKS, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(BCP / "scripts_build_index"))

from datasets import load_dataset  # noqa: E402
from decrypt_dataset import DEFAULT_CANARY, decrypt_string  # noqa: E402  (BrowseComp-Plus's own)

spec = json.loads(TASKS.read_text("utf-8"))
OUT.mkdir(parents=True, exist_ok=True)
hashes = {}
smoke = spec["smoke"]
(OUT / f"{smoke['name']}.txt").write_text(smoke["question"], "utf-8")
hashes[smoke["name"]] = hashlib.sha256(smoke["question"].encode("utf-8")).hexdigest()
ds = spec["browsecomp_plus"]
rows = load_dataset(ds["dataset"], split=ds["split"], revision=ds["revision"])
wanted = {str(q) for q in ds["query_ids"]}
found = 0
for row in rows:
    qid = str(row["query_id"])
    if qid not in wanted:
        continue
    text = decrypt_string(row["query"], DEFAULT_CANARY)
    name = f"bcp-{qid}"
    (OUT / f"{name}.txt").write_text(text, "utf-8")
    hashes[name] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    found += 1
if found != len(wanted):
    raise SystemExit(f"found {found} of {len(wanted)} query ids")
(OUT / "sha256.json").write_text(json.dumps(hashes, indent=1) + "\n", "utf-8")
print(f"wrote {len(hashes)} questions to {OUT} (text not printed)")
