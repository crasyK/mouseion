"""DB-GPT 0.8.3's data agent around its tools, rebuilt from the world's raw answers: the database context of the
system prompt, the tool execution (`run_tool`, `ToolPack.async_execute`), `sql_query` and `terminate`, the action
output a reply makes (`NativeToolCallAction`, `ToolCallingReActAgent.act`, `verify`) and the memory it writes
(`write_memories`, the op snapshots' paths), read back as messages (`ReActAgent.read_memories`).

Ported from DB-GPT 0.8.3 (MIT License, Copyright (c) 2023 magic.chen). research/dbgpt-versions/tool-results.md and
memory.md have every text.

What the copy takes from the world log (runs/2026-12-10-dbgpt-rec1/mouseion_dbgpt.py): the connector's answers
(table names, `get_table_info_no_throw`'s schema text, indexes, `query_ex`'s columns and rows or its error), the
uuid4 values the SQL artifact ids draw, whether sqlparse's read-only check let a query through (a query the copy
expects to run that has no `query_ex` entry was refused), and the results of the tools it doesn't rebuild (every tool
but `sql_query` and `terminate`: DB-GPT's own result, reported as taken).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

SNAPSHOT_DIR = "/home/runner/.dbgpt/workspace/op_snapshots"   # $HOME/.dbgpt/workspace/op_snapshots in the image
TOOL_RESULT_THRESHOLD = 100_000      # ContextBudgetConfig.tool_result_threshold: longer results are persisted
SQL_MAX_OUTPUT = 20_000              # make_sql_query(max_output_chars)
EMPTY_RESULT = ("The current execution result is empty. Please rethink the question and background and generate a "
                "new answer.. ")
NO_STEP = "No valid ReAct step or native tool call found. Call a supplied function with complete JSON arguments."
EMPTY_REPLY = "The response is empty."
TERMINATE_EMPTY = ("terminate requires a non-empty final answer, not a placeholder. Continue the task or explain why "
                   "it could not be completed.")
UUID_ARTIFACT = "dbgpt.core.interface.report_capture._uuid_token"


class World(Exception):
    """The world log disagrees with what the copy does (a different SQL, a missing entry)."""


class Unported(Exception):
    """A path of DB-GPT the copy doesn't rebuild."""


# ---------------------------------------------------------------- the world log

class WorldLog:
    """The launcher's log of one trial; each question's entries from its `question` entry on."""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = sorted(entries, key=lambda e: e["seq"])
        self.questions = [e for e in self.entries if e["kind"] == "question"]
        self.used: set[int] = set()
        self.start = 0
        self.taken: list[str] = []

    def begin(self, n: int) -> None:
        q = self.questions[n]
        self.start = q["seq"]

    def take(self, kind: str, what: str, pred=lambda e: True) -> dict[str, Any]:
        for e in self.entries:
            if e["seq"] < self.start or e["seq"] in self.used or e["kind"] != kind:
                continue
            if pred(e):
                self.used.add(e["seq"])
                return e
        raise World(f"the world log has no further {what}")

    def peek(self, kind: str, pred=lambda e: True) -> dict[str, Any] | None:
        for e in self.entries:
            if e["seq"] >= self.start and e["seq"] not in self.used and e["kind"] == kind and pred(e):
                return e
        return None

    def answered(self, n: int) -> dict[str, Any] | None:
        return next((e for e in self.entries if e["kind"] == "launcher" and e.get("step") == "answered"
                     and e.get("index") == n), None)

    def left(self) -> list[str]:
        """Entries of the questions' stretch the copy should have used and didn't (connector reads, tool runs)."""
        first = self.questions[0]["seq"] if self.questions else 0
        out = []
        for e in self.entries:
            if e["seq"] >= first and e["seq"] not in self.used and e["kind"] in ("db", "tool"):
                out.append(f"seq {e['seq']} {e['kind']} {e.get('call') or e.get('name')}")
        return out


def db_call(call: str, *args: str):
    return lambda e: e.get("call") == call and (not args or e.get("args") == list(args))


def database_context(world: WorldLog, name: str) -> str:
    """The `## 数据库信息` block `_react_agent_stream_impl` builds (Step 4) from the connector: table names in the
    connector's order, the schema text, each table's indexes (`str(list)`)."""
    names = world.take("db", "get_table_names", db_call("get_table_names"))
    if "error" in names:
        raise Unported(f"get_table_names raised ({names['error']}): DB-GPT's warning block is not rebuilt")
    tables = names["result"]
    info = world.take("db", "get_table_info_no_throw", db_call("get_table_info_no_throw"))
    index_info = []
    for t in tables:
        e = world.take("db", f"get_indexes({t})", db_call("get_indexes", t))
        if "error" in e:
            index_info.append(f"{t}: index metadata unavailable")
        else:
            index_info.append(f"{t}: {py_repr(e['result'])}")
    return (f"\n## 数据库信息\n- 数据库名: {name}\n- SQL 方言: sqlite\n- 可用表: {', '.join(tables)}\n- 表结构:\n"
            f"{info['result']}\n- 现有索引:\n" + "\n".join(index_info) +
            "\n- 使用 'sql_query' 工具执行 SQL 查询\n- **只允许 SELECT 查询，禁止 INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE**\n")


def py_repr(v: Any) -> str:
    """Python's repr of JSON-shaped data (lists, dicts, strings, numbers, None, booleans)."""
    if v is None:
        return "None"
    if v is True:
        return "True"
    if v is False:
        return "False"
    if isinstance(v, str):
        return repr(v)
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(py_repr(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{py_repr(k)}: {py_repr(x)}" for k, x in v.items()) + "}"
    raise Unported(f"a value of type {type(v).__name__} in the world log")


def cell_str(v: Any) -> str:
    """str(v) of a value the connector returned, from the launcher's tagged form."""
    if isinstance(v, dict):
        if "float" in v:
            return v["float"]
        if "bytes" in v:
            return repr(bytes.fromhex(v["bytes"]))
        return v["str"]
    if v is None:
        return "None"
    if isinstance(v, bool):
        return "True" if v else "False"
    return str(v)


# ---------------------------------------------------------------- sql_query

_MARKDOWN_ESCAPES = re.compile(r"\\([_`*])")


def sql_query(args: dict[str, Any], world: WorldLog, conv_uid: str) -> str:
    """make_sql_query's tool (not in Dashboard mode: no call limit)."""
    sql = args["sql"]
    if not isinstance(sql, str):
        raise Unported(f"sql_query with a {type(sql).__name__} argument")
    value = _MARKDOWN_ESCAPES.sub(r"\1", sql).strip().rstrip(";")
    q = world.peek("db", db_call("query_ex", value))
    if q is None:
        # sqlparse refused it (read_only_sql); the copy doesn't port sqlparse and takes the refusal from the run
        world.taken.append("a read-only refusal (sqlparse)")
        return json.dumps({"success": False, "error_code": "SQL_READ_ONLY_REQUIRED",
                           "chunks": [{"output_type": "text", "content": "仅支持单条只读 SELECT / WITH 查询及其 EXPLAIN。"}]},
                          ensure_ascii=False)
    world.used.add(q["seq"])
    if "error" in q:
        if q.get("error_type") in ("TimeoutError", "CancelledError"):
            raise Unported(f"a query that timed out ({q.get('error_type')})")
        if q["error"].startswith("ARTIFACT_CAPTURE_FAILED:"):
            raise Unported("ARTIFACT_CAPTURE_FAILED")
        artifact(world, q["seq"])   # capture_sql_execution records the failed attempt too (its id isn't shown)
        message = f"SQL_QUERY_FAILED: SQL 执行失败: {q['error']}"
        return json.dumps({"chunks": [{"output_type": "text", "content": message}], "error_code": "SQL_QUERY_FAILED",
                           "success": False}, ensure_ascii=False)
    columns, rows = q["result"]["columns"], q["result"]["rows"] or []
    aid = artifact(world, q["seq"])
    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join(["---"] * len(columns)) + " |"
    md_rows = ["| " + " | ".join(cell_str(v) for v in row) + " |" for row in rows[:50]]
    table = "\n".join([header, separator] + md_rows)
    if len(rows) > 50:
        table += f"\n\n（仅显示前 50 行，共 {len(rows)} 行）"
    if len(table) > SQL_MAX_OUTPUT:
        table = table[:SQL_MAX_OUTPUT] + f"\n\n... [Output truncated at {SQL_MAX_OUTPUT} chars. Total rows: {len(rows)}]"
    return json.dumps({"artifact_id": aid, "chunks": [{"output_type": "markdown", "content": table}]},
                      ensure_ascii=False)


def artifact(world: WorldLog, after: int) -> str:
    """The artifact id: capture_sql_execution's first uuid4 draw after its query (calls of one reply run
    concurrently, so the draws of two queries can interleave only after each query's own first draw)."""
    e = world.take("uuid", "artifact id (uuid4)",
                   lambda e: e["seq"] > after and e.get("caller", "").startswith(UUID_ARTIFACT + ":"))
    return f"sql-{e['hex']}"


# ---------------------------------------------------------------- one tool, as run_tool runs it

def same_args(logged: Any, mine: dict[str, Any]) -> bool:
    """The launcher logs the keyword arguments the tool ran with (without resource_name)."""
    if not isinstance(logged, dict):
        return False
    return {k: v for k, v in logged.items() if k != "resource_name"} == mine

@dataclass
class Out:
    """An ActionOutput, as far as the memory and the next request see it."""
    success: bool
    content: str
    observations: str | None = None
    action: str | None = None
    action_input: str | None = None
    thoughts: str | None = None
    terminate: bool | None = None   # run_tool's is_terminal: None when the tool raised, else whether it is terminate


def run_tool(name: str, args: dict[str, Any], declared: dict[str, list[str]], world: WorldLog, conv_uid: str,
             rebuilt: set[str]) -> Out:
    """run_tool (no raw_tool_input on the native path): ToolPack.async_execute (unknown tool, the arguments not
    declared removed, an exception wrapped), the result's failure markers, the 100,000-character persistence."""
    if not name or name not in declared:
        err = f"Tool [{name}] execute failed! No tool found for execution"
        return Out(False, err, err)
    call_args = {k: v for k, v in args.items() if k in declared[name]}
    if name == "terminate":
        out = call_args.get("output")
        if not isinstance(out, str) or not out.strip() or out.strip() in ("...", "…"):
            err = f"Tool [{name}] execute failed! Execution error: {TERMINATE_EMPTY}"
            return Out(False, err, err)
        result, ok, terminal = out, True, True
    else:
        logged = world.take("tool", f"run of tool {name}",
                            lambda e: e.get("name") == name and same_args(e.get("args"), call_args))
        if name == "sql_query":
            if "sql" not in call_args:
                # Python's own TypeError for the missing argument of the @tool function
                err = "make_sql_query.<locals>.sql_query() missing 1 required positional argument: 'sql'"
                if logged.get("error") != err:
                    raise World(f"sql_query without `sql`: DB-GPT logged {logged.get('error')!r}")
                rebuilt.add(name)
                err = f"Tool [{name}] execute failed! Execution error: {err}"
                return Out(False, err, err)
            result = sql_query(call_args, world, conv_uid)
            if logged.get("result") != result:
                raise World(f"sql_query: the copy's result differs from DB-GPT's: {json.dumps(result)[:200]} vs "
                            f"{json.dumps(logged.get('result'))[:200]}")
            rebuilt.add(name)
        else:
            world.taken.append(f"the result of {name}")
        if "error" in logged:
            err = f"Tool [{name}] execute failed! Execution error: {logged['error']}"
            return Out(False, err, err)
        if name != "sql_query":
            r = logged["result"]
            if not isinstance(r, str):
                if r.get("type") == "dict":
                    raise Unported(f"{name} returned a dict")
                r = r["str"]
            result = r
        ok, terminal = True, False
    try:
        payload = json.loads(result)
    except ValueError:
        payload = None
    if isinstance(payload, dict) and (payload.get("success") is False or payload.get("error_code")):
        ok = False
    if ok and len(result) > TOOL_RESULT_THRESHOLD:
        raise Unported(f"a {name} result of {len(result)} characters (persisted to disk by DB-GPT)")
    return Out(ok, result, result, terminate=terminal)


# ---------------------------------------------------------------- a reply's action output (act + verify)

def act(text: str, calls: list[dict[str, Any]] | None, declared: dict[str, list[str]], world: WorldLog,
        conv_uid: str, rebuilt: set[str], run: Any = None) -> Out:
    """ToolCallingReActAgent.act with native calling on (parallel off, no report state) and NativeToolCallAction.
    `run` stands for run_tool: the runner reads the reply once to plan the calls the engine runs (Fausth 0.7.7's
    `post_response` `call`) and once more, after they ran, with their outputs."""
    run = run or run_tool
    if not text.strip() and not calls:
        return Out(False, EMPTY_REPLY)
    if not calls:
        steps = parse_current_step(text)
        if not steps or not all(st.action for st in steps):
            return Out(False, NO_STEP)
        return act_text(text, steps[0], declared, world, conv_uid, rebuilt, run)
    specs, intentions, thoughts = [], [], []
    for c in calls:
        name = c["name"]
        raw = c["arguments"] or "{}"
        try:
            args = json.loads(raw)
        except ValueError:
            args = {}
        if not isinstance(args, dict):
            args = {}
        intention = args.pop("intention", None) or args.pop("intent", None)
        if intention:
            intentions.append(str(intention))
        thought = args.pop("thought", None)
        if thought:
            thoughts.append(py_str(thought))
        specs.append((name, args))
    if len(specs) == 1:
        name, args = specs[0]
        out = run(name, args, declared, world, conv_uid, rebuilt)
        out.action = name
    else:
        outs = [run(n, a, declared, world, conv_uid, rebuilt) for n, a in specs]
        for (n, _), o in zip(specs, outs):
            o.action = n
        results = [{"name": n, "call_id": c.get("id"), "success": o.success, "content": o.content,
                    "observation": o.observations, "terminate": o.terminate,
                    "persisted_path": None} for (n, _), o, c in zip(specs, outs, calls)]
        out = Out(all(o.success for o in outs), "\n\n".join(o.content for o in outs),
                  json.dumps(results, ensure_ascii=False), action=", ".join(n for n, _ in specs),
                  action_input=json.dumps([a for _, a in specs], ensure_ascii=False),
                  terminate=True if any(o.terminate is True for o in outs) else None)
    if thoughts:
        out.thoughts = "\n".join(thoughts)
    elif text:
        out.thoughts = text
    return out


def py_str(v: Any) -> str:
    return v if isinstance(v, str) else py_repr(v)


# ---------------------------------------------------------------- the text ReAct path (a reply without native calls)

@dataclass
class Step:
    thought: str | None = None
    action: str | None = None
    action_input: Any = None


def _line(prefix: str) -> str:
    return rf"^[ \t]*{re.escape(prefix)}\s*"


_TH, _PH, _AI, _AR, _AC, _IN, _OB = (_line(x) for x in ("Thought:", "Phase:", "Action Intention:", "Action Reason:",
                                                        "Action:", "Action Input:", "Observation:"))
_LABELS = re.compile(r"(?m)^([ \t]*)\*\*(Thought|Phase|Action Intention|Action Reason|Action|Action Input|"
                     r"Observation)\*\*:(?=\s|$)")
_XML_CALL = re.compile(r"^[ \t]*<(?P<tool>[A-Za-z][\w.-]*)>\s*", re.MULTILINE)


def parse_current_step(text: str) -> list[Step]:
    """ReActOutputParser.parse_current_step for texts without the forms the copy doesn't port (markdown fences, the
    `**Label**:` emphasis, leaked tool-call protocols and special tokens, XML-shaped calls, `Arguments:`, vis-thinking
    blocks): those raise Unported."""
    if not text:
        return []
    if ("```" in text or "~~~" in text or "<|" in text or "Arguments" in text or _LABELS.search(text)
            or _XML_CALL.search(text)):
        raise Unported("a reply without native calls in a form DB-GPT's ReAct parser rewrites")
    text = text.strip()
    starts = [m.start() for m in re.finditer(_TH, text, re.MULTILINE)]
    if not starts:
        acts = list(re.finditer(_AC, text, re.MULTILINE))
        if not acts:
            return []
        spans = [(0 if i == 0 else acts[i - 1].end(), acts[i + 1].start() if i < len(acts) - 1 else len(text))
                 for i in range(len(acts))]
    else:
        spans = [(st, starts[i + 1] if i < len(starts) - 1 else len(text)) for i, st in enumerate(starts)]
    steps = [st for st in (_parse_step(text[a:b].strip()) for a, b in spans) if st]
    if len(steps) <= 1:
        return steps
    return [next((st for st in steps if st.action), steps[0])]


def _parse_step(t: str) -> Step | None:
    f = re.DOTALL | re.MULTILINE
    thought = action = action_input = None
    m = re.search(rf"{_TH}(.*?)(?={_PH}|{_AI}|{_AR}|{_AC}|{_OB}|\Z)", t, f)
    if m:
        thought = m.group(1).strip()
    m = re.search(rf"{_AC}(.*?)(?={_IN}|{_OB}|\Z)", t, f)
    if m:
        action = m.group(1).strip()
    m = re.search(rf"{_IN}(.*?)(?={_AC}|{_OB}|{_TH}|\Z)", t, f)
    if m:
        s = m.group(1).strip()
        action_input = s
        if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
            try:
                action_input = json.loads(s)
            except ValueError:
                pass
    if thought or action:
        return Step(thought, action, action_input)
    return None


def act_text(text: str, step: Step, declared: dict[str, list[str]] | None = None, world: WorldLog | None = None,
             conv_uid: str = "", rebuilt: set[str] | None = None, run: Any = None) -> Out:
    """A step in the reply's text: NativeToolCallAction runs it as a text ReAct action (ReActAction.run, _do_run),
    then Terminate's own parse_action takes over when the action is terminate (its output is the turn's)."""
    if step.action and "," in step.action and isinstance(step.action_input, list):
        raise Unported("a textual batch of calls (`Action: a, b`)")
    if not step.action or step.action.lower() != "terminate":
        return react_action(step, declared or {}, world, conv_uid, rebuilt if rebuilt is not None else set(), run)
    content = step.action_input
    if isinstance(content, str) and content.lstrip().startswith("{"):
        try:
            parsed = json.loads(content)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict) and any(k in parsed for k in ("output", "result", "final_answer")):
            content = parsed
    if isinstance(content, dict):
        content = next((content[k] for k in ("output", "result", "final_answer") if k in content), None)
    if not isinstance(content, str) or not content.strip() or content.strip() in ("...", "…"):
        return Out(False, TERMINATE_EMPTY, terminate=False)
    return Out(True, content, None, terminate=True)


def verify(out: Out) -> tuple[bool, str | None]:
    """ConversableAgent.verify (no review, no correctness check)."""
    if not out.success:
        return False, out.content
    if not out.content or len(out.content.strip()) < 1:
        return False, EMPTY_RESULT
    return True, None


# ---------------------------------------------------------------- memory

@dataclass
class Memory:
    """The agent's ShortTermMemory(buffer_size=5) of structured fragments and the op snapshots' steps."""
    conv_uid: str
    fragments: list[dict[str, Any]] = field(default_factory=list)
    size: int = 5

    def write(self, question: str, text: str, out: Out, check: bool, reason: str | None, counter: int) -> None:
        thought = out.thoughts or text
        observation = reason if reason else out.observations
        m: dict[str, Any] = {"thought": thought, "action": out.action, "observation": observation}
        if out.action_input:
            m["action_input"] = out.action_input
        if counter == 0:
            m["question"] = question
        snapshot = None
        if check and out.action:
            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in out.action)
            snapshot = f"{SNAPSHOT_DIR}/{self.conv_uid}/step_{counter + 1:03d}_{safe}.json"
        m["_snapshot"] = snapshot
        self.fragments.append(m)
        if len(self.fragments) > self.size:
            self.fragments = self.fragments[len(self.fragments) - self.size:]

    def messages(self) -> list[dict[str, str]]:
        """read_memories: each fragment as [user Question], assistant Thought/Phase/Action/Action Input, [user
        Observation with the snapshot's path]."""
        out = []
        for m in self.fragments:
            if m.get("question"):
                out.append({"role": "user", "text": f"Question: {m['question']}"})
            ai = []
            if m.get("thought"):
                ai.append(f"Thought: {m['thought']}")
            if m.get("action"):
                ai.append(f"Action: {m['action']}")
            if m.get("action_input"):
                ai.append(f"Action Input: {m['action_input']}")
            out.append({"role": "assistant", "text": "\n".join(ai)})
            obs = m.get("observation")
            if obs:
                suffix = ""
                if "<persisted-output>" not in obs and m["_snapshot"]:
                    suffix = f"\n[Full detail available at: {m['_snapshot']}]"
                out.append({"role": "user", "text": f"Observation: {obs}{suffix}"})
        return out


# ---------------------------------------------------------------- the datasource summaries' embedding texts

SUMMARY_TEMPLATE = "table_name: {table_name}\r\ntable_comment: {table_comment}\r\nindex_keys: {index_keys}\r\n"
SEPARATOR = "--table-field-separator--"
COLUMN_SEPARATOR = ",\r\n    "
MODEL_DIMENSION = 512          # embedding_model_max_seq_len's default
CHUNKS_ONCE = 10               # IndexStoreBase's max_chunks_once_load default (one thread)


def split_columns(columns: list[str], dim: int = MODEL_DIMENSION) -> list[str]:
    """rdbms_db_summary._split_columns_str."""
    result, cur, length = [], "", 0
    for s in columns:
        n = len(s)
        if length + n > dim:
            result.append(cur.strip())
            cur, length = s, n
        else:
            cur = cur + COLUMN_SEPARATOR + s if cur else s
            length += n + 1
    if cur:
        result.append(cur.strip())
    return result


def table_summary(table: str, columns: list[dict[str, Any]], indexes: list[Any], comment: Any) -> tuple[str, bool]:
    """_parse_table_summary_with_metadata: the text and whether its columns were split."""
    cols = []
    for c in columns:
        if "type" not in c:
            raise Unported(f"a column without a type ({table}.{c['name']})")
        d = f'"{c["name"]}" {c["type"].upper()}'
        if c.get("comment") and c["comment"] != "None":
            d += f' COMMENT "{c["comment"]}"'
        cols.append(d)
    parts = split_columns(cols)
    keys = []
    for ix in indexes:
        if isinstance(ix, list):   # a (name, creation command) tuple
            raise Unported("tuple-shaped index metadata")
        keys.append(f"{ix['name']}(`{', '.join(ix['column_names'])}`) ")
    tc = comment.get("text") if isinstance(comment, dict) else ""
    text = SUMMARY_TEMPLATE.format(table_name=table, table_comment=tc if tc is not None else "None",
                                   index_keys=", ".join(keys))
    return text + f"\n{SEPARATOR}\n{COLUMN_SEPARATOR.join(parts)}", len(parts) > 1


def summary_inputs(world: WorldLog, db: str) -> list[list[str]]:
    """The embedding requests' inputs for one database (the connector's file name): RDBTextSplitter's chunks, field
    chunks first (field store), then table chunks, in groups of ten."""
    es = [e for e in world.entries if e["kind"] == "db" and e.get("db") == db]
    # DB-GPT reads the tables twice (the summary client, then the assembler's knowledge, which is embedded): each
    # pass is get_table_names and each table's columns, indexes and comment; the copy builds the texts of every pass
    # and requires them to agree.
    passes: list[list[dict[str, Any]]] = []
    for e in es:
        if e["call"] == "get_table_names":
            passes.append([])
            world.used.add(e["seq"])
        elif e["call"] == "get_columns" and passes:
            passes[-1].append(e)
    passes = [p for p in passes if p]
    if not passes:
        raise World(f"the world log has no get_columns for {db}")
    results = [summary_pass(world, es, p) for p in passes]
    if any(r != results[-1] for r in results):
        raise World(f"the summary passes of {db} read different tables")
    tables, fields = results[-1]
    groups = lambda xs: [xs[i:i + CHUNKS_ONCE] for i in range(0, len(xs), CHUNKS_ONCE)]  # noqa: E731
    return groups(fields) + groups(tables)


def summary_pass(world: WorldLog, es: list[dict[str, Any]], cols: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    tables, fields = [], []
    for c in cols:
        t = c["args"][0]
        after = [e for e in es if e["seq"] > c["seq"]]
        ix = next((e for e in after if e["call"] == "get_indexes" and e["args"] == [t]), None)
        cm = next((e for e in after if e["call"] == "get_table_comment" and e["args"] == [t]), None)
        if ix is None or cm is None or "error" in ix or "error" in c:
            raise Unported(f"the summary of table {t}: a read missing or raising")
        for e in (c, ix, cm):
            world.used.add(e["seq"])
        text, separated = table_summary(t, c["result"], ix["result"], cm.get("result") if "error" not in cm else None)
        if separated:
            head, rest = text.split(SEPARATOR)[0], text.split(SEPARATOR)[1]
            tables.append(head)
            fields += rest.split(COLUMN_SEPARATOR)
        else:
            tables.append(text)
    return tables, fields


def react_action(step: Step, declared: dict[str, list[str]], world: WorldLog | None, conv_uid: str,
                 rebuilt: set[str], run: Any = None) -> Out:
    """ReActAction._do_run and run's bookkeeping for a text step whose input is absent or a JSON object (a string
    input goes through parse_or_raise_error and the fallback argument guesses: not rebuilt)."""
    if world is None:
        raise Unported("a text ReAct action without a world")
    ai = step.action_input
    if ai is None or ai == "":
        args: dict[str, Any] = {}
    elif isinstance(ai, dict):
        args = dict(ai)   # run_tool's parse_execute_args: None for the @tool functions, the args stay
    else:
        raise Unported(f"a text ReAct action with a {type(ai).__name__} input")
    out = (run or run_tool)(step.action or "", args, declared, world, conv_uid, rebuilt)
    out.action = step.action
    if step.thought:
        out.thoughts = step.thought
    if isinstance(ai, dict):
        out.action_input = json.dumps(ai, ensure_ascii=False)
    return out
