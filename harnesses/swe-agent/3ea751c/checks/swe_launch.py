"""`sweagent run …` exactly as Harbor's wrapper starts it (`python -m sweagent.run.run "$@"`), with one stand-in: the
SWE-ReX deployment. SWE-agent's own code runs unchanged (config parsing, RunSingle, SWEEnv, DefaultAgent, its tools'
parser and filters, history processors, LiteLLM, the OpenAI SDK); only `sweagent.environment.swe_env.get_deployment`
returns SWE-ReX's DummyDeployment with a scripted runtime instead of a LocalDeployment, so nothing is executed and
nothing is written outside the scratch folder:

    <SWE-agent venv>/bin/python -I swe_launch.py <scenario.json> <events.jsonl> run <sweagent args …>

The runtime answers each shell command SWE-agent types: a command equal to the next of the scenario's `outputs`
(`cmd`) gets that output (or raises SWE-ReX's CommandTimeoutError or BashIncorrectSyntaxError, as the real runtime
does); `pwd` and `echo $PATH` get the container's answers; every other command (SWE-agent's setup: exports, tool
install, `_state_anthropic`, `cd`) gets an empty output with exit code 0. `/root/state.json` reads as
`{"working_dir": <scenario's working_dir>}`, `/root/model.patch` as the scenario's `patch` (missing without one).
Every command, upload, read and write goes to <events.jsonl>.
"""
import json
import runpy
import sys

SCEN = json.load(open(sys.argv[1]))
EVENTS = open(sys.argv[2], "w")
sys.argv = ["sweagent"] + sys.argv[3:]
WD = SCEN.get("working_dir", "/app")
OUTPUTS = list(SCEN.get("outputs", []))


def event(**kw):
    EVENTS.write(json.dumps(kw, ensure_ascii=False) + "\n")
    EVENTS.flush()


from swerex.deployment.dummy import DummyDeployment  # noqa: E402
from swerex.exceptions import BashIncorrectSyntaxError, CommandTimeoutError  # noqa: E402
from swerex.runtime.abstract import (BashAction, BashInterruptAction, BashObservation, CommandResponse,  # noqa: E402
                                     ReadFileResponse, UploadResponse, WriteFileResponse)
from swerex.runtime.dummy import DummyRuntime  # noqa: E402

import sweagent.environment.swe_env as swe_env  # noqa: E402


class ScriptedRuntime(DummyRuntime):
    async def run_in_session(self, action):
        if isinstance(action, BashInterruptAction):
            event(interrupt=True)
            return BashObservation(output="", exit_code=0)
        cmd = action.command if isinstance(action, BashAction) else str(action)
        if OUTPUTS and OUTPUTS[0]["cmd"] == cmd:
            o = OUTPUTS.pop(0)
            event(run=cmd, scripted=True, timeout=getattr(action, "timeout", None))
            if o.get("timeout"):
                raise CommandTimeoutError(f"timeout after {action.timeout} seconds while running command {cmd!r}")
            if "syntax" in o:
                raise BashIncorrectSyntaxError(f"Error (exit code 2) while checking bash command \n{cmd!r}\n",
                                               extra_info={"bash_stdout": o.get("syntax_stdout", ""),
                                                           "bash_stderr": o["syntax"]})
            return BashObservation(output=o["stdout"], exit_code=0)
        event(run=cmd)
        if cmd == "pwd":
            return BashObservation(output=WD + "\n", exit_code=0)
        if cmd == "echo $PATH":
            return BashObservation(output="/root/tools/review_on_submit_m/bin:/root/tools/edit_anthropic/bin:"
                                          "/root/tools/registry/bin:/opt/sweagent-venv/bin:/usr/bin:/bin\n", exit_code=0)
        return BashObservation(output="", exit_code=0)

    async def execute(self, command):
        event(execute=command.command)
        return CommandResponse(stdout="", stderr="", exit_code=0)

    async def read_file(self, request):
        event(read=request.path)
        if request.path == "/root/state.json":
            return ReadFileResponse(content=json.dumps({"working_dir": WD}))
        if request.path == "/root/model.patch" and "patch" in SCEN:
            return ReadFileResponse(content=SCEN["patch"])
        raise FileNotFoundError(request.path)

    async def write_file(self, request):
        event(write=request.path)
        return WriteFileResponse()

    async def upload(self, request):
        event(upload=[request.source_path.split("site-packages/")[-1], request.target_path])
        return UploadResponse()


def get_deployment(config):
    event(deployment=type(config).__name__)
    d = DummyDeployment()
    d.runtime = ScriptedRuntime()
    return d


swe_env.get_deployment = get_deployment
try:
    runpy.run_module("sweagent.run.run", run_name="__main__", alter_sys=True)
finally:
    event(outputs_left=len(OUTPUTS))
