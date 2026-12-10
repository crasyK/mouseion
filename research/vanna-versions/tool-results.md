# Vanna 2.0.2: tool results

The agent writes a tool message's content as `result.result_for_llm` when the tool succeeded, else `result.error or
"Tool execution failed"` (`Agent._send_message`). So a failure shows the bare error text, not the tool's own
"Error executing query: …" (that goes to the UI). The rebuild: `harnesses/vanna/2.0.2/tools.py`.

## ToolRegistry.execute (before any tool)

- unknown name: `Tool '<name>' not found`;
- group check (admin has every tool here);
- `model_validate(arguments)`: on failure `Invalid arguments: ` + pydantic 2.12.5's `str(ValidationError)`:
  `N validation error(s) for <Model>`, then per field in model order `<field>\n  <message> [type=<type>,
  input_value=<repr>, input_type=<type name>]\n    For further information visit
  https://errors.pydantic.dev/2.12/v/<type>`. The repr is cut when longer than 50 UTF-8 bytes (first 25, `...`,
  last 24, at character boundaries). Lax mode: an int field takes a bool, an integral float, a numeric string; a
  float field takes ints, bools, numeric strings; strings take only strings. Extra members are ignored;
- an exception out of a tool: `Execution failed: <text>` (none of these four tools lets one out).

## run_sql (RunSqlTool over SqliteRunner)

SqliteRunner: a new connection per call, `row_factory = sqlite3.Row`, `execute(sql)`; `query_type =
sql.strip().upper().split()[0]` (an empty statement fails here: `list index out of range`); `SELECT` → fetchall, rows
as `dict(row)` (a column name twice is one key; Row's lookup by name is ASCII-case-insensitive and takes the first
match), no rows → an empty DataFrame; anything else (`WITH …` included) → commit, a DataFrame `{"rows_affected":
[rowcount]}`.

RunSqlTool:
- an exception (sqlite3's text, e.g. `no such column: name`, `near "SELEC": syntax error`, `You can only execute one
  statement at a time.`) → failure, the text bare;
- SELECT without rows → `Query executed successfully. No rows returned.`;
- SELECT with rows → `DataFrame(records).to_csv(index=False)` (pandas 3.0.0: int columns as digits, a NULL in an int
  column makes it float64 so `1` becomes `1.0`, floats as Python's repr, NULL as an empty field, a lone empty field
  as `""`, mixed columns by `str()`, BLOBs as `b'…'`, `\n` line ends, minimal quoting), written to
  `query_results_<uuid4()[:8]>.csv` in the user's folder; the text is the CSV (cut at 1,000 characters plus
  `\n(Results truncated to 1000 characters. FOR LARGE RESULTS YOU DO NOT NEED TO SUMMARIZE THESE RESULTS OR PROVIDE
  OBSERVATIONS. THE NEXT STEP SHOULD BE A VISUALIZE_DATA CALL)`), then `\n\nResults saved to file: <name>\n\n**IMPORTANT:
  FOR VISUALIZE_DATA USE FILENAME: <name>**`;
- anything else → `Query executed successfully. 1 row(s) affected.` (`len(df)` of the one-row DataFrame, whatever
  the count: a `WITH` query's rows are lost this way).

## visualize_data

Reads the file from the user's folder (`LocalFileSystem`: `./<sha256(user id)[:16]>/<filename>`; a path that leaves
the folder → `Access denied: path '<filename>' is outside user directory`; missing → `File '<filename>' does not
exist`; the folder itself → `'<filename>' is a directory, not a file`), `pd.read_csv`, then
`PlotlyChartGenerator.generate_chart(df, title)`. Success: `Created visualization from '<filename>' (<rows> rows,
<columns> columns).` (read_csv's shape: blank and whitespace-only lines skipped). Failure: the exception's text (e.g.
`Cannot determine appropriate visualization for this DataFrame` for one text column, `Cannot visualize empty
DataFrame`). The chart itself never reaches the model.

## save_question_tool_args

`Successfully saved usage pattern for '<tool_name>' tool` (DemoAgentMemory appends; it can't fail).

## search_saved_correct_tool_uses

`limit or 10`, `similarity_threshold or 0.7` (so 0 becomes the default). No match: `No similar tool usage patterns
found for this question.` Else `Found <n> similar tool usage pattern(s):` and per match `<i>. <tool_name> (similarity:
<score:.2f>)\n   Question: <question>\n   Args: <Python repr of the args dict>`, blank-line separated, stripped.
Scores: `memory.md`.
