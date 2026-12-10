"""The ports against Vanna's own code and the libraries it runs on (run with Vanna's Python, checks/vanna-python.sh).

    <vanna python> -I port_check.py

1. harness.yaml's prompt (DATE filled) and tools are what DefaultSystemPromptBuilder and the ToolRegistry make for the
   notebook's admin user, byte for byte (the tools as OpenAILlmService writes them);
2. tools.to_csv and tools.csv_shape against pandas 3.0.0 (DataFrame(records).to_csv(index=False), read_csv's shape)
   on 3,000 random result sets of what sqlite3 returns, and dict_rows against sqlite3.Row's dict();
3. tools.validate against pydantic 2.12.5 (the four argument models) on 2,000 random argument objects;
4. Tools.search against DemoAgentMemory on 300 random memories and questions;
5. Tools._resolve against LocalFileSystem._resolve_path on 200 paths.
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import asyncio
import io
import json
import random
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
sys.path.insert(0, str(ENTRY))

import pandas as pd  # noqa: E402
import yaml  # noqa: E402

import tools as T  # noqa: E402

fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


# 1. prompt and tools
from vanna.core.registry import ToolRegistry  # noqa: E402
from vanna.core.system_prompt.default import DefaultSystemPromptBuilder  # noqa: E402
from vanna.core.user import User  # noqa: E402
from vanna.integrations.sqlite import SqliteRunner  # noqa: E402
from vanna.tools import RunSqlTool, VisualizeDataTool  # noqa: E402
from vanna.tools.agent_memory import SaveQuestionToolArgsTool, SearchSavedCorrectToolUsesTool  # noqa: E402
from vanna.integrations.local.agent_memory import DemoAgentMemory  # noqa: E402
from vanna.integrations.local.file_system import LocalFileSystem  # noqa: E402
from vanna.core.tool import ToolContext  # noqa: E402
from vanna.capabilities.sql_runner import RunSqlToolArgs  # noqa: E402
from vanna.tools.visualize_data import VisualizeDataArgs  # noqa: E402
from vanna.tools.agent_memory import SaveQuestionToolArgsParams, SearchSavedCorrectToolUsesParams  # noqa: E402

reg = ToolRegistry()
reg.register_local_tool(RunSqlTool(sql_runner=SqliteRunner(database_path="x")), access_groups=['admin', 'user'])
reg.register_local_tool(VisualizeDataTool(), access_groups=['admin', 'user'])
reg.register_local_tool(SaveQuestionToolArgsTool(), access_groups=['admin'])
reg.register_local_tool(SearchSavedCorrectToolUsesTool(), access_groups=['admin', 'user'])
admin = User(id="admin1", email="admin@example.com", group_memberships=['admin'])
schemas = asyncio.run(reg.get_schemas(admin))
prompt = asyncio.run(DefaultSystemPromptBuilder().build_system_prompt(admin, schemas))
h = yaml.safe_load((ENTRY / "harness.yaml").read_text())
today = datetime.now().strftime("%Y-%m-%d")
ok("prompt = DefaultSystemPromptBuilder's (DATE filled)", h["prompt"].replace("${DATE}", today) == prompt)
theirs = [{"type": "function", "function": {"name": s.name, "description": s.description, "parameters": s.parameters}}
          for s in schemas]
mine = [{"type": "function", "function": {"name": n, "description": t["description"], "parameters": t["input"]}}
        for n, t in h["tools"].items()]
ok("tools = the registry's schemas, in its order, same bytes",
   json.dumps(mine, ensure_ascii=False, separators=(",", ":")) == json.dumps(theirs, ensure_ascii=False, separators=(",", ":")))

# 2. CSV
rng = random.Random(2)
WORDS = ["a", "b,c", 'q"uote', "line\nbreak", "", " sp ", "é", "🍎", "NaN", "None", "1", "-0", "x\ry", "\t"]


def value(kind: str):
    if rng.random() < 0.2:
        return None
    if kind == "int":
        return rng.choice([0, 1, -1, 7, 2**62, 2**63 - 1, -2**63, rng.randint(-10**6, 10**6)])
    if kind == "float":
        return rng.choice([0.0, -0.0, 0.1, 1.0, 2.5, 1e16, 1e-5, 123456789.123, 1e300, float("inf"), rng.uniform(-1e6, 1e6)])
    if kind == "str":
        return rng.choice(WORDS) + (rng.choice(WORDS) if rng.random() < 0.3 else "")
    if kind == "bytes":
        return bytes(rng.randrange(256) for _ in range(rng.randint(0, 4)))
    return value(rng.choice(["int", "float", "str"]))


bad = []
for n in range(3000):
    ncol = rng.randint(1, 4)
    kinds = [rng.choice(["int", "float", "str", "bytes", "mixed", "int", "float", "str"]) for _ in range(ncol)]
    names = [rng.choice(["a", "b", "A", "name", "x,y", 'q"', "é"]) for _ in range(ncol)]
    rows = [[value(k) for k in kinds] for _ in range(rng.randint(1, 5))]
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    cols = ", ".join(f'? AS "{c.replace(chr(34), chr(34) * 2)}"' for c in names)
    sel = " UNION ALL ".join(f"SELECT {cols}" for _ in rows)
    flat = [x for r in rows for x in r]
    try:
        got = con.execute(sel, flat).fetchall()
    except (sqlite3.Error, OverflowError):
        continue
    theirs_df = pd.DataFrame([dict(r) for r in got])
    theirs_csv = theirs_df.to_csv(index=False)
    keys, records = T.dict_rows([d[0] for d in con.execute(sel, flat).description], [list(tuple(r)) for r in got])
    mine_csv = T.to_csv(keys, records)
    shape = pd.read_csv(io.StringIO(theirs_csv)).shape
    if mine_csv != theirs_csv or T.csv_shape(mine_csv) != shape:
        bad.append((rows, names, theirs_csv, mine_csv))
ok("to_csv, dict_rows, csv_shape = pandas 3.0.0 and sqlite3.Row (3,000 result sets)", not bad,
   repr(bad[:1])[:400])

# 3. pydantic
MODELS = {"run_sql": RunSqlToolArgs, "visualize_data": VisualizeDataArgs,
          "save_question_tool_args": SaveQuestionToolArgsParams,
          "search_saved_correct_tool_uses": SearchSavedCorrectToolUsesParams}
VALS = [None, True, False, 0, 1, -3, 2.5, 3.0, 1e20, "", "x", "5", " 7 ", "2.5", "abc", "1e3", "inf", [], [1], {},
        {"k": "v"}, "é" * 40, "long " * 30]
bad = []
for n in range(2000):
    tool = rng.choice(list(MODELS))
    fields = [f for f, *_ in T.MODELS[tool][1]] + ["extra", "_raw", "args"]
    args = {f: rng.choice(VALS) for f in fields if rng.random() < 0.6}
    try:
        theirs = ("ok", MODELS[tool].model_validate(args).model_dump())
    except Exception as e:  # noqa: BLE001
        theirs = ("err", str(e))
    v, err = T.validate(tool, args)
    mine = ("ok", v) if v is not None else ("err", err)
    if repr(mine) != repr(theirs):
        bad.append((tool, args, theirs, mine))
ok("validate = pydantic 2.12.5's model_validate and its error text (2,000 argument objects)", not bad,
   repr(bad[:1])[:500])

# 4. memory
ctx = ToolContext(user=admin, conversation_id="c", request_id="r", agent_memory=DemoAgentMemory())
QS = ["How many heroes?", "how many  HEROES are there", "Which item is the most expensive?", "most expensive item",
      "Count the molecules", "How many of the molecules are carcinogenic?", "", "   ", "a b c", "c b a"]
bad = []
for n in range(300):
    mem, mine = DemoAgentMemory(max_items=1000), T.Memory()
    for _ in range(rng.randint(0, 6)):
        q, tn, a = rng.choice(QS), rng.choice(["run_sql", "visualize_data"]), {"sql": rng.choice(["x", "y"])}
        asyncio.run(mem.save_tool_usage(question=q, tool_name=tn, args=a, context=ctx))
        mine.save(q, tn, a)
    q, lim, th, flt = rng.choice(QS), rng.choice([1, 2, 10]), rng.choice([0.1, 0.5, 0.7, 0.9]), rng.choice([None, "run_sql"])
    theirs = [(r.memory.question, r.memory.tool_name, r.memory.args, r.similarity_score) for r in
              asyncio.run(mem.search_similar_usage(question=q, context=ctx, limit=lim, similarity_threshold=th,
                                                   tool_name_filter=flt))]
    got = [(m["question"], m["tool_name"], m["args"], s) for m, s in mine.search(q, lim, th, flt)]
    if got != theirs:
        bad.append((q, theirs, got))
ok("Memory.search = DemoAgentMemory.search_similar_usage (300 memories and questions)", not bad, repr(bad[:1])[:300])

# 5. paths
with tempfile.TemporaryDirectory() as tmp:
    fs = LocalFileSystem(working_directory=tmp)
    ud = fs._get_user_directory(ctx)
    (ud / "f.csv").write_text("a\n1\n")
    PATHS = ["f.csv", "./f.csv", "a/../f.csv", "../f.csv", "../../etc/passwd", "/etc/passwd", ".", "", "x/../..",
             "sub/f.csv", ud.name + "/f.csv", "..", "f.csv/", "./"]
    bad = []
    for p in PATHS:
        try:
            r = fs._resolve_path(p, ctx)
            theirs = "dir" if r.resolve() == ud.resolve() else str(r.resolve().relative_to(ud.resolve()))
        except PermissionError as e:
            theirs = "perm: " + str(e)
        try:
            m = T.Tools._resolve(p)
            mine = "dir" if m == "" else m
        except PermissionError as e:
            mine = "perm: " + str(e)
        if mine != theirs:
            bad.append((p, theirs, mine))
    ok("Tools._resolve = LocalFileSystem._resolve_path", not bad, repr(bad)[:300])

print("ALL OK" if not fails else f"FAILED: {', '.join(fails)}")
sys.exit(1 if fails else 0)
