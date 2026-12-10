"""The first check, without a recording: the rebuild against Hermes Agent 0.22.6's own builders (hermes_side.py).

    .venv/bin/python checks/first_check.py <hermes_side out dir>

1. Tools: the tool list the rebuild sends vs Hermes's render, byte for byte.
2. System prompt: the template filled with the host values of each Hermes render (plain task dir, code workspace,
   project context with and without the workspace, a WSL host) vs the render, byte for byte; the values read from
   a render are checked against the ones the Hermes side recorded, and the live host-value code against Hermes's
   own probe line on this machine.
3. The first main request and two title requests vs the bytes Hermes's code put on the wire.
4. The synthetic recording replays as identical, and one changed byte is reported.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from fausth.engine import HostEnd, run  # noqa: E402
from fausth.harness import fill_host_values  # noqa: E402
from fausth.launch import harness_binding  # noqa: E402

import loader  # noqa: E402
import wire  # noqa: E402

OUT = Path(sys.argv[1])
host = json.loads((OUT / "host-values.json").read_text())
H = host["hermes_home"]
failures = 0


def verdict(name: str, ok: bool, detail: str = "") -> None:
    global failures
    failures += not ok
    print(f"{'OK  ' if ok else 'FAIL'} {name}{': ' + detail if detail else ''}")


def first_diff(a: str, b: str) -> str:
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return f"offset {i}: {a[max(0, i - 50):i + 50]!r} vs {b[max(0, i - 50):i + 50]!r}"


unfilled = loader.read_file(HERE / "harness.yaml")  # filled per prompt with Fausth's fill_host_values (spec 0.7 §2.1)

# 2. system prompts
for name in ("system-prompt.txt", "system-prompt-coding.txt", "system-prompt-hermesmd.txt",
             "system-prompt-coding-agents.txt", "system-prompt-wsl.txt"):
    ref = (OUT / name).read_text().replace(H, "/tmp/hermes")
    values = loader.values_from_prompt(ref)
    mine = fill_host_values(unfilled, values)["prompt"]
    verdict(f"system prompt {name} ({len(ref)} chars)", mine == ref, "" if mine == ref else first_diff(mine, ref))
    expect_cwd = {"system-prompt.txt": "app", "system-prompt-wsl.txt": "app", "system-prompt-coding.txt": "app-coding",
                  "system-prompt-hermesmd.txt": "app-hermesmd", "system-prompt-coding-agents.txt": "app-coding-agents"}[name]
    want = {"HOME": host["home"], "CWD": f"{host['scratch']}/{expect_cwd}", "TOOLCHAIN": host["toolchain"],
            "HOST": "WSL (Windows Subsystem for Linux)" if "wsl" in name else f"Linux ({host['kernel_release']})",
            "MODEL": host["model"]}
    bad = {k: (values[k], v) for k, v in want.items() if values[k] != v}
    verdict(f"  host values read from it match Hermes's", not bad, str(bad) if bad else "")
import os  # noqa: E402

probe_env = {**os.environ, "HOME": host["home"]}  # the HOME Hermes's probe ran with
mine_tc = loader.toolchain_line(probe_env)
verdict("live toolchain line (loader.toolchain_line) = Hermes's get_environment_probe_line() here",
        mine_tc == host["toolchain"], f"{mine_tc!r} vs {host['toolchain']!r}")

# 1 and 3. the first main request
plain = loader.values_from_prompt((OUT / "system-prompt.txt").read_text().replace(H, "/tmp/hermes"))
harness = loader.load(HERE / "harness.yaml", plain)
task = (OUT / "task.txt").read_text()


class FirstRequest:
    request = None

    def user(self):
        return task

    def interrupts(self, step):
        return []

    def model(self, request):
        FirstRequest.request = request
        raise HostEnd("captured")

    def call(self, id, input):
        return {"ok": True, "result": {"decision": "allow"}}


run(harness, FirstRequest())
body = wire.main_body(FirstRequest.request, wire.WireConfig(model=host["model"], effort="high"))
ref = (OUT / "first-request.bin").read_bytes().decode("utf-8").replace(H, "/tmp/hermes")
mine = wire.dumps(body)
ref_tools = json.dumps(json.loads(ref)["tools"], ensure_ascii=False, separators=(",", ":"))
mine_tools = json.dumps(body["tools"], ensure_ascii=False, separators=(",", ":"))
verdict(f"tools (19, {len(ref_tools.encode())} bytes compact)", mine_tools == ref_tools,
        "" if mine_tools == ref_tools else first_diff(mine_tools, ref_tools))
verdict(f"first main request ({len(ref.encode())} bytes)", mine == ref, "" if mine == ref else first_diff(mine, ref))


# 3. title requests
def title_bytes(opening: str) -> str:
    captured = {}

    class TitleHost:
        def user(self):
            return None

        def interrupts(self, step):
            return []

        def model(self, request):
            captured["body"] = wire.title_body(request, host["model"])
            return {"text": '{"title": "x"}'}

        def call(self, id, input):
            return {"ok": True, "result": {"decision": "allow"}}

    title_harness = next(x for x in harness["hooks"] if x["id"] == "title")["with"]["harness"]
    inp = {"event": "stop", "hook": "title", "with": {"harness": title_harness, "max_chars": 1000}, "step": 1, "turn": 0,
           "view": [], "message": "", "context": [{"role": "user", "text": opening}]}
    import run as runner
    harness_binding(TitleHost(), runner.title_input, answer=lambda log: {"ok": True, "result": {"decision": "allow"}})(inp)
    return wire.dumps(captured["body"])


for name, task_file in (("title-request.bin", "task.txt"), ("title-request-long.bin", "task-long.txt")):
    ref = (OUT / name).read_bytes().decode("utf-8")
    mine = title_bytes((OUT / task_file).read_text())
    verdict(f"{name} ({len(ref.encode())} bytes)", mine == ref, "" if mine == ref else first_diff(mine, ref))

# 4. the synthetic recording
py = sys.executable
res = subprocess.run([py, str(HERE / "run.py"), "replay", str(OUT / "synthetic.jsonl")], capture_output=True, text=True)
print("---- replay of the synthetic recording\n" + res.stdout + res.stderr)
verdict("synthetic recording replays identical", res.returncode == 0)
lines = (OUT / "synthetic.jsonl").read_text().split("\n")
# the first request that sends the write_file call back (its id as Hermes stores it: the parallel batch's rewrite)
sent_id = "call_" + hashlib.sha256(b"chatcmpl-tool-0001").hexdigest()[:12]
seq = next(i for i, x in enumerate(lines) if '"/v1/chat/completions"' in x and sent_id in json.loads(x)["req_text"])
e = json.loads(lines[seq])
e["req_text"] = e["req_text"].replace("\\u00ef", "\\u00ee", 1)  # one byte of an argument text: ï -> î
lines[seq] = json.dumps(e, ensure_ascii=False)
bad = OUT / "synthetic-perturbed.jsonl"
bad.write_text("\n".join(lines) + "\n")
res = subprocess.run([py, str(HERE / "run.py"), "replay", str(bad)], capture_output=True, text=True)
print("---- replay with one byte changed (seq %d)\n" % e["seq"] + res.stdout + res.stderr)
verdict("a changed byte is reported", res.returncode == 1 and "NOT TOKEN-IDENTICAL" in res.stdout)
print(f"\n{'ALL OK' if failures == 0 else f'{failures} FAILED'}")
sys.exit(1 if failures else 0)
