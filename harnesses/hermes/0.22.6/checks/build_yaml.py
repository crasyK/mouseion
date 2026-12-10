"""Writes harness.yaml from Hermes Agent 0.22.6's own renders (hermes_side.py's output), so the prompt and the tool
texts are Hermes's bytes, not retyped. harness.yaml is the file of record; this script is its provenance.

    .venv/bin/python checks/build_yaml.py <hermes_side out dir>

The prompt template is the coding-workspace render with the host's values turned into the placeholders of
loader.py; the tools are tools.json in Hermes's order, with Harbor's HERMES_HOME (/tmp/hermes) where the render had
the scratch home, each with the notes on how Hermes's own tool answers (research/hermes-versions/tool-results.md)
as YAML comments.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1])
host = json.loads((OUT / "host-values.json").read_text())
H = host["hermes_home"]


def render(name: str) -> str:
    return (OUT / name).read_text().replace(H, "/tmp/hermes")


# ---------------------------------------------------------------- the prompt template
t = render("system-prompt-coding.txt")
brief_start = t.index("You are a coding agent pairing with the user inside their codebase.")
brief_end = t.index("\n", t.index("- Edit format: ", brief_start))
t = t[:brief_start] + "${if CODING}\n" + t[brief_start:brief_end] + "\n${end}" + t[brief_end:]
ws_start = t.index("Workspace (snapshot at session start")
ws_end = t.index("\n\n", ws_start)
t = t[:ws_start] + "${PROJECT_CONTEXT_EARLY}\n\n${WORKSPACE}" + t[ws_end:]
tc_start = t.index("Python toolchain: ")
t = t[:tc_start] + "${TOOLCHAIN}" + t[t.index("\n\n", tc_start):]
skills = t.index("\n\n## Skills\n")
t = t[:skills] + "\n\n${PROJECT_CONTEXT}" + t[skills:]
t = re.sub(r"^Conversation started: .*$", "Conversation started: ${LONG_DATE} (${ZONE_NAME}, ${TIMEZONE})", t, count=1, flags=re.M)
t = re.sub(r"^Model: .*$", "Model: ${MODEL}", t, count=1, flags=re.M)
t = re.sub(r"^Host: .*$", "Host: ${HOST}", t, count=1, flags=re.M)
t = re.sub(r"^User home directory: .*$", "User home directory: ${HOME}", t, count=1, flags=re.M)
t = re.sub(r"^Current working directory: .*$", "Current working directory: ${CWD}", t, count=1, flags=re.M)
wsl = render("system-prompt-wsl.txt")
hint_start = wsl.index("You are running inside WSL")
hint = wsl[hint_start:wsl.index("\n\n", hint_start)]
end = t.index("\n\n<!-- End Hermes runtime environment -->")
t = t[:end] + "\n\n${if WSL}\n" + hint + "\n${end}" + t[end:]
assert "\t" not in t and not any(line != line.rstrip() for line in t.split("\n")), "prompt needs a quoted scalar"

# ---------------------------------------------------------------- tools, with notes on Hermes's own tools
tools = json.loads((OUT / "tools.json").read_text().replace(H, "/tmp/hermes"))
NOTES: dict[str, str] = {
    "browser_exec": """
Reference tool: runs browser-harness (a core dependency) against a headless browser; the description's header
depends on Lightpanda and on whether the main model counts as vision-capable (this render: text-only, Harbor's
config has no supports_vision). Results are wrapped as untrusted when 32 chars or longer:
  <untrusted_tool_result source="browser_exec">\\nThe following content was retrieved from an external source. ...
  \\n\\n<content>\\n</untrusted_tool_result>""",
    "delegate_task": """
Reference tool: runs subagents with their own system prompt and tools, joined inside the call in a one-shot
session, at most delegation.oneshot_max_children = 2 per run, then
  "Delegation budget for this one-shot run is exhausted (<s>/2 subagents used; ...". Their requests go to the
same endpoint (side-calls.md §3). Not rebuilt.""",
    "execute_code": """
Reference tool: one persistent Python kernel per session, timeout 300 s, stdout capped at 50,000 bytes (40% head,
60% tail, "... [OUTPUT TRUNCATED - N bytes omitted out of T total] ..."). Answer, json.dumps(ensure_ascii=False):
  {"status": "success", "output": "<stdout>", "exit_code": 0, "tool_calls_made": 0, "duration_seconds": 0.29,
   "kernel": {"mode": "session", "reused": false, "execution_count": 1, "state_reset": false},
   "stdout_truncated": false, "stdout_bytes_captured": n, "stdout_bytes_total": n, "stdout_bytes_omitted": 0}
An exception: status "error", exit_code 1, error = traceback. Timeout: exit_code -1, "Cell timed out after 300s;
the session kernel was killed and its state was lost. ..." Output ANSI-stripped and secret-redacted.""",
    "manage_connections": """
Reference tool: lists and manages Nous connector accounts; present when connectors_available() (not verified in a
Harbor container).""",
    "patch": """
Reference tool: replace mode matches old_string (fuzzy strategies may add a "note"), V4A patch mode for several
files. Success: {"success": true, "diff": "<unified diff>", "files_modified": [...], "lint": {...},
"resolved_path": ...}. A miss: {"success": false, "error": "Could not find match for old_string in <path>...",
"_hint": "old_string not found. Use read_file to verify the current content, or search_files to locate the text."};
from the third miss on a file a longer _hint. Already applied: success true, "no_change": true, "note": "File
already contains the target text — ...". Missing arguments reach the handler (Hermes checks no schema):
"path required", "old_string and new_string required", "patch content required", "Unknown mode: <m>".""",
    "read_file": """
Reference tool: lines as "<n>|<line>" (no padding), default 2000 lines, a line cut at 2000 chars
("... [truncated]"), a page cut at 100,000 chars. Answer (keys omitted when None or []):
  {"content": "1|a\\n2|b", "total_lines": 2, "file_size": 4, "truncated": false, "is_binary": false,
   "is_image": false, "not_found": false}
plus "hint": "Use offset=<e+1> to continue reading (showing <o>-<e> of <total> lines)" when there is more. Missing:
"error": "File not found: <path>", "not_found": true, "similar_files": [...]. A second identical read of an
unchanged file returns {"status": "unchanged", "message": "File unchanged since last read. ...", "dedup": true,
...}; repeated reads get BLOCKED texts.""",
    "search_files": """
Reference tool: ripgrep. {"total_count": n, "matches": [{"path", "line", "content"}]}, from 5 matches on the
path-grouped "matches_text" form; default limit 50, then "_hint": "Results truncated. Use offset=<o+l> to see
more, or narrow with a more specific pattern or file_glob." Four identical searches in a row are BLOCKED.""",
    "skill_manage": """
Reference tool: creates and edits skills under $HERMES_HOME/skills/ (memory.md); payloads not traced.""",
    "skill_view": """
Reference tool: a skill's SKILL.md or a linked file; a byte-identical repeat returns {"success": true, "status":
"unchanged", ..., "dedup": true, "content_returned": false, "message": "Skill content unchanged since it was
loaded earlier in this conversation — ..."}.""",
    "skills_list": """
Reference tool: {"success": true, "skills": [...], "categories": [...], "count": n, "hint": "Use skill_view(name)
to see full content, tags, and linked files"}.""",
    "terminal": """
Reference tool: `bash -c` in the session's directory (it follows `cd`), default timeout 180 s (Harbor's config),
foreground cap 600 s, stdout and stderr merged, a 50,000-char capture window (40% head, 60% tail,
"\\n\\n... [OUTPUT TRUNCATED - N chars omitted out of T total] ...\\n\\n"), ANSI stripped, secrets redacted,
stripped. Answer, json.dumps(ensure_ascii=False):
  {"output": "<text>", "exit_code": <int>, "error": null}
then, when they apply: cwd, environment_recreated, output_total_chars + full_output_path + truncation_note,
verification_evidence, approval, exit_code_meaning (e.g. "No matches found (not an error)" for grep 1), hint.
Timeout: "\\n[Command timed out after 180s]", exit_code 124. Refused before running ({"output": "", "exit_code": -1,
"error": ..., "status": "error"}): nohup/disown/setsid, an inline " & ", a long-lived server in the foreground;
a lone trailing "&" runs in the background ("auto_backgrounded"). Hardline commands are BLOCKED even with --yolo.
Repeated failures get "\\n\\n[Tool loop warning: <code>; count=<n>; <message>]" appended (tool-results.md §6).""",
    "text_to_speech": """
Reference tool: Edge TTS by default, writes an mp3 under $HERMES_HOME/audio_cache (Harbor: /tmp/hermes).""",
    "vision_analyze": """
Reference tool: an auxiliary vision request (task "vision") to the main endpoint when the main model is not
treated as vision-capable: a model request of its own (side-calls.md §3), not rebuilt.""",
    "web_extract": """
Reference tool: keyless Parallel tier; pages cut at 15,000 chars (75% head / 25% tail, a [TRUNCATED] footer),
results wrapped as untrusted (see browser_exec).""",
    "web_search": """
Reference tool: keyless backends (ddgs, Parallel); at most 50 searches per turn; results wrapped as untrusted.""",
    "write_file": """
Reference tool: writes the file and lints it. Success:
  {"bytes_written": 323, "dirs_created": true, "verified": true, "lint": {"status": "skipped", "message": "No
   linter for .txt files"}, "resolved_path": "/app/regex.txt", "files_modified": ["/app/regex.txt"]}
Overwriting an existing file the task has not read in full is refused: {"error": "Refusing to overwrite <path>:
... The file was NOT modified. ...", "stale_write_blocked": true, ...}. A .json/.yaml/.toml parse error refuses
the write.""",
    "tool_search": """
The tool-search bridge (tools/tool_search.py): six tools are deferred (browser_vault, cronjob_manage,
desktop_project, session_search, process_manage, todo_list); the description carries their catalog.
tool_describe returns a deferred tool's schema and tool_call runs it.""",
    "tool_describe": "", "tool_call": "",
}

# ---------------------------------------------------------------- YAML writer (key order kept, Hermes's strings exact)
PLAIN_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RESERVED = ("true", "false", "null", "yes", "no", "on", "off", "y", "n")


def scalar(v) -> str:
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return json.dumps(v)
    if PLAIN_KEY.match(v) and v.lower() not in RESERVED:
        return v
    return json.dumps(v, ensure_ascii=False)  # a JSON string is a valid YAML double-quoted scalar


def literal_ok(s: str) -> bool:
    return ("\n" in s and not s.endswith("\n") and not s.startswith((" ", "\n")) and "\t" not in s and "\r" not in s
            and all(line == line.rstrip() for line in s.split("\n")))


def emit(v, indent: int) -> list[str]:
    pad = " " * indent
    out: list[str] = []
    if isinstance(v, dict):
        for k, x in v.items():
            key = scalar(k)
            if isinstance(x, (dict, list)) and x:
                out.append(f"{pad}{key}:")
                out += emit(x, indent + 2)
            elif isinstance(x, str) and literal_ok(x):
                out.append(f"{pad}{key}: |-")
                out += [(" " * (indent + 2) + line) if line else "" for line in x.split("\n")]
            else:
                out.append(f"{pad}{key}: {'{}' if x == {} else '[]' if x == [] else scalar(x)}")
    else:
        for x in v:
            if isinstance(x, (dict, list)) and x:
                sub = emit(x, indent + 2)
                out.append(f"{pad}- {sub[0].lstrip()}")
                out += sub[1:]
            else:
                out.append(f"{pad}- {'{}' if x == {} else '[]' if x == [] else scalar(x)}")
    return out


head = (HERE / "checks" / "harness-head.yaml").read_text()
lines = [head.rstrip("\n"), "prompt: |-"]
lines += [("  " + line) if line else "" for line in t.split("\n")]
lines += ["", "# Hermes's tools in the order it sends them: the 16 that are on, sorted by name, then the tool-search bridge",
          "# (tool_search, tool_describe, tool_call). Hermes runs no schema check of arguments (NOTES.md, gap 4).",
          "tools:"]
for tool in tools:
    f = tool["function"]
    note = NOTES[f["name"]].strip("\n")
    lines.append("")
    lines += [f"  # {line}".rstrip() for line in note.split("\n")] if note else []
    lines.append(f"  {f['name']}:")
    lines += emit({"description": f["description"], "input": f["parameters"]}, 4)
(HERE / "harness.yaml").write_text("\n".join(lines) + "\n")
print(f"harness.yaml: prompt template {len(t)} chars, {len(tools)} tools")
