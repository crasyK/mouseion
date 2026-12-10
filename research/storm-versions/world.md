# STORM 1.1.1: the world

- **Corpus:** FreshWiki (the STORM paper's dataset; branch `NAACL-2024-code-backup` at
  `7f6f5df264704c7568e052e2af75688ef79958ca`, `FreshWiki/txt/*.txt` and `topic_list.csv`; CC BY-SA, Wikipedia
  text). `runs/2026-12-10-storm-rec1/make_corpus.py` turns its 100 articles into VectorRM's CSV (content = the
  article without its title line, title = the topic, url, description = the summary); sha256 in `tasks.json`.
  The vector store is built by STORM's own `QdrantVectorStoreManager.create_or_update_vector_store` (bge-m3, chunks
  500/100), offline, inside the image.
- **Tasks:** the smoke "Luttra Woman" and 10 topics drawn with `random.Random(20261210).sample` from FreshWiki's
  topics. Each topic's own article is in the corpus, as in STORM's VectorRM example (it doesn't exclude the ground
  truth; `exclude_urls` is a no-op in VectorRM): README "For the user".
- **Sandbox:** the trial container sits on an internal Docker network, its only neighbour the key forwarder; the
  model's Wikipedia URLs can't be fetched (DNS blocked), so the personas are always made from "N/A".
