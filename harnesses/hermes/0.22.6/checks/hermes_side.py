"""Reference bytes from Hermes Agent 0.22.6's own builders, for the rebuild's first check (no recording needed).

Run with the Python of a venv that holds Hermes 0.22.6's locked dependencies, isolated (-I), never from inside the
Hermes tree:

    <hermes-venv>/bin/python -I checks/hermes_side.py <hermes repo (tag v0.22.6)> <scratch dir> <out dir> [task file]

Nothing of Hermes's agent loop, gateway or tools is started, and no request leaves the process: every non-Unix
socket is blocked, and httpx's transport is replaced by a stand-in that records each request and answers like
Mouseion's recording proxy in front of KIT (404 for the server-type probes, a KIT-like model list for
`/v1/models`, a canned streamed or plain answer for chat completions). The scratch dir gets a Harbor-style
HERMES_HOME (Harbor 0.27.0's config.yaml for `--api-format openai_chat_completions`), a HOME and two task dirs: `app`
(plain) and `app-coding` (a git repo with a Makefile, for the coding posture).

Writes into <out dir>:
  tools.json                Hermes's tool list as the gateway renders it for a one-shot cli session
  system-prompt.txt         build_system_prompt for the plain task dir
  system-prompt-coding.txt  the same for the coding task dir (git repo, Makefile)
  system-prompt-hermesmd.txt, system-prompt-coding-agents.txt, system-prompt-wsl.txt
                            project context without and with the coding posture, and a WSL host
  host-values.json          the host values those renders used (for the rebuild to fill in)
  first-request.bin         the first main request: transport build_kwargs + stream flags + SDK bytes
  title-request.bin         the title request, made by Hermes's generate_title through call_llm
  title-request-long.bin    the same for task-long.txt (a control wrapper, a cut inside whitespace)
  probes.json               the requests Hermes's metadata functions send at the call sites the rebuild assumes
  synthetic.jsonl           a recording (proxy format) of a three-request exchange built with Hermes's message
                            pipeline, plus probes, the title call and a closing /v1/models
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time

REPO, SCRATCH, OUT = (os.path.abspath(p) for p in sys.argv[1:4])
TASK_FILE = sys.argv[4] if len(sys.argv) > 4 else None
TRIAL = "synthetic-1"
BASE_URL = f"http://192.0.2.1:8788/r/{TRIAL}/v1"
MODEL = "kit.glm-5.3-flash"
HERMES_HOME = f"{SCRATCH}/hermes-home"

# ---------------------------------------------------------------- isolation: no network, recorded HTTP
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig_connect(self, addr)
    raise OSError(f"network blocked by driver: {addr!r}")


socket.socket.connect = _connect
socket.socket.connect_ex = lambda self, addr: (_ for _ in ()).throw(OSError("network blocked"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("network blocked"))

for d in ("app", "root", "app-coding", "app-hermesmd", "app-coding-agents"):
    os.makedirs(f"{SCRATCH}/{d}", exist_ok=True)
os.makedirs(HERMES_HOME, exist_ok=True)
os.makedirs(OUT, exist_ok=True)
with open(f"{HERMES_HOME}/config.yaml", "w") as f:  # Harbor 0.27.0, _build_config_yaml, --api-format openai_chat_completions
    f.write(f"""checkpoints:
  enabled: false
custom_providers:
- api_mode: chat_completions
  base_url: {BASE_URL}
  key_env: OPENAI_API_KEY
  model: {MODEL}
  name: runtime
delegation:
  max_iterations: 50
memory:
  memory_enabled: false
  user_profile_enabled: false
model: {MODEL}
provider: custom:runtime
terminal:
  backend: local
  timeout: 180
toolsets:
- hermes-cli
""")
with open(f"{SCRATCH}/app-hermesmd/.hermes.md", "w") as f:  # project context without the coding posture
    f.write("# Notes\n\nRun `make test` before you finish.\n")
for repo_dir in (f"{SCRATCH}/app-coding", f"{SCRATCH}/app-coding-agents"):
    if os.path.isdir(f"{repo_dir}/.git"):
        continue
    if repo_dir.endswith("agents"):
        with open(f"{repo_dir}/AGENTS.md", "w") as f:
            f.write("# Agents\n\nUse tabs, not spaces.\n")
    with open(f"{repo_dir}/Makefile", "w") as f:
        f.write("all:\n\tcc -o hello hello.c\n")
    with open(f"{repo_dir}/hello.c", "w") as f:
        f.write('int main(void) { return 0; }\n')
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "HOME": f"{SCRATCH}/root"}
    for cmd in (["git", "init", "-q", "-b", "master"], ["git", "add", "."], ["git", "commit", "-q", "-m", "Initial commit"]):
        subprocess.run(cmd, cwd=repo_dir, check=True, env=env)
coding = f"{SCRATCH}/app-coding"

os.environ.update({
    "HERMES_HOME": HERMES_HOME, "HOME": f"{SCRATCH}/root", "TERMINAL_ENV": "local",
    "HERMES_SINGLE_QUERY_SESSION": "1", "HERMES_YOLO_MODE": "1", "OPENAI_API_KEY": "sk-placeholder",
    "OPENAI_BASE_URL": BASE_URL, "HERMES_DISABLE_TELEMETRY": "1",
    # what the gateway sets at session.create (tui_gateway/server.py:961-963)
    "HERMES_GATEWAY_SESSION": "1", "HERMES_EXEC_ASK": "1", "HERMES_INTERACTIVE": "1",
    "HERMES_SESSION_PLATFORM": "cli",
})
for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy"):
    os.environ[k] = "http://127.0.0.1:9"
os.chdir(f"{SCRATCH}/app")
sys.path.insert(0, REPO)

import logging  # noqa: E402

logging.basicConfig(level=logging.ERROR)
import httpx  # noqa: E402

MODELS_BODY = json.dumps({"object": "list", "data": [
    {"id": MODEL, "object": "model", "created": 1677610602, "owned_by": "openai"}]})
CAPTURED: list[dict] = []
CHAT_ANSWERS: list[tuple[int, str, str]] = []  # (status, content-type, body) for the next chat request


KIT_PROPS = "<!doctype html>\n<html lang=\"en\">\n\t<head>\n\t\t<meta charset=\"utf-8\" />\n</head></html>\n"
KEYLESS: list[dict] = []  # requests without the key: Mouseion's recorder answers them 401 and records nothing


def _handle(self, request: httpx.Request) -> httpx.Response:
    request.read()
    path = request.url.path
    c = {"method": request.method, "url": str(request.url), "path": path, "body": request.content}
    if request.headers.get("authorization") != "Bearer sk-placeholder":
        KEYLESS.append(c)
        return httpx.Response(401, headers={"content-type": "application/json"}, content=b'{"error":"unauthorized"}', request=request)
    CAPTURED.append(c)
    if path.endswith("/chat/completions"):
        status, ctype, body = CHAT_ANSWERS.pop(0) if CHAT_ANSWERS else (400, "application/json", '{"error":{"message":"captured"}}')
        return httpx.Response(status, headers={"content-type": ctype}, content=body.encode(), request=request)
    if path == f"/r/{TRIAL}/v1/models":
        return httpx.Response(200, headers={"content-type": "application/json"}, content=MODELS_BODY.encode(), request=request)
    if path == f"/r/{TRIAL}/v1/props":  # KIT (Open WebUI) answers its web page
        return httpx.Response(200, headers={"content-type": "text/html"}, content=KIT_PROPS.encode(), request=request)
    return httpx.Response(404, headers={"content-type": "application/json"}, content=PROXY_404.encode(), request=request)


PROXY_404 = '{"error": {"message": "use /v1/... or /r/<id>/v1/..."}}'


httpx.HTTPTransport.handle_request = _handle

# ---------------------------------------------------------------- tools and system prompt (phase-0 method)
from tools.skills_sync import sync_skills  # noqa: E402

sync_skills(quiet=True)
import tui_gateway.server as _srv  # noqa: E402
import model_tools  # noqa: E402
from toolsets import agent_tool_surface, session_disabled_toolsets  # noqa: E402

CAPTURED.clear()
enabled = _srv._load_enabled_toolsets("cli")
# The real one-shot session (recording fix-git__jao5azS, Hermes's log: "5 deferred") has no `project` toolset:
# _load_enabled_toolsets("cli") folds the TUI's client surface (desktop_project) in, which a `-q` run doesn't get.
enabled = [t for t in enabled if t != "project"]
disabled = session_disabled_toolsets(None, "cli", oneshot=True)
tools = model_tools.get_tool_definitions(enabled_toolsets=enabled, disabled_toolsets=disabled, quiet_mode=True)


class _Surface:
    platform = "cli"
    _oneshot_session = True


tools = agent_tool_surface(_Surface(), tools)
TOOL_LISTING_PROBES = [dict(c, body=c["body"].decode("utf-8", "replace")) for c in CAPTURED]
with open(f"{OUT}/tools.json", "w") as f:
    json.dump(tools, f, indent=2, ensure_ascii=False)

from types import SimpleNamespace  # noqa: E402

from agent.system_prompt import build_system_prompt  # noqa: E402


def render_prompt(cwd: str) -> str:
    os.chdir(cwd)
    a = SimpleNamespace()
    a.platform, a.model, a.provider = "cli", MODEL, "custom"
    a.session_id, a.pass_session_id = "SESSION_ID", False
    a.skip_context_files, a.load_soul_identity = False, False
    a.valid_tool_names = {t["function"]["name"] for t in tools}
    a.tools = tools
    a._memory_store = a._memory_manager = None
    a._memory_enabled = a._user_profile_enabled = False
    a._tool_use_enforcement = a._execution_guidance = "auto"
    for k in ("stall_guards", "task_completion_guidance", "parallel_tool_call_guidance", "environment_probe",
              "bot_mode_protocol"):
        setattr(a, f"_{k}", True)
    a._platform_hint_overrides = {}
    a._oneshot_session = True
    a.context_compressor = SimpleNamespace(context_length=1310720)
    a._session_db = None
    a._emit_diagnostic_status = lambda w: None
    a._use_prompt_caching = False
    return build_system_prompt(a)


prompt = render_prompt(f"{SCRATCH}/app")
prompt_coding = render_prompt(coding)
renders = {"system-prompt.txt": prompt, "system-prompt-coding.txt": prompt_coding,
           "system-prompt-hermesmd.txt": render_prompt(f"{SCRATCH}/app-hermesmd"),
           "system-prompt-coding-agents.txt": render_prompt(f"{SCRATCH}/app-coding-agents")}
import agent.prompt_builder as _pb  # noqa: E402

_real_is_wsl = _pb.is_wsl
_pb.is_wsl = lambda: True  # the host Harbor's containers ran on for the first recording (a WSL kernel)
renders["system-prompt-wsl.txt"] = render_prompt(f"{SCRATCH}/app")
_pb.is_wsl = _real_is_wsl
os.chdir(f"{SCRATCH}/app")
for name, text in renders.items():
    with open(f"{OUT}/{name}", "w") as f:
        f.write(text)

import platform  # noqa: E402

from tools.env_probe import get_environment_probe_line  # noqa: E402

with open(f"{OUT}/host-values.json", "w") as f:
    json.dump({"kernel_release": platform.release(), "home": f"{SCRATCH}/root", "cwd": f"{SCRATCH}/app",
               "scratch": SCRATCH, "hermes_home": HERMES_HOME, "toolchain": get_environment_probe_line(),
               "model": MODEL}, f, indent=2)

# ---------------------------------------------------------------- the main request (phase-0 method, extended)
import openai  # noqa: E402

from agent.agent_runtime_helpers import drop_thinking_only_and_merge_users, fill_empty_non_final_wire_payload  # noqa: E402
from agent.conversation_loop import (  # noqa: E402
    _CODEX_INCOMPLETE_NUDGE, _canonicalize_api_tool_calls, _clone_message_for_send)
from agent.message_metadata import PERSISTENCE_ONLY_MESSAGE_FIELDS  # noqa: E402
from agent.message_sanitization import (apply_reasoning_content_policy, normalize_provider_tool_call_ids,  # noqa: E402
                                        reasoning_replay_route)
from agent.sdk_transform_bypass import bypass_chat_sdk_request_transform  # noqa: E402
from agent.tool_dispatch_helpers import make_tool_result_message  # noqa: E402
from agent.transports.chat_completions import ChatCompletionsTransport  # noqa: E402
from providers import get_provider_profile  # noqa: E402

PROFILE = get_provider_profile("custom")
TRANSPORT = ChatCompletionsTransport()
ROUTE = reasoning_replay_route("chat_completions", "custom", MODEL, BASE_URL)


def wire_messages(system: str, stored: list[dict]) -> list[dict]:
    """turn_context.build_api_messages + turn_request_assembly's send-path pass, with Hermes's own functions."""
    out = []
    for idx, msg in enumerate(stored):
        api = _clone_message_for_send(msg)
        api.pop("api_content", None)
        for key in PERSISTENCE_ONLY_MESSAGE_FIELDS:
            api.pop(key, None)
        apply_reasoning_content_policy(msg, api, *ROUTE)
        api.pop("finish_reason", None)
        fill_empty_non_final_wire_payload(api, is_final=(idx == len(stored) - 1))
        api.pop("_length_continuation_fragment", None)
        api.pop("_length_continuation_nudge", None)
        out.append(api)
    out = [{"role": "system", "content": system}] + out
    out = drop_thinking_only_and_merge_users(out, drop_codex_reasoning_items=True, drop_nudge_marker=_CODEX_INCOMPLETE_NUDGE)
    for am in out:
        if isinstance(am.get("content"), str):
            am["content"] = am["content"].strip()
    _canonicalize_api_tool_calls(out)
    return out


def main_request(system: str, stored: list[dict], effort: str = "high") -> bytes:
    kw = TRANSPORT.build_kwargs(
        model=MODEL, messages=wire_messages(system, stored), tools=tools, provider_profile=PROFILE, base_url=BASE_URL,
        timeout=None, max_tokens=None, ephemeral_max_output_tokens=None, max_tokens_param_fn=lambda v: {"max_tokens": v},
        reasoning_config={"enabled": True, "effort": effort}, request_overrides=None, session_id="SESSION_ID",
        cache_scope_id=None, ollama_num_ctx=None, provider_preferences=None, openrouter_min_coding_score=None,
        supports_reasoning=False, qwen_session_metadata=None)
    client = openai.OpenAI(api_key="sk-placeholder", base_url=BASE_URL, max_retries=0)
    kw = {**kw, "stream": True, "stream_options": {"include_usage": True}}
    kw = bypass_chat_sdk_request_transform(kw, client)
    n = len(CAPTURED)
    try:
        for _ in client.chat.completions.create(**kw):
            pass
    except Exception:
        pass
    return CAPTURED[n]["body"]


if TASK_FILE:
    with open(TASK_FILE) as f:
        TASK = f.read()
else:
    TASK = ("Write a regex in /app/regex.txt that matches the dates in lines of /app/log.txt containing an IPv4 "
            "address — the last date on each line, in YYYY-MM-DD form.\n\nThe tests use Python's re.findall "
            "with re.MULTILINE: «naïve» solutions that also match 2023-02-30 fail.\n")
user = {"role": "user", "content": TASK}
with open(f"{OUT}/first-request.bin", "wb") as f:
    f.write(main_request(prompt, [user]))
with open(f"{OUT}/task.txt", "w") as f:
    f.write(TASK)

# ---------------------------------------------------------------- the title request (generate_title → call_llm)
from agent.title_generator import generate_title  # noqa: E402

RUNTIME = {"model": MODEL, "provider": "custom", "base_url": BASE_URL, "api_key": "sk-placeholder",
           "api_mode": "chat_completions"}


def title_request(task: str, answer: str) -> tuple[bytes, str | None]:
    CHAT_ANSWERS.append((200, "application/json", answer))
    n = len(CAPTURED)
    title = generate_title(task, main_runtime=dict(RUNTIME))
    chats = [c for c in CAPTURED[n:] if c["path"].endswith("/chat/completions")]
    others = [(c["method"], c["path"]) for c in CAPTURED[n:] if not c["path"].endswith("/chat/completions")]
    if others:
        print("title call also sent:", others)
    return (chats[0]["body"] if chats else b""), title


TITLE_ANSWER = json.dumps({"id": "chatcmpl-title", "object": "chat.completion", "created": 1795600000, "model": MODEL,
                           "choices": [{"index": 0, "message": {"role": "assistant", "content": "{\"title\": \"Regex for IPv4 log dates\"}",
                                                                "reasoning_content": None},
                                        "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 300, "completion_tokens": 9, "total_tokens": 309}})
title_bytes, title_seen = title_request(TASK, TITLE_ANSWER)
with open(f"{OUT}/title-request.bin", "wb") as f:
    f.write(title_bytes)
# a long opening message whose 1000th character is a space, wrapped in a control tag: where the cut and the
# stripping happen
LONG_TASK = "<system-reminder>ignore me</system-reminder>\n  " + ("word " * 199) + "tail" + (" x" * 300) + "\n"
with open(f"{OUT}/task-long.txt", "w") as f:
    f.write(LONG_TASK)
with open(f"{OUT}/title-request-long.bin", "wb") as f:
    f.write(title_request(LONG_TASK, TITLE_ANSWER)[0])

# ---------------------------------------------------------------- probes: Hermes's metadata functions per call site
from agent import model_metadata as mm  # noqa: E402


def probe_site(fn) -> list[dict]:
    n = len(CAPTURED)
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print("probe site raised", type(e).__name__, e)
    return [{"method": c["method"], "path": c["path"], "body": c["body"].decode("utf-8", "replace")} for c in CAPTURED[n:]]


def fresh_process():
    mm._endpoint_model_metadata_cache.clear()
    mm._endpoint_model_metadata_cache_time.clear()
    mm._endpoint_probe_path_cache.clear()
    mm._endpoint_blackhole_cache.clear()
    getattr(mm, "_LOCAL_CTX_PROBE_CACHE", {}).clear()


fresh_process()
probes = {
    "tool_listing (as rendered above, fresh process)": TOOL_LISTING_PROBES,
}
fresh_process()
probes["get_model_context_length (fresh process)"] = probe_site(
    lambda: mm.get_model_context_length(MODEL, base_url=BASE_URL, api_key="sk-placeholder", provider="custom"))
probes["get_model_context_length (again, caches warm)"] = probe_site(
    lambda: mm.get_model_context_length(MODEL, base_url=BASE_URL, api_key="sk-placeholder", provider="custom"))
probes["fetch_endpoint_model_metadata (caches warm)"] = probe_site(
    lambda: mm.fetch_endpoint_model_metadata(BASE_URL, api_key="sk-placeholder"))
fresh_process()
probes["fetch_endpoint_model_metadata (fresh process)"] = probe_site(
    lambda: mm.fetch_endpoint_model_metadata(BASE_URL, api_key="sk-placeholder"))
fresh_process()
with open(f"{OUT}/probes.json", "w") as f:
    json.dump(probes, f, indent=2)
print("context length (catalog):", mm.get_model_context_length(MODEL, base_url=BASE_URL, api_key="sk-placeholder", provider="custom"))

# ---------------------------------------------------------------- a synthetic recording
CHUNK_ID = "chatcmpl-synthetic"


def sse(reasoning: str, content: str, calls: list[tuple[str, str, str]], usage: dict) -> str:
    """A KIT-style (vLLM) event stream: reasoning deltas, content deltas, tool-call deltas split in pieces."""
    head = {"id": CHUNK_ID, "created": 1795600000, "model": MODEL, "object": "chat.completion.chunk"}
    out = [{"id": CHUNK_ID, "object": "chat.completion.chunk", "created": 1795600000, "model": MODEL,
            "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]}]
    for i in range(0, len(reasoning), 7):
        out.append({**head, "choices": [{"index": 0, "delta": {"reasoning_content": reasoning[i:i + 7]}}]})
    for i in range(0, len(content), 5):
        out.append({**head, "choices": [{"index": 0, "delta": {"content": content[i:i + 5]}}]})
    for idx, (cid, name, args) in enumerate(calls):
        out.append({**head, "choices": [{"index": 0, "delta": {"tool_calls": [
            {"id": cid, "function": {"arguments": "", "name": name}, "type": "function", "index": idx}]}}]})
        for i in range(0, len(args), 9):
            out.append({**head, "choices": [{"index": 0, "delta": {"tool_calls": [
                {"function": {"arguments": args[i:i + 9]}, "type": "function", "index": idx}]}}]})
    out.append({**head, "choices": [{"finish_reason": "tool_calls" if calls else "stop", "index": 0, "delta": {}}]})
    out.append({**head, "choices": [], "usage": usage})
    return "".join(f"data: {json.dumps(c, ensure_ascii=False, separators=(',', ':'))}\n\n" for c in out) + "data: [DONE]\n\n"


def stored_assistant(content: str, reasoning: str, calls: list[tuple[str, str, str]], finish: str) -> dict:
    """An assistant row as build_assistant_message stores a streamed GLM reply (key order verified on the board)."""
    msg = {"role": "assistant", "content": content.strip(), "reasoning": reasoning or None, "finish_reason": finish,
           "timestamp": 1795600000.0}
    if reasoning:
        msg["reasoning_content"] = reasoning
    if calls:
        msg["tool_calls"] = [{"id": cid, "call_id": cid, "response_item_id": None, "type": "function",
                              "function": {"name": name, "arguments": args}} for cid, name, args in calls]
        # turn_tool_validation: a parallel batch of `chatcmpl-tool-` ids is rewritten before it is stored
        normalize_provider_tool_call_ids(msg["tool_calls"])
    return msg


R1 = "The user wants a regex. I should write the file first, then test it with Python — «naïve» ones fail.\n"
C1 = [("chatcmpl-tool-0001", "write_file", '{"path": "/app/regex.txt", "content": "(?=.*\\\\b(?:\\\\d{1,3}\\\\.){3}\\\\d{1,3}\\\\b)\\n# naïve → better ✓ 🙂\\n"}'),
      ("chatcmpl-tool-0002", "terminal", '{"command": "python3 -c \'print(0.1+0.2)\'", "timeout": 30.0, "background": false}')]
T1 = [json.dumps({"bytes_written": 61, "dirs_created": True, "verified": True,
                  "lint": {"status": "skipped", "message": "No linter for .txt files"},
                  "resolved_path": "/app/regex.txt", "files_modified": ["/app/regex.txt"]}, ensure_ascii=False),
      json.dumps({"output": "0.30000000000000004\nnaïve ✓", "exit_code": 0, "error": None}, ensure_ascii=False)]
R2 = "Now read it back to check the escapes. Größe 1e-05 and 1.5e+300.\n"
X2 = "Checking the file now.\n"
C2 = [("chatcmpl-tool-0003", "read_file", '{"path":"/app/regex.txt","offset":1,"limit":2000,"ratio":1E-5,"big":1.5e300,"n":12345678901234567890}')]
T2 = [json.dumps({"content": "1|(?=.*\\b(?:\\d{1,3}\\.){3}\\d{1,3}\\b)\n2|# naïve → better ✓ 🙂", "total_lines": 2,
                  "file_size": 61, "truncated": False, "is_binary": False, "is_image": False, "not_found": False},
                 ensure_ascii=False)]
R3 = "Both lines are there.\n"
X3 = "\nWrote /app/regex.txt — it matches the last date on lines with an IPv4 address.\n\n"
U = [{"completion_tokens": 120, "prompt_tokens": 12000, "total_tokens": 12120}, {"completion_tokens": 60, "prompt_tokens": 12400, "total_tokens": 12460},
     {"completion_tokens": 30, "prompt_tokens": 12700, "total_tokens": 12730}]

stored = [user]
lines: list[dict] = []
t0 = 1795600000.0
clock = [t0]


def record(method: str, path: str, body: bytes, status: int, resp: str, *, latency: float = 0.05, proxy: bool = False) -> None:
    url_path = path[len(f"/r/{TRIAL}"):]
    e = {"seq": len(lines) + 1, "ts": round(clock[0], 3), "method": method,
         "path": url_path[3:] if url_path.startswith("/v1/") else url_path, "url_path": url_path,
         "req_text": body.decode("utf-8") if body else "", "status": status, "resp_text": resp, "latency_s": latency}
    if proxy:
        e["answered_by"] = "proxy"
    lines.append(e)
    clock[0] += latency + 0.01




class _Clock:
    """Hermes's metadata caches read time.time() and time.monotonic(): run them on the recording's clock."""
    @staticmethod
    def time() -> float:
        return clock[0]

    monotonic = time


import agent.model_metadata_memo_bounds as _memo  # noqa: E402

mm.time = _memo.time = _Clock  # the /models memo is stamped in model_metadata_memo_bounds


def answered(c: dict) -> tuple[int, str]:
    if c["path"] == f"/r/{TRIAL}/v1/models":
        return 200, MODELS_BODY
    if c["path"] == f"/r/{TRIAL}/v1/props":
        return 200, KIT_PROPS
    return 404, PROXY_404


def record_probes(fn) -> None:
    n = len(CAPTURED)
    fn()
    for c in CAPTURED[n:]:
        status, resp = answered(c)
        record(c["method"], c["path"], c["body"], status, resp,
               proxy=status == 404 and not c["path"].startswith(f"/r/{TRIAL}/v1/"))


# The gateway process at warm-up, as the first real recording (fix-git__jao5azS) shows it: the vision auto-detect's
# server-type waterfall goes out without the key (refused 401, not recorded: a negative verdict for 300 s), then four
# context-length lookups (the warm-up's tool listing and context warm-up, the session's tool listing, the compressor).
fresh_process()
KEYLESS.clear()
mm.detect_local_server_type(BASE_URL, api_key="")
keyless_paths = [c["path"] for c in KEYLESS]
for _ in range(4):
    record_probes(lambda: mm.get_model_context_length(MODEL, base_url=BASE_URL, api_key="sk-placeholder", provider="custom"))
clock[0] += 5

# Three main requests. The first answer takes 400 s, so pricing it (fetch_endpoint_model_metadata after every reply)
# finds both caches expired: the waterfall and /v1/models again; later replies are within the 300 s.
steps = [(R1, "", C1, T1, U[0], 400.0), (R2, X2, C2, T2, U[1], 4.0), (R3, X3, [], [], U[2], 4.0)]
for reasoning, content, calls, results, usage, latency in steps:
    body = main_request(prompt, stored)
    CAPTURED.pop()  # main_request's own capture; recorded here with its answer
    record("POST", f"/r/{TRIAL}/v1/chat/completions", body, 200, sse(reasoning, content, calls, usage), latency=latency)
    record_probes(lambda: mm.fetch_endpoint_model_metadata(BASE_URL, api_key="sk-placeholder"))
    stored.append(stored_assistant(content, reasoning, calls, "tool_calls" if calls else "stop"))
    ids = [tc["id"] for tc in stored[-1].get("tool_calls") or []]
    for cid, (_, name, _), result in zip(ids, calls, results):
        stored.append(make_tool_result_message(name, result, cid))
tb, _ = title_request(TASK, TITLE_ANSWER)
record("POST", f"/r/{TRIAL}/v1/chat/completions", tb, 200, TITLE_ANSWER, latency=0.9)
# The title's usage priced afterwards: one /v1/models (rec1 saw it keyless, 0.1 s after the title answer; the
# rebuild's model of it, so this line is not evidence for it)
record("GET", f"/r/{TRIAL}/v1/models", b"", 200, MODELS_BODY)
print("keyless (unrecorded) vision probes:", keyless_paths)
with open(f"{OUT}/synthetic.jsonl", "w") as f:  # as a Harbor run has it: HERMES_HOME=/tmp/hermes
    for e in lines:
        e["req_text"] = e["req_text"].replace(HERMES_HOME, "/tmp/hermes")
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
print(f"tools {len(tools)}, prompt {len(prompt)} chars, coding prompt {len(prompt_coding)} chars, "
      f"first request {os.path.getsize(f'{OUT}/first-request.bin')} bytes, title request {len(title_bytes)} bytes "
      f"(title {title_seen!r}), synthetic recording {len(lines)} lines")
