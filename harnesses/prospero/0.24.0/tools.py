"""Prospero 0.24.0's own code that the Fausth file can't hold, ported to Python for the bare runner: its argument
repair and check, its shell result, its unknown-tool text, its call ids and its nudges' tests and texts.

Ported from Prospero 0.24.0 (github.com/skeeto/prospero, tag v0.24.0), public domain (The Unlicense): src/provider.cpp
(repairargs, wireargs, callid, announces), src/tools.cpp (parseargs, argserror, unknowntool, shellresult, cleanoutput,
printelapsed), src/engine.cpp (finalstep, todonudge, todoremind, toolsdone, nudge). Lengths are in bytes, as in C.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

WS = " \t\n\r\f\v"

# ---------------------------------------------------------------- JSON as Prospero reads and writes it


class Num(str):
    """A number as its source text (Prospero keeps a number's text: putjson writes it back as it came)."""


class Obj(list):
    """An object: its members in source order, duplicates kept (Prospero's parser and putjson keep them)."""

    def get(self, key: str) -> Any:
        for k, v in self:
            if k == key:
                return v
        return MISSING


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"


MISSING: Any = _Missing()


def _no_constant(s: str) -> Any:
    raise ValueError(f"not JSON: {s}")


def parse(text: str) -> Any:
    """Prospero's jsonparse (src/json.cpp) for the texts models send: strict JSON, raw control characters refused,
    NaN and Infinity refused. Raises ValueError."""
    return json.JSONDecoder(object_pairs_hook=Obj, parse_float=Num, parse_int=Num, parse_constant=_no_constant,
                            strict=True).decode(text)


def jstr(s: str) -> str:
    """printjsonstr: `"`, `\\`, controls escaped (\\b \\f \\n \\r \\t, else \\u00xx), everything else as is, a lone
    surrogate as U+FFFD."""
    s = "".join("�" if 0xD800 <= ord(c) <= 0xDFFF else c for c in s)
    return json.dumps(s, ensure_ascii=False)


def write(v: Any) -> str:
    """putjson: compact, members in source order, numbers as their source text."""
    if isinstance(v, Obj):
        return "{" + ",".join(jstr(k) + ":" + write(x) for k, x in v) + "}"
    if isinstance(v, list):
        return "[" + ",".join(write(x) for x in v) + "]"
    if isinstance(v, Num):
        return str(v)
    if isinstance(v, str):
        return jstr(v)
    if v is True:
        return "true"
    if v is False:
        return "false"
    if v is None:
        return "null"
    raise TypeError(type(v))


def blen(s: str) -> int:
    return len(s.encode("utf-8", "surrogatepass"))


def btake(s: str, n: int) -> str:
    """takehead in bytes; a cut character becomes U+FFFD when the JSON writer meets it."""
    return s.encode("utf-8", "surrogatepass")[:n].decode("utf-8", "replace")


# ---------------------------------------------------------------- arguments: repair (provider.cpp)


def escapecontrols(s: str) -> str:
    out, instr, i = [], False, 0
    while i < len(s):
        c = s[i]
        if instr and c == "\\" and i + 1 < len(s):
            out.append(c + s[i + 1])
            i += 2
            continue
        if c == '"':
            instr = not instr
        elif instr and ord(c) < 0x20:
            out.append({"\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(c, "\\u00%02x" % ord(c)))
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _try(text: str) -> Any:
    try:
        return parse(text)
    except ValueError:
        return MISSING


def repair(raw: str) -> tuple[Any, str]:
    """repairargs: (the object, or MISSING when it can't be read, and what was repaired, "" if nothing)."""
    s = raw.strip(WS)
    if not s:
        return Obj(), "empty arguments taken as {}"
    d = _try(s)
    if isinstance(d, Obj):
        return d, ""
    if isinstance(d, str):
        inner = _try(d.strip(WS))
        if isinstance(inner, Obj):
            return inner, "arguments were a JSON string holding the object"
        return MISSING, ""
    esc = escapecontrols(s)
    d = _try(esc)
    if isinstance(d, Obj):
        return d, "raw control characters escaped"
    body = esc[:-1] if esc.endswith("}") else esc
    for t in (esc + "}", esc + "]}", esc + "}}", body + "]}", esc[:-1]):
        d = _try(t)
        if isinstance(d, Obj):
            return d, "a bracket at the end was fixed"
    return MISSING, ""


def wireargs(raw: str) -> str:
    """The arguments as later requests carry them: the raw text when it is a JSON object, else the repaired object
    written compactly, else {}."""
    if isinstance(_try(raw), Obj):
        return raw
    obj, _ = repair(raw)
    return "{}" if obj is MISSING else write(obj)


# ---------------------------------------------------------------- arguments: the check (tools.cpp parseargs)

READ_LINES, PATH_BYTES, PATH_PARTS, SHELL_MAX, JOB_MAX = 2000, 4096, 256, 600, 7200
TODO_ITEMS, TODO_TEXTMAX, TASK_PROMPT, MESSAGE_MAX = 50, 500, 256 << 10, 16 << 10
MEM_NAMEMAX, MEM_DESCMAX, MEM_TEXTMAX = 64, 300, 32 << 10


class Args:
    def __init__(self, root: Obj) -> None:
        self.j, self.issues, self.path = root, [], None

    def issue(self, key: str, msg: str) -> None:
        self.issues.append(f"{key}: {msg}")

    def str(self, key: str, required: bool) -> str | None:
        v = self.j.get(key)
        if v is MISSING or v is None:
            if required:
                self.issue(key, "required string is missing")
            return None
        if isinstance(v, str) and not isinstance(v, Num):
            return v
        if isinstance(v, (Num, bool)):
            return str(v) if isinstance(v, Num) else ("true" if v else "false")
        self.issue(key, "must be a string")
        return None

    def int(self, key: str, dflt: int) -> int:
        v = self.j.get(key)
        if v is MISSING or v is None:
            return dflt
        s = v.strip(WS) if isinstance(v, str) and not isinstance(v, Num) else (str(v) if isinstance(v, Num) else "")
        if s:
            try:
                f = float(s)
                if -1e15 <= f <= 1e15 and f == int(f):
                    return int(f)
            except ValueError:
                pass
        self.issue(key, "must be an integer")
        return dflt

    def bool(self, key: str) -> bool:
        v = self.j.get(key)
        if v is MISSING or v is None:
            return False
        if isinstance(v, bool):
            return v
        if isinstance(v, Num):
            if str(v) in ("0", "1"):
                return str(v) == "1"
        elif isinstance(v, str):
            s = v.strip(WS)
            if s.lower() in ("true", "yes") or s == "1":
                return True
            if s.lower() in ("false", "no") or s == "0":
                return False
        self.issue(key, "must be true or false")
        return False


def _todo_status(s: Any) -> int:
    names = {"pending": 0, "todo": 0, "open": 0, "not_started": 0, "in_progress": 1, "in-progress": 1,
             "inprogress": 1, "active": 1, "doing": 1, "started": 1, "done": 2, "completed": 2, "complete": 2,
             "finished": 2}
    if not isinstance(s, str) or isinstance(s, Num):
        s = ""
    return names.get(s.strip(WS).lower(), -1)


def _jsonstr(v: Any) -> str:
    return v if isinstance(v, str) and not isinstance(v, Num) else ""


def _todo_name(r: Args, where: str, e: Any) -> str | None:
    c = _jsonstr(e) if not isinstance(e, Obj) else _jsonstr(e.get("content"))
    c = c.strip(WS)
    if not c:
        r.issue(where, "must name an item by its text")
        return None
    if blen(c) > TODO_TEXTMAX:
        r.issue(where, "is too long: at most 500 bytes")
        return None
    return c


def _todo_names(r: Args, key: str, st: list[int] | None = None) -> list[str]:
    names: list[str] = []
    v = r.j.get(key)
    if isinstance(v, str) and not isinstance(v, Num):
        t = v.strip(WS)
        if t.startswith("["):
            d = _try(t)
            v = v if d is MISSING else d
    if v is MISSING or v is None:
        return names
    if not isinstance(v, list) or isinstance(v, Obj):
        n = _todo_name(r, key, v)
        if n is not None and st is not None:
            _todo_st(r, key, v, st)
        return names + [n] if n is not None else names
    for i, e in enumerate(v):
        where = f"{key}[{i}]"
        c = _todo_name(r, where, e)
        if c is not None:
            names.append(c)
            if st is not None:
                _todo_st(r, where, e, st)
    if len(v) > TODO_ITEMS:
        r.issue(key, "too many items: at most 50")
    return names


def _todo_st(r: Args, where: str, e: Any, st: list[int]) -> None:
    s = 0
    if isinstance(e, Obj):
        v = e.get("status")
        if v is not MISSING and v is not None:
            s = _todo_status(v)
            if s < 0:
                r.issue(where, "status must be pending, in_progress or done")
                s = 0
    st.append(s)


def _todo_renames(r: Args) -> int:
    v = r.j.get("rename")
    if isinstance(v, str) and not isinstance(v, Num):
        t = v.strip(WS)
        if t[:1] in ("[", "{"):
            d = _try(t)
            v = v if d is MISSING else d
    one = isinstance(v, Obj) or (isinstance(v, list) and not isinstance(v, Obj) and v and isinstance(v[0], str)
                                 and not isinstance(v[0], Num))
    if v is MISSING or v is None:
        return 0
    if not one and not (isinstance(v, list) and not isinstance(v, Obj)):
        r.issue("rename", "must be an array of {from, to} objects")
        return 0
    items = [v] if one else v
    count = 0
    for i, e in enumerate(items):
        where = f"rename[{i}]"
        frm = to = None
        if isinstance(e, Obj):
            frm = e.get("from")
            frm = e.get("old") if frm is MISSING else frm
            to = e.get("to")
            to = e.get("new") if to is MISSING else to
        elif isinstance(e, list) and len(e) == 2:
            frm, to = e
        if not (isinstance(frm, str) and not isinstance(frm, Num) and isinstance(to, str) and not isinstance(to, Num)):
            r.issue(where, "must be an object with from and to, both text")
            continue
        f = _todo_name(r, where + ".from", frm)
        t = _todo_name(r, where + ".to", to)
        count += f is not None and t is not None
    if len(items) > TODO_ITEMS:
        r.issue("rename", "too many items: at most 50")
    return count


def _todos(r: Args) -> None:
    addst: list[int] = []
    done = _todo_names(r, "done")
    add = _todo_names(r, "add", addst)
    remove = _todo_names(r, "remove")
    rename = _todo_renames(r)
    start = None
    sv = r.j.get("start")
    if sv is not MISSING and sv is not None:
        start = _todo_name(r, "start", sv)
    for i, s in enumerate(addst):
        if s == 2:
            done.append(add[i])
        elif s == 1 and start is None:
            start = add[i]
    v = r.j.get("todos")
    if isinstance(v, str) and not isinstance(v, Num):
        d = _try(v.strip(WS))
        v = v if d is MISSING else d
    if v is MISSING or v is None:
        if not done and not add and not remove and not rename and start is None and not r.issues:
            r.issue("todos", "give todos, the whole list, or the changes to it: done, start, add, remove or rename")
        return
    if not isinstance(v, list) or isinstance(v, Obj):
        r.issue("todos", "must be an array of {content, status} objects")
        return
    for i, e in enumerate(v):
        where = f"todos[{i}]"
        if not isinstance(e, Obj):
            r.issue(where, "must be an object with content and status")
            continue
        c = _jsonstr(e.get("content")).strip(WS)
        st = _todo_status(e.get("status"))
        if not c:
            r.issue(where, "content must be a non-empty string")
        elif blen(c) > TODO_TEXTMAX:
            r.issue(where, "content is too long: at most 500 bytes")
        elif st < 0:
            r.issue(where, "status must be pending, in_progress or done")
    if len(v) > TODO_ITEMS:
        r.issue("todos", "too many items: at most 50")


def _memory(r: Args) -> None:
    action = r.str("action", True)
    action = action.strip(WS) if action is not None else None
    name = r.str("name", True)
    name = name.strip(WS) if name is not None else None
    if name is not None and name.endswith(".md"):
        name = name[:-3]
    save = action == "save"
    if action is not None and not save and action != "forget":
        r.issue("action", "must be save or forget")
    if name is not None:
        bad = None
        if not name:
            bad = "must not be empty"
        elif blen(name) > MEM_NAMEMAX:
            bad = "too long: at most 64 bytes"
        elif name == "memory":
            bad = "memory is MEMORY.md's own name: choose another"
        elif not re.fullmatch(r"[a-z0-9_-]+", name):
            bad = "only lowercase letters, digits, - and _, as in build-steps"
        if bad:
            r.issue("name", bad)
    if not save:
        return
    desc = r.str("description", True)
    desc = desc.strip(WS) if desc is not None else None
    kind = r.str("type", True)
    kind = kind.strip(WS) if kind is not None else None
    text = r.str("text", True)
    if desc is not None and not desc:
        r.issue("description", "must not be empty")
    elif desc is not None and blen(desc) > MEM_DESCMAX:
        r.issue("description", "too long: at most 300 bytes")
    elif desc is not None and ("\n" in desc or "\r" in desc):
        r.issue("description", "must be one line")
    if kind is not None and kind not in ("user", "feedback", "project", "reference"):
        r.issue("type", "must be user, feedback, project or reference")
    if text is not None and not text.strip(WS):
        r.issue("text", "must not be empty")
    elif text is not None and blen(text) > MEM_TEXTMAX:
        r.issue("text", "too long: at most 32 KiB")
    if (desc and "\0" in desc) or (text and "\0" in text):
        r.issue("text", "no argument may hold a null character")


READ_STARTS = ("start_line", "startLine", "line_start", "lineStart", "start", "line", "line_number", "lineNumber",
               "first_line", "from", "begin")
READ_COUNTS = ("lines", "count", "line_count", "num_lines", "max_lines", "length")
READ_ENDS = ("end_line", "endLine", "line_end", "lineEnd", "end", "last_line", "to")


def _read(r: Args) -> None:
    r.path = r.str("path", True)
    offset = r.int("offset", 0)
    limit = r.int("limit", 0)
    hasoff = r.j.get("offset") not in (MISSING, None)
    haslim = r.j.get("limit") not in (MISSING, None)
    end = 0
    for key, _ in r.j:
        if key in ("path", "offset", "limit"):
            continue
        if key in READ_STARTS and not hasoff:
            offset, hasoff = r.int(key, 0), True
        elif key in READ_COUNTS and not haslim:
            limit, haslim = r.int(key, 0), True
        elif key in READ_ENDS and not haslim and not end:
            end = r.int(key, 0)
    if end > 0:
        first = offset if offset > 0 else 1
        limit = end - first + 1 if end >= first else 1
    if offset < 0:
        r.issue("offset", "must be 1 or more")
    if limit < 0:
        r.issue("limit", "must be 1 or more")


def issues(tool: str, raw: str) -> list[str]:
    """parseargs' issues for a call of `tool` whose argument text is `raw` (the default edit format)."""
    root, _ = repair(raw)
    if not isinstance(root, Obj):
        return ["the arguments are not a valid JSON object"]
    r = Args(root)
    if tool == "read":
        _read(r)
    elif tool == "write":
        r.path = r.str("path", True)
        r.str("content", True)
    elif tool == "edit":
        r.path = r.str("path", True)
        r.str("old_string", True)
        r.str("new_string", True)
        r.bool("replace_all")
    elif tool == "shell":
        cmd = r.str("command", True)
        timeout = r.int("timeout", -1)
        background = r.bool("background")
        r.str("shell", False)
        r.str("description", False)
        mx = JOB_MAX if background else SHELL_MAX
        if cmd is not None and not cmd.strip(WS):
            r.issue("command", "must not be empty")
        if timeout == 0:
            r.issue("timeout", "0 is not allowed: give 1 to 600 seconds, or leave it out for the default of 120")
        elif timeout > mx:
            pass
        elif timeout < -1:
            r.issue("timeout", "must be 1 to 600 seconds")
    elif tool == "grep":
        pat = r.str("pattern", True)
        path = r.str("path", False)
        glob = r.str("glob", False)
        r.bool("ignore_case")
        r.bool("literal")
        if pat is not None and not pat:
            r.issue("pattern", "must not be empty")
        elif pat is not None and blen(pat) > 4096:
            r.issue("pattern", "too long: at most 4096 bytes")
        if glob is not None and blen(glob) > 1024:
            r.issue("glob", "too long: at most 1024 bytes")
        r.path = path if path else None
    elif tool == "glob":
        pat = r.str("pattern", True)
        path = r.str("path", False)
        if pat is not None and not pat.strip(WS):
            r.issue("pattern", "must not be empty")
        elif pat is not None and blen(pat) > 1024:
            r.issue("pattern", "too long: at most 1024 bytes")
        r.path = path if path else None
    elif tool == "todo_write":
        _todos(r)
    elif tool == "job_output":
        job = r.int("job", -1)
        lines = r.int("lines", 0)
        offset = r.int("offset", 0)
        frm = r.str("from", False)
        if job < 0:
            r.issue("job", "a job number is required")
        if lines < 0 or lines > READ_LINES:
            r.issue("lines", "must be 1 to 2000")
        if offset < 0:
            r.issue("offset", "must be 1 or more")
        if frm is not None and frm not in ("head", "tail"):
            r.issue("from", "must be head or tail")
    elif tool == "job_kill":
        if r.int("job", -1) < 0:
            r.issue("job", "a job number is required")
    elif tool == "task":
        desc = (r.str("description", False) or "").strip(WS)
        prompt = r.str("prompt", True)
        r.str("role", False)
        r.str("model", False)
        host = (r.str("host", False) or "").strip(WS)
        cwd = (r.str("cwd", False) or "").strip(WS)
        image = (r.str("image", False) or "").strip(WS)
        copy = (r.str("copy", False) or "").strip(WS)
        network = r.bool("network")
        worktree = r.bool("worktree")
        if worktree and (host or image):
            r.issue("worktree", "not with host or image: a worktree is for a subagent here")
        if image and host:
            r.issue("image", "not with host: a container is a host of its own")
        elif cwd and not host and not image:
            r.issue("cwd", "only with host or image: here, a subagent works in your working directory")
        if copy and not image:
            r.issue("copy", "only with image: here, a subagent shares your files")
        if network and not image:
            r.issue("network", "only with image")
        if prompt is not None and not prompt.strip(WS):
            r.issue("prompt", "must not be empty")
        elif prompt is not None and blen(prompt) > TASK_PROMPT:
            r.issue("prompt", "too long: at most 256 KiB")
        if blen(desc) > 1024:
            r.issue("description", "too long: a few words will do")
    elif tool == "skill":
        name = r.str("name", True)
        r.str("args", False)
        if name is not None:
            name = name.strip(WS)
            name = name[1:] if name.startswith("/") else name
            if not name:
                r.issue("name", "must not be empty")
    elif tool == "send_message":
        to = r.str("to", True)
        text = r.str("text", True)
        if to is not None and not to.strip(WS):
            r.issue("to", "must not be empty")
        if text is not None and not text.strip(WS):
            r.issue("text", "must not be empty")
        elif text is not None and blen(text) > MESSAGE_MAX:
            r.issue("text", "too long: at most 16 KiB")
    elif tool == "memory":
        _memory(r)
    # jobs, enter_plan_mode, exit_plan_mode, sessions: no arguments to check
    if r.path is not None and r.path == "" and tool in ("read", "write", "edit"):
        r.issue("path", "must not be empty")
    elif r.path is not None and blen(r.path) > PATH_BYTES:
        r.issue("path", "too long: at most 4096 bytes")
    elif r.path:
        if r.path.count("/") + r.path.count("\\") + 1 > PATH_PARTS:
            r.issue("path", "too many components: at most 256")
    return r.issues


def argserror(name: str, raw: str, found: list[str]) -> str:
    out = f'Invalid arguments for tool "{name}", so it was not run:\n'
    out += "".join(f"- {x}\n" for x in found[:5])
    out += "Arguments received: " + (btake(raw, 400) + "..." if blen(raw) > 400 else raw)
    return out + "\nUpdate the arguments and call the tool again."


# ---------------------------------------------------------------- unknown tools (tools.cpp unknowntool)

TOOLS = ("read", "write", "edit", "shell", "grep", "glob", "todo_write", "jobs", "job_output", "job_kill", "task",
         "skill", "enter_plan_mode", "exit_plan_mode", "sessions", "send_message", "memory")
# Prospero's other tools, not offered to this session (toolnames, in its order)
NOT_OFFERED = ("desktop", "web_search", "web_fetch", "ask_user", "read_terminal", "open_mcp_server")
ALIASES = (("bash", "shell"), ("sh", "shell"), ("run", "shell"), ("exec", "shell"), ("terminal", "shell"),
           ("execute", "shell"), ("cat", "read"), ("view", "read"), ("open", "read"), ("read_file", "read"),
           ("create", "write"), ("write_file", "write"), ("str_replace", "edit"), ("replace", "edit"),
           ("patch", "edit"), ("edit_file", "edit"), ("apply_patch", "edit"), ("search", "grep"), ("rg", "grep"),
           ("ripgrep", "grep"), ("search_files", "grep"), ("find", "glob"), ("find_files", "glob"),
           ("list_files", "glob"), ("ls", "glob"), ("todo", "todo_write"), ("todowrite", "todo_write"),
           ("update_todos", "todo_write"), ("bashoutput", "job_output"), ("killshell", "job_kill"),
           ("kill", "job_kill"), ("agent", "task"), ("subagent", "task"), ("dispatch_agent", "task"),
           ("delegate", "task"), ("computer", "desktop"), ("screenshot", "desktop"), ("computer_use", "desktop"),
           ("mouse", "desktop"), ("use_skill", "skill"), ("load_skill", "skill"), ("skills", "skill"),
           ("enterplanmode", "enter_plan_mode"), ("exitplanmode", "exit_plan_mode"), ("list_sessions", "sessions"),
           ("message", "send_message"), ("sendmessage", "send_message"), ("remember", "memory"),
           ("save_memory", "memory"), ("forget", "memory"), ("websearch", "web_search"),
           ("search_web", "web_search"), ("google", "web_search"), ("web_search_exa", "web_search"),
           ("webfetch", "web_fetch"), ("fetch", "web_fetch"), ("fetch_url", "web_fetch"), ("browse", "web_fetch"),
           ("open_url", "web_fetch"), ("read_url", "web_fetch"), ("askuserquestion", "ask_user"),
           ("ask_user_question", "ask_user"), ("question", "ask_user"), ("ask", "ask_user"),
           ("askuser", "ask_user"), ("request_user_input", "ask_user"), ("read_terminal_output", "read_terminal"),
           ("terminal_output", "read_terminal"), ("read_term", "read_terminal"), ("readterminal", "read_terminal"),
           ("get_terminal_output", "read_terminal"), ("ask_followup_question", "ask_user"),
           ("open_mcp", "open_mcp_server"), ("mcp_open", "open_mcp_server"), ("load_mcp_server", "open_mcp_server"),
           ("use_mcp_server", "open_mcp_server"))


def unknowntool(name: str) -> str:
    if name in TOOLS or name in NOT_OFFERED:
        out = f'The tool "{name}" is not available in this session, so nothing was run. The tools are:'
    else:
        out = f'No tool named "{name}" is available, so nothing was run. The tools are:'
    out += " " + ", ".join(TOOLS) + "."
    n = name.split(".", 1)[1] if "." in name else name
    asks = n == "ask_user"
    for alias, real in ALIASES:
        if n.lower() != alias:  # equalfold: ASCII case-insensitive
            continue
        if real in TOOLS:
            out += f' Did you mean "{real}"?'
            break
        asks |= real == "ask_user"
    if asks:
        out += " You cannot ask the user questions here: decide for yourself, and state your assumptions."
    return out


# ---------------------------------------------------------------- call ids (provider.cpp callid)


def callid(given: str, turn: int, step: int, n: int, prior: list[str], used: set[str]) -> str:
    base = "".join(c if (c.isascii() and c.isalnum()) or c in "_-" else "_"
                   for c in given.encode("utf-8").decode("latin-1"))[:64]
    if not base:
        base = f"call_{turn}_{step}_{n}"
    r, dup = base, 2
    while r in prior or r in used:
        r = f"{base}_dup{dup}"
        dup += 1
    return r


# ---------------------------------------------------------------- the shell's result (tools.cpp shellresult)

SHELL_HEAD, SHELL_TAIL = 20 << 10, 30 << 10


def cleanoutput(b: bytes) -> bytes:
    out = bytearray()
    line, i = 0, 0
    while i < len(b):
        c = b[i]
        if c == 0x1B:
            if i + 1 < len(b) and b[i + 1] == ord("["):
                i += 2
                while i < len(b) and (b[i] < 0x40 or b[i] > 0x7E):
                    i += 1
            elif i + 1 < len(b) and b[i + 1] == ord("]"):
                i += 2
                while i < len(b):
                    if b[i] == 7:
                        break
                    if b[i] == 0x1B and i + 1 < len(b) and b[i + 1] == ord("\\"):
                        i += 1
                        break
                    i += 1
            else:
                i += 1
            i += 1
            continue
        if c == 0x0D:
            if i + 1 < len(b) and b[i + 1] == 0x0A:
                i += 1
                continue
            del out[line:]
            i += 1
            continue
        out.append(c)
        if c == 0x0A:
            line = len(out)
        i += 1
    return bytes(out)


def utf8head(b: bytes, n: int) -> bytes:
    if len(b) <= n:
        return b
    while n > 0 and (b[n] & 0xC0) == 0x80:
        n -= 1
    return b[:n]


def utf8tail(b: bytes, n: int) -> bytes:
    if len(b) <= n:
        return b
    k = len(b) - n
    while k < len(b) and (b[k] & 0xC0) == 0x80:
        k += 1
    return b[k:]


def elapsed(ms: int) -> str:
    tenths, secs = (ms + 50) // 100, (ms + 500) // 1000
    if ms < 1000:
        return f"{ms} ms"
    if tenths < 600:
        return f"{tenths // 10}" + (f".{tenths % 10}" if tenths % 10 else "") + " s"
    if secs < 3600:
        return f"{secs // 60} min {secs % 60} s"
    return f"{secs // 3600} h {secs // 60 % 60} min"


def duration(secs: int) -> str:
    if secs < 60 or secs % 60:
        return f"{secs} second" + ("" if secs == 1 else "s")
    return f"{secs // 60} minute" + ("" if secs == 60 else "s")


@dataclass
class ShellEnd:
    code: int = 0
    signal: int = 0
    ms: int = 0
    timedout: bool = False
    timeout: int = 0
    cut: bool = False
    took: str = ""      # the elapsed text as Prospero's clock gave it (the job's own run time); else from `ms`


def shellresult(data: bytes, spill: str, e: ShellEnd) -> str:
    """The text of a command that ended (exited, was killed by a signal, or timed out with too many jobs to move it
    to the background is not ported: the host gives such ends from the session log)."""
    size = len(data)
    if size <= SHELL_HEAD + SHELL_TAIL:
        head, tail = cleanoutput(data), b""
    else:
        head = cleanoutput(utf8head(data[:SHELL_HEAD + SHELL_TAIL], SHELL_HEAD))
        tail = cleanoutput(utf8tail(data[size - SHELL_TAIL:], SHELL_TAIL))
    b = bytearray(head)
    if size > SHELL_HEAD + SHELL_TAIL:
        b += f"\n... [{size - SHELL_HEAD - SHELL_TAIL} bytes omitted; the full output is in {spill}] ...\n".encode()
        b += tail
    if b and b[-1] != 0x0A:
        b += b"\n"
    took = e.took or elapsed(e.ms)
    if e.signal:
        b += f"[killed by signal {e.signal}, after {took}]".encode()
    else:
        b += f"[exit code {e.code}, after {took}]".encode()
    if e.cut:
        b += (b"\n[processes started by the command kept its output open, so they were killed and later output was "
              b"lost]")
    return bytes(b).decode("utf-8", "replace")


# ---------------------------------------------------------------- nudges (engine.cpp)

NUDGE_CAPS = {"continue": 3, "empty": 2, "length": 3, "loop": 3, "guard": 2, "stop": 3, "todo": 3,
              "todo_reminder": 2}
TODO_KINDS = ("todo", "todo_reminder")   # reset only by todo progress and new input
TODO_REMIND = 12

STOP_PHRASES = ("let me", "let's", "i'll now", "i will now", "now i'll", "now i will", "next, i'll", "next i'll",
                "next, i will", "next i will", "i'll next", "i'm going to", "i am going to", "i'm about to",
                "i'll start", "i'll begin", "i'll proceed", "i will proceed", "i'll go ahead", "i'll continue",
                "i will continue", "proceeding to", "i'll run", "i will run", "i'll check", "i will check",
                "i'll look", "i'll read", "i'll write", "i'll create", "i'll add", "i'll update", "i'll fix",
                "i'll implement", "i'll edit", "i'll make", "i'll try", "i'll test", "i'll verify")
STOP_EXCEPTS = ("let me know", "if", "unless", "when you", "once you", "would you", "want me to", "shall i",
                "should i", "do you want", "feel free")


def _alnum(c: int) -> bool:
    return 48 <= c <= 57 or 65 <= c <= 90 or 97 <= c <= 122


def _hasphrase(s: bytes, p: bytes) -> bool:
    for i in range(0, len(s) - len(p) + 1):
        if s[i:i + len(p)] != p:
            continue
        e = i + len(p)
        before = i == 0 or (not _alnum(s[i - 1]) and s[i - 1] != ord("'"))
        after = e == len(s) or not _alnum(s[e])
        if before and after:
            return True
    return False


def announces(text: str) -> bool:
    t = text.encode("utf-8").strip(WS.encode())
    if not t:
        return False
    if t[-1:] == b":":
        return True
    end = len(t)
    while end > 0:
        c = t[end - 1]
        if c == ord("?"):
            return False
        if chr(c) not in ".!*_`)\"'" and chr(c) not in WS:
            break
        end -= 1
    beg = end
    while beg > 0:
        c = t[beg - 1]
        if c == 0x0A or (chr(c) in ".!?" and beg < end and chr(t[beg]) in WS):
            break
        beg -= 1
    buf = bytearray()
    i = end - 512 if end - beg > 512 else beg
    while i < end and len(buf) < 512:
        if i + 2 < end and t[i:i + 3] == b"\xe2\x80\x99":
            buf.append(ord("'"))
            i += 3
            continue
        c = t[i]
        buf.append(c + 32 if 65 <= c <= 90 else c)
        i += 1
    last = bytes(buf)
    if any(_hasphrase(last, p.encode()) for p in STOP_EXCEPTS):
        return False
    return any(_hasphrase(last, p.encode()) for p in STOP_PHRASES)


def nudge_text(text: str, n: int, cap: int) -> str:
    return f"{text} (automatic reminder {n}/{cap})"


LENGTH_VISIBLE = "Your response was cut off at the length limit. Continue exactly where it stopped."
LENGTH_HIDDEN = ("Your reasoning hit the length limit before you acted. Reason only about the next step, then act: "
                 "write a minimal working version now.")
EMPTY = "Your last response was empty. Continue the task: call a tool, or reply with your answer."
STOP = ("Your response says you will continue, but it ended without a tool call, so nothing was done. If there is "
        "more to do, do it now with a tool call; if the task is finished, give your final answer.")
GUARD = ("<system-interrupt reason=\"tool_call_loop_detected\">You made the same tool calls 5 times in a row and they "
         "were not run again. Repeating them will not help. Change your approach, or give your final "
         "answer.</system-interrupt>")
REMIND = ("You have made 12 changes since your todo list last changed. If an item is finished, mark it with "
          "todo_write (done, start), in the same response as your next tool call. If the item in progress is still "
          "what you are doing, rename it to say how far it got, or leave the list as it is; don't add items for "
          "parts of it, as add puts them at the end.")


def guard_result(name: str) -> str:
    return ("This exact set of tool calls was already made 4 times in a row, so it was not run again. Its results "
            f"will not change. NEVER call {name} with these arguments again: do something different, or give your "
            "final answer.")


def todo_nudge_text(items: list[dict[str, str]]) -> str | None:
    """todonudge's text for the list (items {content, status}), None when nothing is left to do. The list is never
    summarized away here (no compaction), so it is the one-line form."""
    left = [i for i in items if i["status"] != "done"]
    if not left:
        return None
    active = next((i["content"] for i in items if i["status"] == "in_progress"), None)
    out = f"Your todo list still has {len(left)} item{'' if len(left) == 1 else 's'} not done"
    out += f" ({len(items) - len(left)} of {len(items)} done)"
    if active is not None:
        out += f"; in progress: {active}"
    out += " " if active and active.endswith(".") else ". "
    return out + ("Continue with them now. If some are finished already, or will not be done, mark them with "
                  "todo_write (done, or remove) first, then end your turn.")


def todo_progress(old: list[dict[str, str]], now: list[dict[str, str]]) -> bool:
    od = sum(i["status"] == "done" for i in old)
    ol = len(old) - od
    nd = sum(i["status"] == "done" for i in now)
    nl = len(now) - nd
    if nd > od or nl < ol:
        return True
    for i in now:
        if i["status"] == "in_progress" and not any(
                k["status"] == "in_progress" and k["content"] == i["content"] for k in old):
            return True
    return False


@dataclass
class Nudges:
    """The session's nudge counters (Session.nudges) and what drives them."""
    n: dict[str, int] = field(default_factory=lambda: {k: 0 for k in NUDGE_CAPS})
    todos: list[dict[str, str]] = field(default_factory=list)
    mutations: int = 0
    empty_cap: int = 2

    def cap(self, kind: str) -> int:
        return self.empty_cap if kind == "empty" else NUDGE_CAPS[kind]

    def take(self, kind: str, text: str) -> str | None:
        """nudge(): the text with its counter, or None past the cap."""
        if self.n[kind] >= self.cap(kind):
            return None
        self.n[kind] += 1
        return nudge_text(text, self.n[kind], self.cap(kind))

    def reset(self, everything: bool = False) -> None:
        for k in self.n:
            if everything or k not in TODO_KINDS:
                self.n[k] = 0
