"""The world's corpus in DR Tulu 2's own served form, from BrowseComp-Plus's published corpus.

    python prepare-corpus.py <parquet dir> <bm25 index dir> <new output dir>      (in DR Tulu 2's service image)

DR Tulu 2's service (drtulu2.services.bm25_server) serves a JSONL corpus or a SQLite byte-offset index over JSONL
shards; its README's BrowseComp-Plus example mounts `corpus/browsecomp-plus/{corpus.jsonl,bm25}` without saying how
corpus.jsonl was made. This writes the SQLite form exactly as DR Tulu 2's own `build_hf_indexes.write_collection`
does for its Hugging Face corpora (table `docs (id, shard, offset, length, url)`, one JSON line per document with
`id`, `url`, `contents`), from `Tevatron/browsecomp-plus-corpus` @ b27b02bc3e45 (MIT; columns docid, text, url), so
the service needn't hold 100K documents in memory. The index is BrowseComp-Plus's prebuilt BM25 index (the one Open
Deep Research's run uses, `Tevatron/browsecomp-plus-indexes` @ b3f37f70c338, `bm25/`), whose ids are the corpus's
docids; the check below proves every indexed id has a document, and the counts match.
"""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pyarrow.parquet as pq

EXPECTED = 100195


def main() -> int:
    src, index, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    if out.exists():
        raise SystemExit(f"{out} exists")
    tmp = out.with_name(out.name + ".tmp")
    (tmp / "documents").mkdir(parents=True)
    count, ids = 0, set()
    with closing(sqlite3.connect(tmp / "corpus.sqlite")) as db, db:
        db.execute("CREATE TABLE docs (id TEXT PRIMARY KEY, shard TEXT, offset INTEGER, length INTEGER, url TEXT)")
        for source in sorted(src.glob("data/*.parquet")):
            rel = f"documents/{source.stem}.jsonl"
            with pq.ParquetFile(source) as parquet, (tmp / rel).open("wb") as stream:
                for batch in parquet.iter_batches(batch_size=128, columns=["docid", "url", "text"]):
                    rows = []
                    for r in batch.to_pylist():
                        if r["docid"] is None or not r["url"] or not r["text"]:
                            raise ValueError(f"missing docid, url or text in {source.name} at document {count + 1}")
                        row = {"id": str(r["docid"]), "url": r["url"], "contents": r["text"]}
                        line = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
                        rows.append((row["id"], rel, stream.tell(), len(line), row["url"]))
                        stream.write(line)
                        ids.add(row["id"])
                        count += 1
                    db.executemany("INSERT INTO docs VALUES (?, ?, ?, ?, ?)", rows)
    if count != EXPECTED or len(ids) != EXPECTED:
        raise SystemExit(f"expected {EXPECTED} documents, got {count} ({len(ids)} ids)")
    from pyserini.search.lucene import LuceneSearcher
    s = LuceneSearcher(str(index))
    n = s.num_docs
    reader_ids = {s.doc(i).docid() for i in range(n)}
    s.close()
    if n != EXPECTED or reader_ids != ids:
        raise SystemExit(f"index has {n} documents; ids equal to the corpus's: {reader_ids == ids}")
    tmp.rename(out)
    print(f"corpus: {count} documents in {out}; index ids equal the corpus ids")
    return 0


if __name__ == "__main__":
    sys.exit(main())
