# DB-GPT 0.8.3: requests outside the agent loop

## The datasource summaries' embeddings

Every SQLite datasource DB-GPT knows is summarised into its vector store (`DBSummaryClient.db_summary_embedding`):
at start-up the two built-in examples (`Olist_Ecommerce`, `Walmart_Sales`, registered by `dbgpt_app` from
`pilot/data/`), and the task's database when the launcher registers it (`POST /api/v2/serve/datasources`). Each is
read twice (the summary client, then `DBSchemaAssembler.load_from_connection`, whose chunks are embedded):
`get_table_names`, then per table `get_columns`, `get_indexes`, `get_table_comment`.

The text per table (`_parse_table_summary_with_metadata`):

```
table_name: <t>\r\ntable_comment: <comment text or "">\r\nindex_keys: <name(`cols`) , …>\r\n
\n--table-field-separator--\n"<col>" <TYPE>,\r\n    "<col>" <TYPE>…
```

(types upper-cased from SQLAlchemy's reflection). Columns longer than 512 characters in all
(`embedding_model_max_seq_len`) split the table: `RDBTextSplitter` makes a table chunk (the text before the
separator) and one field chunk per column (field store), else the whole text is one table chunk. Each store loads its
chunks in groups of ten (`max_chunks_once_load`, one thread): one `POST /embeddings` `{"input": [texts], "model":
"openai/text-embedding-3-small"}` per group, `requests`' JSON (`", "`, `": "`, ASCII-escaped). The databases are
summarised in parallel threads, so their requests interleave in any order.

The copy rebuilds every group's body from the world log's raw reads (the launcher logs the four connector calls with
the database's file name) and matches the recorded embedding requests by content; it requires both reads of a
database to give the same texts. Nothing the agent sees depends on them (no question uses the knowledge retriever).

## Other requests

None in the recordings: no title or summary request, no report sub-agent, no dispatched sub-agents (those would be
chat requests of their own; the copy would fail on them).
