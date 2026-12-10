"""The static check's scenarios: scripted model replies for the KIT stub and a small SQLite world, each run through
the original Vanna (the recording run's launcher) by checks/first_check.py.

    python3 -I scenarios.py <out dir>      # writes <out>/<scenario>/{script.json, tasks/tasks.json, tasks/check/check.sqlite}

The database holds what sqlite3 can answer with: integers (one past int64), reals, text with commas, quotes, line
breaks and non-ASCII, NULLs in every kind of column, a BLOB. The replies cover Vanna's paths: the memory tools
(search before, save after, a hit in a second question), run_sql (rows, a cut over 1,000 characters, no rows, an
error, a statement that isn't a SELECT, a WITH query, an empty statement, a name twice in the columns), visualize_data
(a chart, a chart Plotly refuses, a missing file, a path outside the user's folder, the folder itself), the argument
check (a missing field, a wrong type, a string that pydantic coerces, a text that isn't JSON, an array), an unknown
tool, a call without a name (dropped), two calls in one reply, text before the calls, the tenth tool round (the
loop's end), a 500 the SDK sends again, and a 400 that ends a question.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


def db(path: Path) -> None:
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, price REAL, qty INTEGER, note TEXT, data BLOB);
        CREATE TABLE big (n INTEGER);
        CREATE TABLE heroes (hero TEXT, height_cm INTEGER);
    """)
    rows = [
        (1, "apple", 0.5, 10, "plain", None),
        (2, "pear, green", 1.25, None, 'he said "hi"', b"\x00\x01ab"),
        (3, "äpfel 🍎", None, 3, "line\nbreak", None),
        (4, " spaced ", 1e16, 7, "", None),
        (5, None, 2.0, 0, None, b"x"),
    ]
    c.executemany("INSERT INTO items VALUES (?,?,?,?,?,?)", rows)
    c.executemany("INSERT INTO big VALUES (?)", [(9223372036854775807,), (-5,)])
    c.executemany("INSERT INTO heroes VALUES (?,?)", [(f"Hero number {i:03d} with a long name", 150 + i) for i in range(60)])
    c.commit()
    c.close()


def call(cid: str, name: str, args) -> dict:
    return {"id": cid, "name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}


Q = "Which item is the most expensive?\n\nHint: price refers to items.price"
Q2 = "Which item is the most expensive one?"

SCENARIOS: dict[str, dict] = {
    # The quickstart's own path: search, schema, query, visualize, save, answer.
    "s1-basic": {"messages": [Q], "replies": [
        {"reasoning": "Search memory first.", "content": "", "calls": [call("call_a1", "search_saved_correct_tool_uses", {"question": Q})]},
        {"reasoning": "Look at the schema.", "calls": [call("call_a2", "run_sql", {"sql": "SELECT name, sql FROM sqlite_master WHERE type='table'"})]},
        {"calls": [call("call_a3", "run_sql", {"sql": "SELECT * FROM items ORDER BY id"})]},
        {"content": "Let me chart the long list.", "calls": [call("call_a4", "run_sql", {"sql": "select hero, height_cm from heroes"})]},
        {"calls": [call("call_a5", "visualize_data", {"filename": "@FILE@", "title": "Heights"})]},
        {"calls": [call("call_a6", "save_question_tool_args", {"question": Q, "tool_name": "run_sql", "args": {"sql": "SELECT name FROM items ORDER BY price DESC LIMIT 1", "n": 1.0, "é": [True, None]}})]},
        {"reasoning": "Done.", "content": "The most expensive item is \" spaced \" at 1e16."},
    ]},
    # Errors and odd calls.
    "s2-errors": {"messages": ["Show me the weird cases."], "replies": [
        {"calls": [call("call_b1", "run_sql", {"sql": "SELEC broken"}), call("call_b2", "run_sql", {"query": "SELECT 1"})]},
        {"calls": [call("call_b3", "run_sql", {"sql": 123}), call("call_b4", "no_such_tool", {"x": 1})]},
        {"deltas": [["content", "Two at once: "], {"call": 0, "id": "call_b5", "name": "run_sql", "arguments": "{\"sql\": \"UPDATE items SET qty = qty + 1"},
                    {"call": 0, "arguments": "\"}"}, {"call": 1, "id": "call_b6", "name": "", "arguments": "{}"}]},
        {"calls": [call("call_b7", "run_sql", {"sql": "WITH x AS (SELECT 1 AS a) SELECT * FROM x"}),
                   call("call_b8", "run_sql", {"sql": "SELECT * FROM items WHERE id > 99"}),
                   call("call_b9", "run_sql", {"sql": "   "})]},
        {"calls": [call("call_b10", "visualize_data", {"filename": "nope.csv"}), call("call_b11", "visualize_data", {"filename": "../../etc/passwd"}),
                   call("call_b12", "visualize_data", {"filename": "."})]},
        {"calls": [call("call_b13", "run_sql", "{\"sql\": \"SELECT 1"), call("call_b14", "run_sql", "[1, 2]"),
                   call("call_b15", "search_saved_correct_tool_uses", {"question": "q", "limit": "3", "similarity_threshold": 0}),
                   call("call_b16", "search_saved_correct_tool_uses", {"question": "q", "limit": 2.5})]},
        {"calls": [call("call_b17", "run_sql", {"sql": "SELECT id, ID, name AS Name, qty AS name FROM items LIMIT 2"}),
                   call("call_b18", "run_sql", {"sql": "SELECT n FROM big"}), call("call_b19", "run_sql", {"sql": "SELECT note FROM items"})]},
        {"calls": [call("call_b20", "visualize_data", {"filename": "@FILE@"}), call("call_b21", "run_sql", {"sql": "SELECT 1; SELECT 2"}),
                   call("call_b22", "visualize_data", {"filename": "./@FILE@", "title": None})]},
        {"content": "That was everything."},
    ]},
    # Two questions in one process: the second finds what the first saved.
    "s3-memory": {"messages": [Q, Q2], "replies": [
        {"calls": [call("call_c1", "search_saved_correct_tool_uses", {"question": Q})]},
        {"calls": [call("call_c2", "run_sql", {"sql": "SELECT name, price FROM items ORDER BY price DESC LIMIT 1"})]},
        {"calls": [call("call_c3", "save_question_tool_args", {"question": "Which item is the most expensive?", "tool_name": "run_sql", "args": {"sql": "SELECT name, price FROM items ORDER BY price DESC LIMIT 1"}})]},
        {"content": "It is \" spaced \"."},
        {"calls": [call("call_c4", "search_saved_correct_tool_uses", {"question": Q2})]},
        {"calls": [call("call_c5", "search_saved_correct_tool_uses", {"question": "Which item is cheapest?", "similarity_threshold": 0.1, "tool_name_filter": "run_sql"})]},
        {"content": "Same as before."},
    ]},
    # The tenth tool round ends the loop: no eleventh request.
    "s4-limit": {"messages": ["Count forever."], "replies": [
        {"calls": [call(f"call_d{i}", "run_sql", {"sql": f"SELECT {i} AS n"})]} for i in range(1, 12)
    ]},
    # A 500 the SDK sends again, then a 400 that ends the question.
    "s5-http": {"messages": ["Try the network."], "replies": [
        {"status": 500, "error": "upstream hiccup"},
        {"calls": [call("call_e1", "run_sql", {"sql": "SELECT qty FROM items"})]},
        {"status": 400, "error": "bad request"},
    ]},
}


def main(out: Path) -> None:
    for name, sc in SCENARIOS.items():
        d = out / name
        (d / "tasks" / "check").mkdir(parents=True, exist_ok=True)
        p = d / "tasks" / "check" / "check.sqlite"
        if p.exists():
            p.unlink()
        db(p)
        task = {"name": name, "db_id": "check", "messages": sc["messages"]}
        (d / "tasks" / "tasks.json").write_text(json.dumps([task], ensure_ascii=False, indent=1) + "\n")
        (d / "script.json").write_text(json.dumps({"replies": sc["replies"]}, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
