"""The world's corpus and the task list from STORM's own FreshWiki set (stanford-oval/storm, branch
NAACL-2024-code-backup at 7f6f5df264704c7568e052e2af75688ef79958ca, FreshWiki/: 100 Wikipedia articles of 2022-23 with
their topic list; the text is CC BY-SA 4.0, FreshWiki/LICENSE).

    python -I make_corpus.py <FreshWiki dir> <out dir>         # writes <out>/corpus.csv and <out>/tasks.json

corpus.csv: one row per article, the columns the VectorRM example names: content (the article's text file without its
first line, the title), title (the topic as topic_list.csv names it), url (the article's), description (its summary
from the JSON file). STORM's QdrantVectorStoreManager then chunks and embeds it (mouseion_storm.py build-corpus).

tasks.json: the smoke and ten topics, drawn by random.Random(20261210).sample(topics, 11) from the 100 topics in
topic_list.csv's order (the first drawn is the smoke), with the corpus's sha256. Every topic's own article is in the
corpus (the whole set is; VectorRM ignores STORM's ground_truth_url): the recordings test the copy, not STORM's
answers.
"""
import csv
import hashlib
import json
import random
import sys
from pathlib import Path

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
topics = list(csv.DictReader((SRC / "topic_list.csv").open(encoding="utf-8")))
by_url = {r["url"]: r["topic"] for r in topics}
rows = []
for jf in sorted((SRC / "json").glob("*.json")):
    d = json.loads(jf.read_text("utf-8"))
    text = (SRC / "txt" / (jf.stem + ".txt")).read_text("utf-8")
    body = text.split("\n", 1)[1].strip() if "\n" in text else ""
    rows.append({"content": body, "title": by_url[d["url"]], "url": d["url"], "description": d["summary"]})
assert len(rows) == len(topics) == 100, (len(rows), len(topics))
with (OUT / "corpus.csv").open("w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["content", "title", "url", "description"])
    w.writeheader()
    w.writerows(rows)
drawn = random.Random(20261210).sample([r["topic"] for r in topics], 11)
tasks = {"source": "stanford-oval/storm@7f6f5df264704c7568e052e2af75688ef79958ca:FreshWiki",
         "corpus_sha256": hashlib.sha256((OUT / "corpus.csv").read_bytes()).hexdigest(),
         "tasks": [{"name": "smoke" if i == 0 else f"t{i:02d}", "topic": t} for i, t in enumerate(drawn)]}
(OUT / "tasks.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=1) + "\n", "utf-8")
print(json.dumps(tasks, ensure_ascii=False, indent=1))
