# DB-GPT 0.8.3: the world log

`runs/2026-12-10-dbgpt-rec1/mouseion_dbgpt.py` starts DB-GPT's web server in-process (`dbgpt start webserver
--profile openai`) after installing observers, then a client thread registers the task's database and asks its
questions as the web UI does. Every observer appends one JSON line to `mouseion-world.jsonl` (`seq`, `ts`, `kind`):

| kind | what | from |
|---|---|---|
| `uuid` | every `uuid.uuid4()` draw (`hex`, `caller`) | `uuid.uuid4` wrapped before DB-GPT is imported |
| `db` | `get_table_names`, `get_table_info_no_throw`, `get_indexes`, `get_columns`, `get_table_comment`, `query_ex` (columns, rows tagged so `str(v)` is exact: floats as repr, bytes as hex), `run`; the database's file name; an exception's type and text | RDBMSConnector / SQLiteConnector methods |
| `tool` | every FunctionTool run: name, arguments, result (or the exception) | `FunctionTool.async_execute` |
| `python` | code_interpreter's script, return code, stdout, stderr | `code_interpreter._run_python_file` |
| `embedding` | each datasource summary finished | `DBSummaryClient.db_summary_embedding` |
| `context` | each context-budget check: tokens, state, budget | `ContextBudgetTracker.get_state` |
| `question` | each question asked: text, conversation id | the client thread |
| `launcher` | start, datasource registered, each answer's final text (SSE `final`), rejected `question` prompts, end | the client thread |

(`get_columns`, `get_table_comment`, the database name, `context` and the final texts were added after the first smoke
`smoke__fnxdbbH`; that recording is kept but not in the manifest.)

The copy reads the connector's answers, the artifact ids' uuid draws and the tools it doesn't rebuild; sqlparse's
read-only verdict is the presence of a `query_ex` entry.
