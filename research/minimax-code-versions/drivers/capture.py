# PRIVATE STUDY ONLY - never publish or quote these harnesses' prompts outside this local repo (proprietary harnesses).
"""Run a harness binary offline (netjail) against the recording stub; end it after the first model request(s).

capture.py --label L --workdir DIR --port P --after SECONDS [--max-wait S] [--stub-arg ...] [--env K=V ...] -- cmd...
Writes DIR/L/requests.jsonl (stub), DIR/L/jail.log, DIR/L/stdout.txt, DIR/L/stderr.txt.
The command runs with env -i plus the given --env values, cwd from --cwd, in its own process group.
"""
import argparse, json, os, signal, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--label", required=True); ap.add_argument("--workdir", required=True)
ap.add_argument("--port", type=int, required=True); ap.add_argument("--after", type=float, default=4.0)
ap.add_argument("--min-model", type=int, default=1, help="model requests to wait for before the --after timer")
ap.add_argument("--max-wait", type=float, default=90.0)
ap.add_argument("--cwd", required=True)
ap.add_argument("--stub-arg", action="append", default=[])
ap.add_argument("--stub", default="mstub.py")
ap.add_argument("--env", action="append", default=[])
ap.add_argument("cmd", nargs=argparse.REMAINDER)
a = ap.parse_args()
cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
out = Path(a.workdir) / a.label; out.mkdir(parents=True, exist_ok=True)
req = out / "requests.jsonl"
if req.exists(): req.unlink()
stub = subprocess.Popen([sys.executable, "-I", str(HERE / a.stub), "--port", str(a.port), "--out", str(req)] +
                        [x for s in a.stub_arg for x in s.split(" ", 1)], stdout=subprocess.PIPE, text=True)
stub.stdout.readline()
env = dict(kv.split("=", 1) for kv in a.env)
t0 = time.time()
p = subprocess.Popen([str(HERE / "netjail"), str(out / "jail.log")] + cmd, cwd=a.cwd, env=env,
                     stdin=subprocess.DEVNULL, stdout=open(out / "stdout.txt", "wb"), stderr=open(out / "stderr.txt", "wb"),
                     start_new_session=True)
first = None; reason = "timeout"
while True:
    time.sleep(0.2)
    if p.poll() is not None: reason = f"exited {p.returncode}"; break
    n = 0
    if req.exists():
        for line in req.read_text().splitlines():
            r = json.loads(line)
            if r["method"] == "POST" and not r["path"].split("?")[0].endswith("/input_tokens") and any(k in r["path"] for k in ("completions", "responses", "messages", "generateContent", "GenerateContent")):
                n += 1
    if n >= a.min_model and first is None: first = time.time()
    if first and time.time() - first > a.after: reason = f"killed {a.after}s after model request {a.min_model} ({n} model requests)"; break
    if time.time() - t0 > a.max_wait: reason = "max-wait"; break
if p.poll() is None:
    os.killpg(p.pid, signal.SIGTERM); time.sleep(1.5)
    try: os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError: pass
    p.wait()
stub.terminate()
(out / "result.txt").write_text(f"{reason}; elapsed {time.time()-t0:.1f}s\n")
print(reason)
