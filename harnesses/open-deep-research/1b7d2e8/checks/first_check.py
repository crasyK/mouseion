"""The static check: the rebuild against Open Deep Research 1b7d2e80db9f's own bytes.

    .venv/bin/python -I harnesses/open-deep-research/1b7d2e8/checks/first_check.py \\
        <odr python> <odr checkout> <bcp python> <bcp checkout> <qwen3 tokenizer dir> <scratch dir>

<odr python> is checks/odr-python.sh's venv (ODR's frozen uv.lock), <bcp python> checks/bcp-python.sh's (fastmcp and
transformers at BrowseComp-Plus's lock), <qwen3 tokenizer dir> Qwen/Qwen3-0.6B's tokenizer files at revision
c1899de289a0 (research/open-deep-research-versions/world.md). No model is called and nothing leaves the machine:
ODR's graph runs against httpx's in-process transport answered by checks/scenarios.py, and BrowseComp-Plus's own MCP
server on 127.0.0.1 over checks/corpus.json (a stand-in LuceneSearcher). Checks:
  1. every scenario of checks/scenarios.py runs through ODR's own graph (checks/run_scenario.sh);
  2. the five harness files are what checks/build_yaml.py makes from ODR's prompts and LangChain's tool conversion
     now (byte for byte), the search tool from the MCP server's own tools/list;
  3. each scenario's recording replays through run.py token- and wire-identical, every request byte-identical, and
     the final report equal to ODR's; `clarify` (allow_clarification on) is refused as not covered;
  4. a one-byte change in a recorded request, in a recorded MCP answer, and in the run's date is caught.
Prints one line per check and ALL OK, or what fails.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ENTRY = Path(__file__).resolve().parent.parent
ROOT = ENTRY.parents[2]
ODR_PY, ODR, BCP_PY, BCP, TOK, SCRATCH = sys.argv[1:7]
SCRATCH_DIR = Path(SCRATCH).resolve()
VENV_PY = str(next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / ".venv" / "bin" / "python")
FILES = ("harness.yaml", "researcher.yaml", "compress.yaml", "brief.yaml", "report.yaml")
SCENARIOS = {"main": 18761, "overflow": 18762, "brief_retry": 18763, "clarify": 18764}
fails: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'OK  ' if cond else 'FAIL'} {name}{': ' + detail if detail else ''}")
    if not cond:
        fails.append(name)


def sh(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def replay(d: Path) -> subprocess.CompletedProcess:
    return sh([VENV_PY, "-I", str(ENTRY / "run.py"), "replay", str(d / "recording.jsonl"), "--world",
               str(d / "world.jsonl")])


SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
# 1. the scenarios through ODR's own graph
for name, port in SCENARIOS.items():
    out = SCRATCH_DIR / name
    r = sh(["bash", str(ENTRY / "checks" / "run_scenario.sh"), ODR_PY, ODR, BCP_PY, BCP, TOK,
            str(ENTRY / "checks" / "corpus.json"), name, str(out), str(port)])
    n = sum(1 for _ in open(out / "recording.jsonl")) if (out / "recording.jsonl").exists() else 0
    ok(f"scenario {name} through ODR's graph ({n} requests)", r.returncode == 0 and n > 0,
       (r.stderr or r.stdout).strip()[-300:])

# 2. the texts and the tool schemas
with tempfile.TemporaryDirectory() as tmp:
    r = sh([ODR_PY, "-I", str(ENTRY / "checks" / "build_yaml.py"), ODR, str(SCRATCH_DIR / "main" / "world.jsonl"), tmp])
    same = [f for f in FILES if (Path(tmp) / f).exists() and (Path(tmp) / f).read_bytes() == (ENTRY / f).read_bytes()]
    ok("the five files = ODR's prompts and LangChain's tool schemas (build_yaml.py)",
       r.returncode == 0 and len(same) == len(FILES),
       (r.stderr.strip()[-200:] or f"differ: {sorted(set(FILES) - set(same))}") if len(same) != len(FILES) else "")

# 3. the replays
for name in ("main", "overflow", "brief_retry"):
    r = replay(SCRATCH_DIR / name)
    m = re.search(r"^TOKEN-IDENTICAL \((\d+) of (\d+) chat requests also byte-identical\)$", r.stdout, re.M)
    wire = re.search(r"^WIRE-IDENTICAL \(", r.stdout, re.M)
    ok(f"replay {name}: {m.group(1)} of {m.group(2)} byte-identical" if m else f"replay {name}",
       r.returncode == 0 and bool(m) and m.group(1) == m.group(2) and bool(wire),
       "" if r.returncode == 0 else (r.stdout + r.stderr).strip()[-400:])
r = replay(SCRATCH_DIR / "clarify")
ok("replay clarify: refused as not covered (allow_clarification on)",
   r.returncode != 0 and "allow_clarification=True" in (r.stdout + r.stderr) and "not covered" in (r.stdout + r.stderr))


# 4. the catches
def changed(what: str, edit_recording=None, edit_world=None) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        shutil.copy(SCRATCH_DIR / "main" / "recording.jsonl", d / "recording.jsonl")
        shutil.copy(SCRATCH_DIR / "main" / "world.jsonl", d / "world.jsonl")
        for fname, edit in (("recording.jsonl", edit_recording), ("world.jsonl", edit_world)):
            if edit is None:
                continue
            lines = [json.loads(x) for x in (d / fname).read_text("utf-8").splitlines() if x.strip()]
            done = edit(lines)
            if not done:
                ok(f"catch: {what}", False, "the edit found nothing to change")
                return
            (d / fname).write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lines), "utf-8")
        r = replay(d)
        verdict = next((x for x in r.stdout.splitlines() if x.startswith(("NOT TOKEN", "TOKEN"))), r.stdout[-200:])
        ok(f"catch: {what}", r.returncode != 0 and "NOT TOKEN-IDENTICAL" in r.stdout, verdict)


def in_request(lines: list) -> bool:
    """One byte of the supervisor's second request's system prompt (<Task> → <Tasc>)."""
    sup = [e for e in lines if "You are a research supervisor." in (e.get("req_text") or "")]
    if len(sup) < 2 or "<Task>" not in sup[1]["req_text"]:
        return False
    sup[1]["req_text"] = sup[1]["req_text"].replace("<Task>", "<Tasc>", 1)
    return True


def in_answer(lines: list) -> bool:
    """One byte of the first search answer that found something (the MCP server's event stream)."""
    for e in lines:
        if e.get("kind") == "mcp" and '"tools/call"' in (e.get("req_text") or "") and "Example" in e.get(
                "resp_text", ""):
            e["resp_text"] = e["resp_text"].replace("Example", "Exbmple", 1)
            return True
    return False


def in_date(lines: list) -> bool:
    for e in lines:
        if e.get("kind") == "start" and re.search(r" \d+, ", e["date"]):
            e["date"] = re.sub(r" (\d+), ", lambda m: f" {int(m.group(1)) % 28 + 1}, ", e["date"], count=1)
            return True
    return False


changed("one byte in a recorded request", edit_recording=in_request)
changed("one byte in a recorded MCP answer", edit_world=in_answer)
changed("the run's date (one day)", edit_world=in_date)

print("ALL OK" if not fails else f"FAILED: {', '.join(fails)}")
sys.exit(1 if fails else 0)
