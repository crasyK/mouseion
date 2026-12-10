"""check_wrapper.py: run MouseionFx (Harbor 0.27.0 + the wrapper) against a fake environment: nothing executed, sockets
blocked. argv: OUTDIR (PYTHONPATH=this folder; a Python with harbor==0.27.0). Prints every command, upload and the
settings file, then the checks' verdicts."""
import asyncio, json, os, socket, sys, logging
from pathlib import Path
socket.socket.connect = lambda self, addr: (_ for _ in ()).throw(OSError(f"blocked {addr}"))
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
os.environ["MOUSEION_PROXY_KEY"] = "sk-DUMMY-KEY"
from harbor.agents.factory import AgentFactory
from harbor.models.trial.config import AgentConfig


class Res:
    def __init__(self, rc=0, out=""): self.return_code, self.stdout, self.stderr = rc, out, ""


class FakeEnv:
    default_user = None
    def __init__(self): self.calls = []
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None, **kw):
        self.calls.append({"command": command, "env": env, "user": user})
        return Res(0, "/root" if command.endswith('printf %s "$HOME"') else "")
    async def upload_file(self, *a, **k):
        p = Path(a[0]) if a else None
        content = None
        if p and p.exists():
            try:
                content = p.read_text()
            except UnicodeDecodeError:
                content = f"<binary, {p.stat().st_size} bytes>"
        self.calls.append({"upload": [str(x) for x in a], "content": content})
    async def download_file(self, *a, **k): pass
    def __getattr__(self, n):
        async def f(*a, **k): self.calls.append({"other": n, "args": [str(x)[:200] for x in a]}); return Res()
        return f


async def main():
    cfg = AgentConfig(import_path="mouseion_fx:MouseionFx", model_name="openai/kit.glm-5.3-flash",
                      base_url="http://192.0.2.1:8788/r/__TRIAL__/v1", model_api_key_name="MOUSEION_PROXY_KEY",
                      model_api_format="openai_chat_completions", kwargs={"version": "0.0.16"})
    logs = OUT / "regex-log__AbCdEfG" / "agent"; logs.mkdir(parents=True, exist_ok=True)
    agent = AgentFactory.create_agent_from_config(cfg, logs_dir=logs, logger=logging.getLogger("x"))
    env = FakeEnv()
    await agent.install(env)
    await agent.configure(env)
    from harbor.models.agent.context import AgentContext
    try:
        await agent.run("Write a regex. Don't 'break' it: $HOME ü\n", env, AgentContext())
    except Exception as e:
        env.calls.append({"run_error": repr(e)})
    print(json.dumps({"calls": env.calls}, indent=1, ensure_ascii=False))
    settings = next(json.loads(c["content"]) for c in env.calls if "upload" in c and c["upload"][1].endswith("fx-settings.json"))
    run = next(c for c in env.calls if "command" in c and "fx ask " in c["command"])
    ok = {
        "settings base_url on the forwarder with the trial id":
            settings["providers"]["runtime"]["base_url"] == "http://127.0.0.1:8788/r/regex-log__AbCdEfG/v1",
        "settings: no effort, bearer from AI_GATEWAY_API_KEY":
            "effort" not in settings and settings["providers"]["runtime"]["auth"] == {"type": "bearer", "env": "AI_GATEWAY_API_KEY"},
        "forwarder uploaded and checked": any("upload" in c and c["upload"][0].endswith("mouseion-fwd") for c in env.calls)
            and any("command" in c and "/opt/mouseion/mouseion-fwd" in c["command"] and "sha256sum" in c["command"] for c in env.calls),
        "fx binary sha256 checked after install": any("command" in c and "b8670dcc" in c["command"] for c in env.calls),
        "run: forwarder started first, to the proxy, fx's exit status kept":
            run["command"].split("; ", 1)[1].startswith("/opt/mouseion/mouseion-fwd --pidfile /tmp/mouseion-fwd.pid "
                                                         "--log /logs/agent/mouseion-fwd.log 127.0.0.1:8788 192.0.2.1:8788")
            and run["command"].endswith("rc=$?; kill \"$(cat /tmp/mouseion-fwd.pid)\" 2>/dev/null; exit $rc"),
        "run: Harbor's fx command unchanged inside": "fx ask --yolo --json -- 'Write a regex. Don'\"'\"'t '\"'\"'break'\"'\"' it: $HOME ü\n' < /dev/null | stdbuf -oL tee /logs/agent/fx.json" in run["command"],
        "run env: Harbor's": {k: v for k, v in run["env"].items() if k != "AI_GATEWAY_API_KEY"} == {
            "FX_AUTO_UPGRADE": "0", "FX_MODEL": "kit.glm-5.3-flash", "FX_PROVIDER": "runtime", "FX_SOUND": "0"}
            and run["env"].get("AI_GATEWAY_API_KEY") == "sk-DUMMY-KEY",
        "install record and home saved": any("command" in c and "install.txt" in c["command"] and "home.tgz" in c["command"]
                                             and '"$HOME/.fx"' in c["command"] for c in env.calls),
    }
    for k, v in ok.items():
        print(f"{'ok  ' if v else 'FAIL'} {k}", file=sys.stderr)
    sys.exit(0 if all(ok.values()) else 1)

asyncio.run(main())
