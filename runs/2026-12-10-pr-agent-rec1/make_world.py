"""Build the recording run's world: one small git repository per task, from SWE-PRBench (foundry-ai/swe-prbench,
dataset/prs.jsonl, CC BY 4.0), as git bundles.

    python3 -I make_world.py <prs.jsonl> <out dir>          # fetches file texts from raw.githubusercontent.com

Each task's repository has two commits on fixed dates and a fixed author:
- `main`: the PR's changed files at its base commit (the files of the diff only, not the whole repository);
- `pr-<number>` (checked out): the same files at the head commit (a deleted file removed), one commit whose message
  is the PR's title, a blank line and its description (CRLF made LF), as PR-Agent's local git provider reads the PR
  description from the commit messages and the title from the branch name.
Writes <out>/<task>.bundle and <out>/tasks.json (task, repo, PR, base/head commits, files with sha256 of both sides,
the bundle's sha256, the command list). The run copies the bundles to the PC; the launcher clones one per trial.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PRS_SHA256 = "a58e1f713533f6bc260a93f6e234b85acd16a77f55a756893694b96495eb43cd"
# task, commands (each one PR-Agent CLI command in the same trial, in order)
TASKS = [
    ("spyder__25481", [["review"]]),                                   # the smoke
    ("agents__3608", [["describe"], ["review"]]),
    ("dask__12119", [["describe"], ["improve"]]),
    ("numba__10390", [["describe"], ["review"], ["ask", "Does the new code handle a 0-d array?"]]),
    ("coreos-assembler__4394", [["describe"], ["improve"]]),
    ("redis-py__3899", [["describe"], ["review"]]),
    ("protocompile__569", [["describe"], ["improve"], ["ask", "Can the reused state leak between calls?"]]),
    ("stylelint__9026", [["describe"], ["review"]]),
    ("effect__6021", [["describe"], ["improve"]]),
    ("firebase-android-sdk__7698", [["describe"], ["review"], ["ask", "Which inputs does the new formatting skip?"]]),
    ("kedro__5352", [["describe"], ["improve"]]),
]
ENV = {"GIT_AUTHOR_NAME": "SWE-PRBench", "GIT_AUTHOR_EMAIL": "prbench@example.invalid",
       "GIT_COMMITTER_NAME": "SWE-PRBench", "GIT_COMMITTER_EMAIL": "prbench@example.invalid", "HOME": "/nonexistent",
       "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin", "TZ": "UTC"}


def git(repo: Path, *args: str, date: str | None = None) -> str:
    env = dict(ENV, **({"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else {}))
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=env).stdout


def fetch(repo: str, sha: str, path: str) -> bytes | None:
    url = f"https://raw.githubusercontent.com/{repo}/{sha}/{path}"
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "world-builder"}),
                                        timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 + i)
        except OSError:
            time.sleep(2 + i)
    raise SystemExit(f"cannot fetch {url}")


def files_of(diff: str) -> list[dict]:
    out = []
    for block in re.split(r"(?m)^(?=diff --git )", diff):
        m = re.match(r"diff --git a/(\S+) b/(\S+)", block)
        if not m:
            continue
        a, b = m.groups()
        out.append({"a": a, "b": b, "new": "\nnew file mode" in block, "deleted": "\ndeleted file mode" in block})
    return out


def main() -> int:
    src, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
    if hashlib.sha256(src.read_bytes()).hexdigest() != PRS_SHA256:
        raise SystemExit("prs.jsonl is not the pinned file")
    rows = {r["task_id"]: r for r in map(json.loads, src.read_text("utf-8").splitlines())}
    out.mkdir(parents=True, exist_ok=True)
    tasks = []
    for tid, commands in TASKS:
        r = rows[tid]
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / r["repo_name"]
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
            files = []
            for f in files_of(r["diff_patch"]):
                base = None if f["new"] else fetch(r["repo"], r["base_commit"], f["a"])
                head = None if f["deleted"] else fetch(r["repo"], r["head_commit"], f["b"])
                files.append({**f, "base_sha256": base and hashlib.sha256(base).hexdigest(),
                              "head_sha256": head and hashlib.sha256(head).hexdigest(), "_base": base, "_head": head})
            # main: base sides
            for f in files:
                if f["_base"] is not None:
                    p = repo / f["a"]
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(f["_base"])
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "--allow-empty", "-m", "Base", date="2026-01-01T00:00:00Z")
            branch = f"pr-{r['pr_number']}"
            git(repo, "checkout", "-q", "-b", branch)
            for f in files:
                if f["_base"] is not None:
                    (repo / f["a"]).unlink()
            for f in files:
                if f["_head"] is not None:
                    p = repo / f["b"]
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(f["_head"])
            git(repo, "add", "-A")
            msg = r["title"].strip() + "\n\n" + (r["description"] or "").replace("\r\n", "\n").strip() + "\n"
            git(repo, "commit", "-q", "-m", msg, date="2026-01-02T00:00:00Z")
            bundle = out / f"{tid}.bundle"
            git(repo, "bundle", "create", "-q", str(bundle), "--all")
            for f in files:
                f.pop("_base"), f.pop("_head")
            tasks.append({"task": tid, "repo": r["repo"], "repo_name": r["repo_name"], "pr": r["pr_url"],
                          "base_commit": r["base_commit"], "head_commit": r["head_commit"], "branch": branch,
                          "language": r["language"], "files": files, "commands": commands,
                          "main": git(repo, "rev-parse", "main").strip(), "head": git(repo, "rev-parse", "HEAD").strip(),
                          "bundle_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest()})
            print(tid, len(files), "files", tasks[-1]["head"][:10], flush=True)
    (out / "tasks.json").write_text(json.dumps(tasks, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
