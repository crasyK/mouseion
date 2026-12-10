# DB-GPT 0.8.3: tool results and failures

## A reply with native calls

`NativeToolCallAction.run`: each call's arguments parsed as JSON (not JSON or not an object → `{}`), `intention` (or,
when that is empty, `intent`) and `thought` popped; then `run_tools_batch`:

- one call → `run_tool(name, args)`: `ToolPack.async_execute` looks the tool up (missing →
  `Tool [<name>] execute failed! No tool found for execution`), drops arguments the tool doesn't declare, runs it;
  an exception becomes `Tool [<name>] execute failed! Execution error: <message>`. A result whose JSON has
  `success: false` or an `error_code` marks the run failed. A successful result over 100,000 characters is persisted
  to a file and replaced by a `<persisted-output>` preview (the copy doesn't rebuild that).
- several calls → each as above; the output's content is the results joined by blank lines, its observation a JSON
  array of `{name, call_id, success, content, observation, terminate, persisted_path}` (Python's `json.dumps`,
  `", "`/`": "`), its action `"a, b"`, its action input the JSON list of the arguments.

The thoughts are the calls' `thought`s joined by newlines, else the reply's text.

## sql_query

`make_sql_query`: `read_only_sql` (markdown escapes `\_ \` \*` undone, stripped, trailing `;` removed, then sqlparse:
one SELECT/WITH statement or its EXPLAIN, no DDL/DML/INTO) → refused: `{"success": false, "error_code":
"SQL_READ_ONLY_REQUIRED", "chunks": [{"output_type": "text", "content": "仅支持单条只读 SELECT / WITH 查询及其 EXPLAIN。"}]}`
(or 查询中不允许包含写入语句或 SELECT INTO。 for a write keyword). Accepted: `connector.query_ex(sql, timeout=30)`, then
`capture_sql_execution` draws the artifact id (`sql-<uuid4 hex>`), and the answer is

```
{"artifact_id": "sql-…", "chunks": [{"output_type": "markdown", "content": "| a | b |\n| --- | --- |\n| 1 | x |"}]}
```

with `str(v)` cells, the first 50 rows, `\n\n（仅显示前 50 行，共 N 行）` after more, cut at 20,000 characters with
`\n\n... [Output truncated at 20000 chars. Total rows: N]`. A failing query: `{"chunks": [{"output_type": "text",
"content": "SQL_QUERY_FAILED: SQL 执行失败: <error>"}], "error_code": "SQL_QUERY_FAILED", "success": false}` (a
timeout has its own text; not rebuilt). The copy takes sqlparse's verdict from the world (a query with no `query_ex`
entry was refused) and builds everything else.

## terminate

`Terminate` (both an action and a tool). As a native call: the argument `output` (others dropped) must be a non-blank
string other than `...`/`…`, else `Execution error: terminate requires a non-empty final answer, not a placeholder.
Continue the task or explain why it could not be completed.`; its result ends the turn and is the final answer.

## A reply without native calls

`ToolCallingReActAgent.act`: no text → `The response is empty.`; text with no ReAct step that has an action
(`ReActOutputParser.parse_current_step`: line-start `Thought:`/`Action:` labels) → `No valid ReAct step or native
tool call found. Call a supplied function with complete JSON arguments.` Text with a step goes through both actions:
`NativeToolCallAction` runs it as a text ReAct action, and when its action is `terminate`, `Terminate` runs after it
and its output wins: `extract_terminate_output` reads the step's `Action Input` (a JSON object's
`output`/`result`/`final_answer`), and a missing input gives the bare `terminate requires …` text (smoke
`smoke__pVKro6z`, round 2). The copy ports the parser for plain texts and the terminate case; other text actions and
the forms the parser rewrites (fences, `**Label**:`, leaked tool-call tokens, XML-shaped calls, `Arguments:`) end the
replay as not rebuilt.

## verify

A failed run's content is the round's failure reason; a successful run with an empty content gives `The current
execution result is empty. Please rethink the question and background and generate a new answer.. `. Every failure
here may be retried (`have_retry` true): the next round sees it as the observation.
