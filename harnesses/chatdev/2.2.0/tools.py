"""ChatDev 2.2.0's tools as the rebuild answers them, and the world log they are answered from.

ChatDev_v1's agents call eleven functions of functions/function_calling/ (uv_related.py, file.py). Where the world
begins (runs/2026-12-10-chatdev-rec1/mouseion_chatdev.py, research/chatdev-versions/world.md):
- the three uv tools (init_python_env, install_python_packages, uv_run) are ported below: their argument checks,
  commands and result dicts are ChatDev's code; the world is each `subprocess.run` of uv, logged raw (`uv` lines:
  the command, its directory and time limit, its stdout, stderr and return code, or its time-out);
- the eight file tools (save_file, read_file_segment, list_directory, ...) act on the workspace's files, which are
  the world: their return value or exception is taken from the log (`tool` lines), gap 3.
What the model sees of a result is the executor's text (agent_executor._stringify_tool_result): a dict or list as
json.dumps(ensure_ascii=False), anything json can't write as str(); an exception as `error: <message>` (the file's
`tool_error`).

Ported from OpenBMB/ChatDev v2.2.0 (Apache License 2.0).
"""
from __future__ import annotations

import base64
import json
import posixpath
import re
from typing import Any, Callable, Mapping, Sequence

UV_TOOLS = ("init_python_env", "install_python_packages", "uv_run")


class NotCovered(Exception):
    pass


# ---------------------------------------------------------------- the world log

class World:
    """mouseion-world.jsonl: `start`, `node`, `tool` (with the `uv` lines of its thread before it), `end`."""

    def __init__(self, path: str) -> None:
        self.lines = [json.loads(x) for x in open(path, encoding="utf-8") if x.strip()]
        self.start = next((x for x in self.lines if x["kind"] == "start"), None)
        if self.start is None:
            raise SystemExit("the world log has no start line")
        self.end = next((x for x in self.lines if x["kind"] == "end"), None)
        self.node_starts = [x["node"] for x in self.lines if x["kind"] == "node" and x["event"] == "start"]
        self.node_ends = [x["node"] for x in self.lines if x["kind"] == "node" and x["event"] == "end"]
        self.tools: list[dict[str, Any]] = []
        pending: dict[str, list[dict[str, Any]]] = {}
        for x in self.lines:
            if x["kind"] == "uv":
                pending.setdefault(x["thread"], []).append(x)
            elif x["kind"] == "tool":
                self.tools.append({**x, "uv": pending.pop(x["thread"], []), "taken": False})
        self.stray_uv = sum(len(v) for v in pending.values())

    def take(self, node: str, name: str, args: Any) -> dict[str, Any] | None:
        for t in self.tools:
            if not t["taken"] and t["node"] == node and t["name"] == name and t["arguments"] == args:
                t["taken"] = True
                return t
        return None

    def unused(self) -> int:
        return sum(1 for t in self.tools if not t["taken"])


def text_of(result: Any) -> str:
    """_stringify_tool_result for the results ChatDev_v1's tools return (dicts)."""
    if isinstance(result, str):
        return result
    if isinstance(result, (dict, list)):
        try:
            return json.dumps(result, ensure_ascii=False)
        except Exception:  # noqa: BLE001  (bytes after a time-out: str(), as ChatDev's except does)
            return str(result)
    return str(result)


def logged_text(t: dict[str, Any]) -> tuple[bool, str]:
    """A `tool` line as the model sees it: (ok, text or error message)."""
    if "error" in t:
        return False, t["error"]
    if "result" in t:
        return True, text_of(t["result"])
    if t.get("result_type") in ("builtins.dict", "builtins.list"):
        return True, t["result_str"]     # json.dumps failed on it (a PosixPath inside), so str()
    if t.get("result_type") == "builtins.str":
        return True, t["result_str"]
    raise NotCovered(f"a {t.get('result_type')} result of {t['name']}")


# ---------------------------------------------------------------- uv_related.py, ported

_SAFE_PACKAGE_RE = re.compile(r"^[A-Za-z0-9_.\-+=<>!\[\],@:/]+$")
_DEFAULT_TIMEOUT = 120.0            # float(os.getenv("LIB_INSTALL_TIMEOUT", "120")): the run sets none
_OUTPUT_SNIPPET_LIMIT = 240

Runner = Callable[[list, str, "float", "dict[str, str] | None"], dict[str, Any]]


def _trim_output_preview(stdout: str, stderr: str) -> str | None:
    preview_source = stdout.strip() or stderr.strip()
    if not preview_source:
        return None
    if len(preview_source) <= _OUTPUT_SNIPPET_LIMIT:
        return preview_source
    return f"{preview_source[:_OUTPUT_SNIPPET_LIMIT].rstrip()}... [truncated]"


def _build_timeout_message(step, timeout_value, stdout, stderr) -> str:
    label = "uv command"
    if step:
        label = f"{label} ({step})"
    message = f"{label} timed out after {timeout_value} seconds"
    preview = _trim_output_preview(stdout, stderr)
    if preview:
        return f"{message}. Last output: {preview}"
    return message


class Workspace:
    """WorkspaceCommandContext: the workspace root (a host value, the run's code_workspace, already resolved)."""

    def __init__(self, root: str) -> None:
        self.workspace_root = root
        self.world: dict[str, Any] | None = None   # the call's `tool` line (replay): where symbolic links lead
        self.links = 0

    def resolve_under_workspace(self, relative_path: Any) -> str:
        p = str(relative_path)   # Path(relative_path): a str (the schema's type); anything else isn't covered
        if not isinstance(relative_path, str):
            raise NotCovered(f"a script path of type {type(relative_path).__name__}")
        if p.startswith("~"):
            raise NotCovered("a script path with ~ (expanduser)")
        absolute = p if p.startswith("/") else posixpath.join(self.workspace_root, p)
        absolute = posixpath.normpath(absolute)
        if absolute.startswith("//"):
            absolute = absolute[1:]
        root = self.workspace_root
        inside = absolute == root or absolute.startswith(root.rstrip("/") + "/")
        # resolve() follows symbolic links, which are the workspace's (the world, gap 3): a link that leads out (uv's
        # .venv/bin/python) is the logged ValueError, one that leads elsewhere inside is the logged command's path
        w = self.world
        if inside and w is not None and w.get("error") == "script path is outside workspace root":
            self.links += 1
            inside = False
        if not inside:
            raise ValueError("script path is outside workspace root")
        if w is not None and w.get("uv") and len(w["uv"][0]["cmd"]) > 2 and w["uv"][0]["cmd"][2] != absolute:
            self.links += 1
            return w["uv"][0]["cmd"][2]
        return absolute


def _validate_packages(packages: Sequence[str]) -> list[str]:
    normalized: list[str] = []
    for pkg in packages:
        if not isinstance(pkg, str):
            raise ValueError("package entries must be strings")
        stripped = pkg.strip()
        if not stripped:
            raise ValueError("package names cannot be empty")
        if not _SAFE_PACKAGE_RE.match(stripped):
            raise ValueError(f"unsafe characters detected in package spec {pkg}")
        if stripped.startswith("-"):
            raise ValueError(f"flags are not allowed in packages list: {pkg}")
        normalized.append(stripped)
    if not normalized:
        raise ValueError("at least one package is required")
    return normalized


def _coerce_timeout_seconds(timeout_seconds: Any) -> float | None:
    if timeout_seconds is None:
        return None
    if isinstance(timeout_seconds, bool):
        raise ValueError("timeout_seconds must be a number")
    if isinstance(timeout_seconds, (int, float)):
        value = float(timeout_seconds)
    elif isinstance(timeout_seconds, str):
        raw = timeout_seconds.strip()
        if not raw:
            raise ValueError("timeout_seconds cannot be empty")
        try:
            if re.fullmatch(r"[+-]?\d+", raw):
                value = float(int(raw))
            else:
                value = float(raw)
        except ValueError as exc:
            raise ValueError("timeout_seconds must be a number") from exc
    else:
        raise ValueError("timeout_seconds must be a number")
    if value <= 0:
        raise ValueError("timeout_seconds must be positive")
    return value


def _validate_args(args: Sequence[str] | None) -> list[str]:
    normalized: list[str] = []
    if not args:
        return normalized
    for arg in args:
        if not isinstance(arg, str):
            raise ValueError("args entries must be strings")
        stripped = arg.strip()
        if not stripped:
            raise ValueError("args entries cannot be empty")
        normalized.append(stripped)
    return normalized


def _validate_env(env: Mapping[str, str] | None) -> dict[str, str]:
    if env is None:
        return {}
    result: dict[str, str] = {}
    for key, value in env.items():
        if not isinstance(key, str) or not key:
            raise ValueError("environment variable keys must be non-empty strings")
        if not isinstance(value, str):
            raise ValueError("environment variable values must be strings")
        result[key] = value
    return result


class Uv:
    """The three uv tools over a `run(cmd, cwd, timeout, env)` that returns the raw outcome of one command."""

    def __init__(self, workspace_root: str, run: Runner) -> None:
        self.ws = Workspace(workspace_root)
        self.run = run

    def _run_uv_command(self, cmd, workspace_root, *, step=None, env=None, timeout=None) -> dict[str, Any]:
        timeout_value = _DEFAULT_TIMEOUT if timeout is None else timeout
        raw = self.run(cmd, workspace_root, timeout_value, env)
        if "raised" in raw:
            raise RuntimeError("uv command not found in PATH")
        if raw["timed_out"]:
            stdout_text = raw["stdout"]
            if stdout_text is None:
                stdout_text = raw.get("output") or ""
            stderr_text = raw["stderr"] or ""
            message = _build_timeout_message(step, timeout_value, stdout_text, stderr_text)
            return {"command": cmd, "stdout": stdout_text, "stderr": stderr_text, "returncode": None, "step": step,
                    "timed_out": True, "timeout": timeout_value, "error": message}
        return {"command": cmd, "stdout": raw["stdout"] or "", "stderr": raw["stderr"] or "",
                "returncode": raw["returncode"], "step": step}

    def install_python_packages(self, packages, *, upgrade=False):
        safe_packages = _validate_packages(packages)
        cmd = ["uv", "add"]
        if upgrade:
            cmd.append("--upgrade")
        cmd.extend(safe_packages)
        return self._run_uv_command(cmd, self.ws.workspace_root, step="uv add")

    def init_python_env(self, *, python_version=None):
        steps = []
        lock_result = self._run_uv_command(["uv", "lock"], self.ws.workspace_root, step="uv lock")
        steps.append(lock_result)
        if lock_result["returncode"] != 0:
            return {"workspace_root": self.ws.workspace_root, "steps": steps}
        venv_cmd = ["uv", "venv"]
        if python_version is not None:
            python_spec = python_version.strip()
            if not python_spec:
                raise ValueError("python argument cannot be empty")
            venv_cmd.extend(["--python", python_spec])
        steps.append(self._run_uv_command(venv_cmd, self.ws.workspace_root, step="uv venv"))
        steps.append(self._run_uv_command(["uv", "init", "--bare", "--no-workspace"], self.ws.workspace_root,
                                          step="uv init"))
        return {"workspace_root": self.ws.workspace_root, "steps": steps}

    def uv_run(self, *, module=None, script=None, args=None, env=None, timeout_seconds=None):
        timeout_seconds = _coerce_timeout_seconds(timeout_seconds)
        has_module = module is not None
        has_script = script is not None
        if has_module == has_script:
            raise ValueError("Provide exactly one of module or script")
        cmd = ["uv", "run"]
        if has_module:
            module_name = module.strip()
            if not module_name:
                raise ValueError("module cannot be empty")
            cmd.extend(["python", "-m", module_name])
        else:
            script_value = script.strip() if isinstance(script, str) else script
            if not script_value:
                raise ValueError("script cannot be empty")
            cmd.append(self.ws.resolve_under_workspace(script_value))
        cmd.extend(_validate_args(args))
        env_overrides = _validate_env(env)
        result = self._run_uv_command(cmd, self.ws.workspace_root, step="uv run", env=env_overrides,
                                      timeout=timeout_seconds)
        result["workspace_root"] = self.ws.workspace_root
        return result

    def call(self, name: str, args: dict[str, Any]) -> Any:
        """func(**arguments), as ToolManager calls it (`_context` is the runtime's, never the model's), with the
        TypeError CPython raises for a keyword the function doesn't take or a missing `packages`."""
        if "_context" in args:
            raise NotCovered("a call that passes _context itself")
        bad = next((k for k in args if k not in SIGNATURES[name]), None)
        if bad is not None:
            raise TypeError(f"{name}() got an unexpected keyword argument '{bad}'")
        if name == "install_python_packages" and "packages" not in args:
            raise TypeError("install_python_packages() missing 1 required positional argument: 'packages'")
        return getattr(self, name)(**args)


def raw_outcome(line: dict[str, Any]) -> dict[str, Any]:
    """A `uv` line as subprocess.run's outcome: TimeoutExpired keeps bytes (CPython's run on POSIX)."""
    out = dict(line)
    for k in ("stdout", "stderr"):
        if line.get(k + "_b64") is not None:
            out[k] = base64.b64decode(line[k + "_b64"])
    return out


SIGNATURES = {"init_python_env": ("python_version",),
              "install_python_packages": ("packages", "upgrade"),
              "uv_run": ("module", "script", "args", "env", "timeout_seconds")}
