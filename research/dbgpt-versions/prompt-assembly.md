# DB-GPT 0.8.3: the system prompt

`_react_agent_stream_impl` builds `workflow_prompt` as an f-string (the "full prompt" branch, `agentic_data_api.py`
3840–3995): the opening ("You are the DB-GPT intelligent assistant…"), the language instruction (locale `en`: "The
user's interface and question are English. Write ALL user-visible text in English…"), the decision principles, the
numbered tool list (1–17, with skills and code-graph/wiki sections only when available: not here), then
`{file_context}`, `{knowledge_context}`, `{database_context}` (each on its own line; the first two empty here) and
`native_response_format`; `.strip()`; then `"\n\n" + DISPATCH_PROMPT_SECTION` (the sub-agent rules), the connector
section (none selected), and the "Task scope and execution budget" paragraph.

The whole text becomes `PromptTemplate(template=…, input_variables=[], template_format="jinja2")`, rendered by
`build_system_prompt` with jinja2's SandboxedEnvironment: no variables, but jinja2 drops the template's last newline,
and a `{{`, `{%` or `{#` in the database block (a sample row) would be read as jinja2 syntax (the copy would see a
different prompt and the replay would fail; none in the five databases). `_thinking_native` then appends to the system
message: `"\nProvider-native function calling is enabled. Use the supplied tool_calls functions for actions, with JSON
arguments. Do not return only reasoning or describe an intended tool call. Call terminate with the final result when
the task is complete."`

## The variable part: the database block

Step 4 of `_react_agent_stream_impl` (lines 2476–2520), from the connector, every time a question is asked:

```
\n## 数据库信息
- 数据库名: <database_name>
- SQL 方言: sqlite
- 可用表: <get_table_names(), ", "-joined, in the connector's order (a Python set's)>
- 表结构:
<get_table_info_no_throw(): SQLAlchemy's CREATE TABLE text with three sample rows per table>
- 现有索引:
<one line per table: "<table>: <str(get_indexes(table))>" (a list of {'name', 'column_names'} dicts)>
- 使用 'sql_query' 工具执行 SQL 查询
- **只允许 SELECT 查询，禁止 INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE**\n
```

followed by the fixed "## Dashboard generation tools" paragraph (a connector is selected) and the dashboard temporal
context (empty outside Dashboard mode). The rebuild holds this block as the host value `${DATABASE}`, built from the
world log's connector answers (`tools.database_context`); the rest of the prompt is fixed text in `harness.yaml`
(`checks/build_yaml.py` writes it from a recording and checks that the block occurs exactly once).

The table names come in the connector's set order, which differs between processes for the same database (Python's
string hashing): the order is part of the world, read from the log.
