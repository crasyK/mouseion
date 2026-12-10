#!/usr/bin/env python3
"""The run's spending guard (ChatDev's, runs/2026-12-10-chatdev-rec1): R&D-Agent's own limits are loop counts
(--loop-n, DS_CODER_MAX_LOOP, DS_RUNNER_MAX_LOOP) and LiteLLM's auto-continue (up to 6 sends per call), not money, so
a trial is stopped from outside once its recording has cost CAP dollars. Runs on the homeserver, where the recordings
land; every INTERVAL seconds it reads each running trial's recording (recordings/openrouter/<id>.jsonl, the ids are the
job's container names on the PC) and removes the container of a trial past the cap (`docker rm -f` over ssh).
R&D-Agent itself is unchanged; the recording simply ends there (the replay says "as far as recorded").

    python3 budget_guard.py --job rd-agent-1.0.0-rec1 [--cap 0.18] [--interval 15]

The cost is OpenRouter's own (`usage.cost` in each answer's upstream stream; embeddings answers carry it too). Logs
one line per stopped trial; ends when the job has no container left for 10 minutes.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REC = Path(__file__).resolve().parents[2] / "recordings" / "openrouter"
PC = "user@192.0.2.3"


def cost(path: Path) -> tuple[float, int]:
    """OpenRouter's own `usage.cost` of each answer (the proxy keeps the upstream stream; cached input is cheaper than
    the list price, so the tokens alone overstate it)."""
    total = 0.0
    n = 0
    try:
        for line in open(path, encoding="utf-8"):
            e = json.loads(line)
            n += 1
            text = e.get("upstream_resp_text") or e.get("resp_text") or ""  # a translated answer keeps both
            if text.startswith("{"):  # a JSON answer (embeddings): one usage block
                try:
                    total += (json.loads(text).get("usage") or {}).get("cost") or 0
                except ValueError:
                    pass
                continue
            for chunk in text.splitlines():
                if chunk.startswith("data: {") and '"cost"' in chunk:
                    total += (json.loads(chunk[6:]).get("usage") or {}).get("cost") or 0
    except FileNotFoundError:
        pass
    return total, n


def running(job: str) -> list[str]:
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", PC, f"docker ps --filter label=mouseion.job={job} "
                        "--format '{{.Names}}'"], capture_output=True, text=True, timeout=60)
    return [x for x in p.stdout.split() if "__" in x]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--cap", type=float, default=0.10)
    ap.add_argument("--interval", type=float, default=15)
    a = ap.parse_args()
    idle_since = None
    stopped: set[str] = set()
    while True:
        try:
            ids = running(a.job)
        except subprocess.SubprocessError as e:
            print(f"{time.strftime('%H:%M:%S')} ssh failed: {e}", flush=True)
            time.sleep(a.interval)
            continue
        if not ids:
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 600:
                print(f"{time.strftime('%H:%M:%S')} no trial running for 10 minutes: done", flush=True)
                return 0
        else:
            idle_since = None
        for i in ids:
            c, n = cost(REC / f"{i}.jsonl")
            if c > a.cap and i not in stopped:
                subprocess.run(["ssh", "-o", "BatchMode=yes", PC, f"docker rm -f {i}"], capture_output=True,
                               timeout=60)
                stopped.add(i)
                print(f"{time.strftime('%H:%M:%S')} stopped {i}: ${c:.4f} after {n} requests (cap ${a.cap})",
                      flush=True)
        time.sleep(a.interval)


if __name__ == "__main__":
    sys.exit(main())
