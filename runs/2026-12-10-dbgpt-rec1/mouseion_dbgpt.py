"""Mouseion launcher for DB-GPT 0.8.3 (recording run 1): the webserver as `dbgpt start webserver --profile openai`
starts it, in this process, with observers that write the world log; then the questions of one task through the web
UI's own request (`POST /api/v1/chat/react-agent`, the home page's body: web/pages/index.tsx).

    python /opt/mouseion/mouseion_dbgpt.py <task>          # in the trial container (record-dbgpt.sh)

Environment: OPENAI_BASE_URL (the trial's base URL, the key forwarder), OPENAI_API_KEY (a placeholder), MOUSEION_MODEL,
MOUSEION_WORLD_LOG (the world log), MOUSEION_OUT (SSE streams and the launcher's notes; default /out).

What it does, in order (research/dbgpt-versions/README.md "How it runs"):
1. The profile config: `dbgpt setup --profile openai --yes` wrote ~/.dbgpt/configs/openai.toml at image build; the
   launcher sets the four values a user edits there (model name, api_base, api_key; the embedding model's name and
   api_url, OpenRouter's `openai/text-embedding-3-small`), nothing else.
2. Observers (installed before DB-GPT is imported), each a JSON line in the world log with `seq`:
   - `uuid`: every uuid.uuid4() draw (hex) and its caller (artifact ids, sub-agent ids, file names);
   - `db`: the datasource layer's answers (the database's side of the cut; the agent's own code begins at the
     connector's caller): get_table_names, get_table_info_no_throw, get_indexes, query_ex (columns and rows, each
     cell tagged so str() can be rebuilt; or the exception), run;
   - `python`: code_interpreter's subprocess (`_run_python_file`: return code, stdout, stderr as text);
   - `tool`: every tool's arguments and returned text as the agent's ToolPack hands it back (the harness side, kept
     for diagnosis; the rebuild makes these from the raw answers above);
   - `question`: each question's text, conv_uid and start time; `embedding`: the datasource summary's embedding done;
   - `launcher`: what the launcher did (datasource registered, a `question` tool call rejected, the end).
3. A client thread: waits for the server, registers the task's SQLite database as the UI's "add data source" does
   (`POST /api/v2/serve/datasources`), waits until the summary embedding (DB-GPT's own side request on registration)
   is done, then asks each question (one conversation per task; the `memory` task asks two in it) and keeps each SSE
   stream (`sse-<i>.txt`). A `question.asked` event (the agent's `question` tool waits for the user) is rejected at
   once, as a user dismissing it. After the last stream, 10 s for late side requests, then the process ends.
"""
from __future__ import annotations

import inspect
import json
import os
import sys
import threading
import time
import uuid as _uuid
from pathlib import Path

WORLD = os.environ.get("MOUSEION_WORLD_LOG", "/out/mouseion-world.jsonl")
OUT = Path(os.environ.get("MOUSEION_OUT", "/out"))
LOCK = threading.Lock()
SEQ = [0]
EMBED_DONE = threading.Event()
EMBED_FOR = [""]  # the task's database: its summary embedding is the one waited for
PORT = int(os.environ.get("MOUSEION_PORT", "5670"))


def log(kind: str, **kw) -> None:
    with LOCK:
        SEQ[0] += 1
        line = json.dumps({"seq": SEQ[0], "ts": time.time(), "kind": kind, **kw}, ensure_ascii=False)
        with open(WORLD, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def cell(v):
    """A database value, tagged so that str(v) and type can be rebuilt exactly."""
    if v is None or isinstance(v, bool) or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        return {"float": repr(v)}
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"bytes": bytes(v).hex()}
    return {"type": type(v).__name__, "str": str(v)}


def rows_out(rows):
    if rows is None:
        return None
    return [[cell(c) for c in r] for r in rows]


# --- uuid4 draws (before DB-GPT is imported, so `from uuid import uuid4` binds the wrapper) ---
_real_uuid4 = _uuid.uuid4


def _uuid4():
    u = _real_uuid4()
    f = inspect.currentframe().f_back
    caller = f"{f.f_globals.get('__name__')}.{f.f_code.co_name}:{f.f_lineno}" if f else "?"
    log("uuid", hex=u.hex, caller=caller)
    return u


_uuid.uuid4 = _uuid4


def install_observers() -> None:
    from dbgpt.datasource.rdbms.base import RDBMSConnector
    from dbgpt_ext.datasource.rdbms.conn_sqlite import SQLiteConnector

    def wrap(cls, name, enc):
        orig = getattr(cls, name)

        def w(self, *a, **k):
            try:
                db = os.path.basename(str(self._engine.url.database or ""))
            except Exception:  # noqa: BLE001
                db = "?"
            try:
                r = orig(self, *a, **k)
            except BaseException as e:  # noqa: BLE001 (logged and raised again)
                log("db", call=name, db=db, args=[str(x) for x in a], error_type=type(e).__name__, error=str(e))
                raise
            log("db", call=name, db=db, args=[str(x) for x in a], result=enc(r))
            return r
        w.__wrapped__ = orig
        setattr(cls, name, w)

    wrap(RDBMSConnector, "get_table_names", lambda r: list(r))
    wrap(RDBMSConnector, "get_table_info_no_throw", lambda r: r)
    wrap(SQLiteConnector, "get_indexes", lambda r: r)
    wrap(RDBMSConnector, "query_ex", lambda r: {"columns": [str(c) for c in r[0]], "rows": rows_out(r[1])})
    wrap(RDBMSConnector, "run", lambda r: rows_out(r))
    # the datasource summary's raw answers (its embedding texts)
    wrap(RDBMSConnector, "get_columns",
         lambda r: [{**{x: str(y) for x, y in c.items() if x in ("name", "comment")},
                     **({"type": str(c["type"])} if "type" in c else {}), "keys": list(c)} for c in r])
    wrap(RDBMSConnector, "get_table_comment", lambda r: r if isinstance(r, (dict, str, type(None))) else str(r))

    from dbgpt_app.openapi.api_v1.tools import code_interpreter as ci
    orig_run = ci._run_python_file

    async def run_python_file(path, *a, **k):
        code = Path(path).read_text(encoding="utf-8", errors="replace")
        rc, out, err = await orig_run(path, *a, **k)
        log("python", file=os.path.basename(path), code=code, returncode=rc,
            stdout=(out or b"").decode("utf-8", "replace"), stderr=(err or b"").decode("utf-8", "replace"))
        return rc, out, err
    ci._run_python_file = run_python_file

    from dbgpt.agent.resource.tool.base import FunctionTool
    orig_exec = FunctionTool.async_execute

    async def async_execute(self, *a, **k):
        try:
            r = await orig_exec(self, *a, **k)
        except BaseException as e:  # noqa: BLE001
            log("tool", name=self.name, args={x: y for x, y in k.items() if x != "resource_name"},
                error_type=type(e).__name__, error=str(e))
            raise
        log("tool", name=self.name, args={x: y for x, y in k.items() if x != "resource_name"},
            result=r if isinstance(r, str) else {"type": type(r).__name__, "str": str(r)})
        return r
    FunctionTool.async_execute = async_execute
    orig_sync = FunctionTool.execute

    def execute(self, *a, **k):   # synchronous tools (ToolPack runs them in a thread)
        try:
            r = orig_sync(self, *a, **k)
        except BaseException as e:  # noqa: BLE001
            log("tool", name=self.name, args={x: y for x, y in k.items() if x != "resource_name"},
                error_type=type(e).__name__, error=str(e), sync=True)
            raise
        log("tool", name=self.name, args={x: y for x, y in k.items() if x != "resource_name"},
            result=r if isinstance(r, str) else {"type": type(r).__name__, "str": str(r)}, sync=True)
        return r
    FunctionTool.execute = execute

    from dbgpt_serve.datasource.service.db_summary_client import DBSummaryClient
    orig_embed = DBSummaryClient.db_summary_embedding

    def db_summary_embedding(self, *a, **k):
        try:
            return orig_embed(self, *a, **k)
        finally:
            log("embedding", call="db_summary_embedding", args=[str(x) for x in a])
            if a and str(a[0]) == EMBED_FOR[0]:
                EMBED_DONE.set()
    DBSummaryClient.db_summary_embedding = db_summary_embedding

    from dbgpt.agent.core.context.budget import ContextBudgetTracker
    orig_state = ContextBudgetTracker.get_state

    def get_state(self, token_count):
        r = orig_state(self, token_count)
        log("context", tokens=token_count, state=getattr(r, "value", str(r)),
            budget=self.config.effective_budget)
        return r
    ContextBudgetTracker.get_state = get_state


def write_config() -> None:
    cfg = Path.home() / ".dbgpt" / "configs" / "openai.toml"
    base = os.environ["OPENAI_BASE_URL"].rstrip("/")
    key = os.environ["OPENAI_API_KEY"]
    text = cfg.read_text()
    subs = [('name = "gpt-4o"', f'name = "{os.environ["MOUSEION_MODEL"]}"'),
            ('api_base = "https://api.openai.com/v1"', f'api_base = "{base}"'),
            ('name = "text-embedding-3-small"', 'name = "openai/text-embedding-3-small"'),
            ('api_url = "https://api.openai.com/v1/embeddings"', f'api_url = "{base}/embeddings"'),
            ('api_key = "sk-placeholder"', f'api_key = "{key}"')]
    for old, new in subs:
        if old not in text:
            raise SystemExit(f"config: {old!r} not found")
        text = text.replace(old, new)
    cfg.write_text(text)


def client(task: dict) -> None:
    try:
        _client(task)
    except BaseException as e:  # noqa: BLE001
        log("launcher", step="error", error_type=type(e).__name__, error=str(e))
        os._exit(3)


def _client(task: dict) -> None:
    import urllib.request

    def post(path: str, body: dict) -> str:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read().decode()

    import socket
    for _ in range(600):
        try:
            socket.create_connection(("127.0.0.1", PORT), 1).close()
            break
        except OSError:
            time.sleep(1)
    time.sleep(5)  # the model workers register after the port opens
    db = task["db_id"]
    EMBED_FOR[0] = db
    path = str(OUT / "work" / f"{db}.sqlite")
    ans = post("/api/v2/serve/datasources", {"db_type": "sqlite", "db_name": db, "db_path": path, "comment": ""})
    log("launcher", step="datasource", db=db, path=path, answer=ans)
    if not EMBED_DONE.wait(300):
        log("launcher", step="embedding wait timed out")
    conv = str(_real_uuid4())
    for i, q in enumerate(task["messages"]):
        body = {"conv_uid": conv, "chat_mode": "chat_react_agent", "model_name": os.environ["MOUSEION_MODEL"],
                "user_input": q, "temperature": 0.6, "max_new_tokens": 8000, "select_param": "",
                "ext_info": {"locale": "en", "database_name": db, "database_type": "sqlite"}}
        log("question", index=i, conv_uid=conv, text=q, start=time.time())
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/v1/chat/react-agent",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        final = None
        with urllib.request.urlopen(req, timeout=3600) as r, open(OUT / f"sse-{i}.txt", "w", encoding="utf-8") as f:
            for raw in r:
                line = raw.decode("utf-8", "replace")
                f.write(line)
                f.flush()
                if line.startswith("data:"):
                    try:
                        ev = json.loads(line[5:])
                    except ValueError:
                        continue
                    if isinstance(ev, dict) and ev.get("type") == "final":
                        final = ev.get("content")
                    if isinstance(ev, dict) and ev.get("type") == "question.asked":
                        rid = ev.get("request_id") or (ev.get("payload") or {}).get("request_id")
                        try:
                            a = post(f"/api/v1/chat/question/{rid}/reject", {})
                        except Exception as e:  # noqa: BLE001
                            a = f"error: {e}"
                        log("launcher", step="question rejected", request_id=rid, answer=a)
        log("launcher", step="answered", index=i, final=final)
    time.sleep(10)
    log("launcher", step="end")
    os._exit(0)


def main() -> None:
    task_name = sys.argv[1]
    tasks = {t["name"]: t for t in json.load(open(os.environ.get("MOUSEION_TASKS", "/opt/mouseion/tasks.json")))}
    task = tasks[task_name]
    (OUT / "work").mkdir(parents=True, exist_ok=True)
    src = Path(os.environ.get("MOUSEION_WORLD_DIR", "/tasks")) / task["db_id"] / f"{task['db_id']}.sqlite"
    dst = OUT / "work" / f"{task['db_id']}.sqlite"
    dst.write_bytes(src.read_bytes())
    write_config()
    install_observers()
    log("launcher", step="start", task=task_name, model=os.environ["MOUSEION_MODEL"])
    threading.Thread(target=client, args=(task,), daemon=True).start()
    from dbgpt.cli.cli_scripts import main as dbgpt_main
    sys.argv = ["dbgpt", "start", "webserver", "--profile", "openai"]
    dbgpt_main()


if __name__ == "__main__":
    main()
