# Vanna 2.0.2: the world and how it is run

## The world

BIRD dev (bird-bench.github.io, CC BY-SA 4.0): `dev.zip` downloads without an account
(`https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip`, 346,207,293 bytes, sha256 `cdd6d19f…a630`); Spider 1.0's
databases sit on Google Drive, so BIRD was taken. Five of its eleven SQLite databases (superhero 0.2 MB,
student_club 2.6, toxicology 2.7, california_schools 11, formula_1 22), 13 questions: a smoke, one `simple` and one
`moderate` per database drawn with `random.Random(35)`, and a two-question `memory` task
(`runs/2026-12-10-vanna-rec1/make_tasks.py`, `tasks.json`). The message is the question, then a blank line and
`Hint: <BIRD's evidence>`. Vanna gets no schema: the model finds it with `run_sql` (sqlite_master) or the memory.

## Where the raw answers are cut (decision 32)

Vanna's own code begins where `SqliteRunner.run_sql` gets sqlite3's answer, so the world log keeps what sqlite3
answered: `cursor.execute`'s exception (type and text), `cursor.description`'s names, `fetchall`'s rows as lists (a
BLOB as base64), `cursor.rowcount`. Everything after (dict rows, DataFrame, CSV, the cut, the texts) is rebuilt by the
copy. Two more things outside the copy's reach are logged:
- the `uuid4()` RunSqlTool draws for each CSV's name (randomness, like AIDE's random state);
- whether `PlotlyChartGenerator.generate_chart` returned or raised (type and text). Plotly's chart never reaches the
  model; only the row and column counts (which the copy computes from its own CSV) or the exception's text do. Taking
  Plotly as the world spares a port of its chart heuristics, which the model can't see.
The date the system prompt shows is logged per question as well (the copy takes it from there).

## The launcher (`runs/2026-12-10-vanna-rec1/mouseion_vanna.py`)

The notebook's cells verbatim (tools, groups, memory, user resolver, `AgentConfig()`), with `OpenAILlmService(model,
api_key, base_url)` from the environment. The notebook then serves the agent with `VannaFastAPIServer`; the launcher
instead calls `Agent.send_message(RequestContext(cookies={"vanna_email": "admin@example.com"}), question)` as the
server's chat handler would, one new conversation per question. What changes against the server: nothing the model
sees (the server adds no text; its SSE framing is between server and browser). The observers wrap `sqlite3.connect`
as SqliteRunner's module sees it, `uuid` as RunSqlTool's module sees it, and `PlotlyChartGenerator.generate_chart`;
none changes a value or an order.

The database is copied into the trial's working folder first, so a model's `UPDATE`/`DELETE` touches only the
trial's copy (Vanna's runner commits anything that isn't a SELECT).

## Sandbox (decision 34)

Vanna runs the model's SQL in its own process (sqlite3, no extension loading). The trial container is on an internal
Docker network with a placeholder key; its only neighbour is the key forwarder (`keyfwd.py`), which streams answers
through (an answer that breaks off upstream breaks off for Vanna too, so the SDK's no-resend rule for a begun stream
holds as it would directly). `check-sandbox.sh` proves no route out and no key inside before every job.
