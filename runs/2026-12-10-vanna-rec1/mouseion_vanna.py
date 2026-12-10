"""Vanna 2.0.2 as its quickstart notebook builds it (notebooks/quickstart.ipynb at tag v2.0.2), headless, plus
Mouseion's world log.

    python mouseion_vanna.py <task name>          # reads /tasks/tasks.json, runs the task's questions

The agent is the notebook's, cell for cell: a ToolRegistry with RunSqlTool(SqliteRunner(<the task's database>)) and
VisualizeDataTool for groups admin and user, SaveQuestionToolArgsTool for admin, SearchSavedCorrectToolUsesTool for
admin and user, DemoAgentMemory(max_items=1000), the notebook's SimpleUserResolver, AgentConfig() (streaming, 10 tool
iterations), and the LLM service the survey names: OpenAILlmService(model=…, api_key=…, base_url=…) (the notebook's
cell uses AnthropicLlmService; Vanna's configure page offers OpenAI the same way). The notebook then serves the agent
with VannaFastAPIServer; here the server is left out and each question goes to Agent.send_message as the server's
chat handler would send it, from the notebook's admin user (cookie vanna_email=admin@example.com), in a new
conversation (conversation_id None). A task with two questions asks them one after the other in one process: the
same agent, the same DemoAgentMemory, the same file folder, as two chats with one server.

Model: $MOUSEION_MODEL. Base URL and key: $OPENAI_BASE_URL and $OPENAI_API_KEY (passed to OpenAILlmService as
base_url and api_key; in the sandbox the key is a placeholder and the base URL is the key forwarder).

The database is copied from /tasks/<db>/<db>.sqlite to the working directory first, so a model's INSERT or DELETE
changes only this trial's copy.

Observers (none changes an argument, a return value or the order of anything Vanna does; none touches the model's
requests). One JSON line per event to $MOUSEION_WORLD_LOG (default mouseion-world.jsonl in the working directory):

  {"kind": "start", ...}       argv, Python, package versions, the task, the database's sha256
  {"kind": "question", "n": i, "text": ..., "date": "YYYY-MM-DD"}
                               before each Agent.send_message: the message and today's date as the system prompt
                               builder will write it (datetime.now().strftime("%Y-%m-%d"))
  {"kind": "sql", "sql": ..., "error": {"type", "text"} | absent, "columns": [...] | absent, "rows": [[...]] | absent,
   "rowcount": n | absent}
                               each connection SqliteRunner.run_sql opens, written when it closes: what sqlite3
                               answered (cursor.execute's exception, cursor.description's names, fetchall's rows as
                               lists, cursor.rowcount as read). The raw world: everything from the rows on (dict
                               rows, the DataFrame, the CSV, the 1,000-character cut, the texts) is Vanna's own code
                               and the copy rebuilds it. Values: JSON; a BLOB as {"$bytes": base64}
  {"kind": "uuid4", "value": ...}
                               each uuid.uuid4() RunSqlTool draws (its CSV file name, query_results_<first 8>.csv)
  {"kind": "chart", "error": {"type", "text"} | absent}
                               each PlotlyChartGenerator.generate_chart: whether the chart came out or which exception
                               it raised. The chart never reaches the model; only VisualizeDataTool's row and column
                               counts or the error text do (research/vanna-versions/world.md)
  {"kind": "answer", "n": i, "components": [...]}
                               after each question: the simple texts of the UI components Vanna yielded (for reading)
  {"kind": "end", "error": ...}
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
import traceback
import types
import uuid
from datetime import datetime
from pathlib import Path

LOG = Path(os.environ.get("MOUSEION_WORLD_LOG", "mouseion-world.jsonl"))
TASKS = Path(os.environ.get("MOUSEION_TASKS", "/tasks"))


def _write(entry: dict) -> None:
    entry = {"ts": time.time(), **entry}
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _value(v):
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"$bytes": base64.b64encode(bytes(v)).decode()}
    return v


def _err(e: BaseException) -> dict:
    return {"type": type(e).__name__, "text": str(e)}


# ---------------------------------------------------------------- sqlite3, as SqliteRunner.run_sql sees it

class _Cursor:
    def __init__(self, cur: sqlite3.Cursor, entry: dict) -> None:
        self._cur, self._entry = cur, entry

    def execute(self, sql, *a):
        self._entry["sql"] = sql
        try:
            return self._cur.execute(sql, *a)
        except BaseException as e:
            self._entry["error"] = _err(e)
            raise
        finally:
            d = self._cur.description
            if d is not None:
                self._entry["columns"] = [c[0] for c in d]

    def fetchall(self):
        try:
            rows = self._cur.fetchall()
        except BaseException as e:
            self._entry["fetch_error"] = _err(e)
            raise
        self._entry["rows"] = [[_value(x) for x in tuple(r)] for r in rows]
        return rows

    @property
    def rowcount(self):
        n = self._cur.rowcount
        self._entry["rowcount"] = n
        return n

    @property
    def description(self):
        return self._cur.description

    def close(self):
        return self._cur.close()


class _Connection:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._entry: dict = {"kind": "sql"}

    @property
    def row_factory(self):
        return self._conn.row_factory

    @row_factory.setter
    def row_factory(self, f):
        self._conn.row_factory = f

    def cursor(self):
        return _Cursor(self._conn.cursor(), self._entry)

    def commit(self):
        try:
            return self._conn.commit()
        except BaseException as e:
            self._entry["commit_error"] = _err(e)
            raise

    def close(self):
        try:
            return self._conn.close()
        finally:
            _write(self._entry)


def _observe() -> None:
    import vanna.integrations.sqlite.sql_runner as sr
    import vanna.tools.run_sql as rs
    from vanna.integrations.plotly import chart_generator as cg

    shim = types.SimpleNamespace(**{k: getattr(sqlite3, k) for k in dir(sqlite3) if not k.startswith("__")})
    shim.connect = lambda *a, **k: _Connection(sqlite3.connect(*a, **k))
    sr.sqlite3 = shim

    def uuid4():
        u = uuid.uuid4()
        _write({"kind": "uuid4", "value": str(u)})
        return u
    rs.uuid = types.SimpleNamespace(uuid4=uuid4, UUID=uuid.UUID)

    original = cg.PlotlyChartGenerator.generate_chart

    def generate_chart(self, df, title="Chart"):
        try:
            out = original(self, df, title)
        except BaseException as e:
            _write({"kind": "chart", "error": _err(e)})
            raise
        _write({"kind": "chart"})
        return out
    cg.PlotlyChartGenerator.generate_chart = generate_chart


# ---------------------------------------------------------------- the notebook's agent

def build(db_path: str, model: str):
    from vanna import Agent, AgentConfig
    from vanna.core.registry import ToolRegistry
    from vanna.core.user import UserResolver, User, RequestContext
    from vanna.integrations.openai import OpenAILlmService
    from vanna.tools import RunSqlTool, VisualizeDataTool
    from vanna.integrations.sqlite import SqliteRunner
    from vanna.tools.agent_memory import SaveQuestionToolArgsTool, SearchSavedCorrectToolUsesTool
    from vanna.integrations.local.agent_memory import DemoAgentMemory

    class SimpleUserResolver(UserResolver):
        async def resolve_user(self, request_context: RequestContext) -> User:
            # In production, validate cookies/JWTs here
            user_email = request_context.get_cookie('vanna_email')
            if not user_email:
                raise ValueError("Missing 'vanna_email' cookie for user identification")

            print(f"Resolving user for email: {user_email}")

            if user_email == "admin@example.com":
                return User(id="admin1", email=user_email, group_memberships=['admin'])

            return User(id="user1", email=user_email, group_memberships=['user'])

    tools = ToolRegistry()
    tools.register_local_tool(RunSqlTool(sql_runner=SqliteRunner(database_path=db_path)), access_groups=['admin', 'user'])
    tools.register_local_tool(VisualizeDataTool(), access_groups=['admin', 'user'])
    agent_memory = DemoAgentMemory(max_items=1000)
    tools.register_local_tool(SaveQuestionToolArgsTool(), access_groups=['admin'])
    tools.register_local_tool(SearchSavedCorrectToolUsesTool(), access_groups=['admin', 'user'])

    llm = OpenAILlmService(model=model, api_key=os.environ.get("OPENAI_API_KEY"),
                           base_url=os.environ.get("OPENAI_BASE_URL"))
    agent = Agent(
        llm_service=llm,
        tool_registry=tools,
        user_resolver=SimpleUserResolver(),
        config=AgentConfig(),
        agent_memory=agent_memory,
    )
    return agent, RequestContext


def versions() -> dict:
    from importlib.metadata import version
    return {p: version(p) for p in ("vanna", "openai", "httpx", "pandas", "numpy", "pydantic", "pydantic_core",
                                    "plotly")}


async def ask(agent, RequestContext, questions: list[str]) -> None:
    for n, q in enumerate(questions):
        _write({"kind": "question", "n": n, "text": q, "date": datetime.now().strftime("%Y-%m-%d")})
        texts = []
        rc = RequestContext(cookies={"vanna_email": "admin@example.com"})
        async for component in agent.send_message(rc, q):
            s = getattr(component, "simple_component", None)
            t = getattr(s, "text", None) if s is not None else None
            if t:
                texts.append(t)
                print(f"[q{n}] {t}", flush=True)
        _write({"kind": "answer", "n": n, "components": texts})


def main(argv: list[str]) -> int:
    name = argv[0]
    task = next(t for t in json.loads((TASKS / "tasks.json").read_text()) if t["name"] == name)
    db = task["db_id"]
    src = TASKS / db / f"{db}.sqlite"
    dst = Path.cwd() / f"{db}.sqlite"
    shutil.copyfile(src, dst)
    model = os.environ["MOUSEION_MODEL"]
    _write({"kind": "start", "argv": argv, "python": sys.version, "versions": versions(), "task": task,
            "model": model, "cwd": str(Path.cwd()), "db_sha256": hashlib.sha256(dst.read_bytes()).hexdigest()})
    _observe()
    error = None
    try:
        agent, RequestContext = build(str(dst), model)
        asyncio.run(ask(agent, RequestContext, task["messages"]))
    except BaseException as e:  # noqa: BLE001
        error = traceback.format_exc()
        print(error, file=sys.stderr)
    _write({"kind": "end", "error": error})
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
