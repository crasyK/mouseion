"""PR-Agent 0.51.0 as the recording run starts it: one CLI command (`pr-agent --pr_url=main <command> …`, i.e.
pr_agent.cli.run) in a task's repository with the local git provider, the run's settings, and a world log.

    python3 mouseion_pra.py --pr_url=main review          # in the repository, on the PR's head branch

Nothing in PR-Agent is changed. The launcher only
- sets the run's settings as environment variables before PR-Agent loads its settings (Dynaconf reads
  `SECTION__KEY` with no prefix): the local git provider, the model `openai/z-ai/glm-5.3-flash` through `[openai]
  api_base` (OPENAI__API_BASE, given by the caller with OPENAI__KEY), no fallback model, reasoning effort high (the
  model added to `additional_reasoning_effort_models`, as PR-Agent's configuration says for a model LiteLLM doesn't
  know), the model's context (1,048,576 on OpenRouter; PR-Agent clamps it to max_model_tokens 256,000);
  LITELLM_LOCAL_MODEL_COST_MAP=True keeps LiteLLM from fetching its price list from GitHub (the sandbox has no egress);
- writes the world log ($MOUSEION_WORLD_LOG, JSON lines): what GitPython (the world below PR-Agent's local git
  provider, decision 32) answers PR-Agent's code: the head branch, every `Diffable.diff` item (paths, flags, modes,
  both blob texts, the patch), every `Repo.iter_commits` message, the tree's paths (`Tree.traverse`), every path
  looked up in a tree (`Tree / path`: found with its text, or not), and the date before and after the command
  (PR-Agent's prompts carry `datetime.now()`'s date).
"""
from __future__ import annotations

import base64
import datetime
import json
import os
import sys

SETTINGS = {
    "CONFIG__GIT_PROVIDER": "local",
    "CONFIG__MODEL": "openai/z-ai/glm-5.3-flash",
    "CONFIG__FALLBACK_MODELS": "[]",
    "CONFIG__REASONING_EFFORT": "high",
    "CONFIG__ADDITIONAL_REASONING_EFFORT_MODELS": '["z-ai/glm-5.3-flash"]',
    "CONFIG__CUSTOM_MODEL_MAX_TOKENS": "1048576",
    "LITELLM_LOCAL_MODEL_COST_MAP": "True",
}
LOG = os.environ.get("MOUSEION_WORLD_LOG")


def log(kind: str, **kw) -> None:
    if LOG:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": kind, **kw}, ensure_ascii=False) + "\n")


def text(data: bytes | None):
    """A blob's bytes as text when they are UTF-8, else base64 (the copy says such a file isn't covered)."""
    if data is None:
        return None
    try:
        return {"text": data.decode("utf-8")}
    except UnicodeDecodeError:
        return {"b64": base64.b64encode(data).decode()}


def observe() -> None:
    import git
    from git.diff import Diffable
    from git.objects.tree import Tree

    diff = Diffable.diff

    def logged_diff(self, *a, **kw):
        items = diff(self, *a, **kw)
        out = []
        for d in items:
            def blob(b):
                if b is None:
                    return None
                return {"mode": b.mode, **(text(b.data_stream.read()) or {})}
            out.append({"a_path": d.a_path, "b_path": d.b_path, "new_file": d.new_file,
                        "deleted_file": d.deleted_file, "renamed_file": d.renamed_file,
                        "a_blob": blob(d.a_blob), "b_blob": blob(d.b_blob),
                        "diff": text(d.diff) if isinstance(d.diff, bytes) else None})
        log("diff", of=str(self), args=[str(x) for x in a], kwargs={k: str(v) for k, v in kw.items()}, items=out)
        return items

    Diffable.diff = logged_diff

    iter_commits = git.Repo.iter_commits

    def logged_iter_commits(self, rev=None, *a, **kw):
        commits = list(iter_commits(self, rev, *a, **kw))
        log("commits", rev=str(rev), messages=[c.message for c in commits], shas=[c.hexsha for c in commits])
        return iter(commits)

    git.Repo.iter_commits = logged_iter_commits

    traverse = Tree.traverse

    def logged_traverse(self, *a, **kw):
        items = list(traverse(self, *a, **kw))
        log("tree", of=self.hexsha, items=[[i.path, i.type] for i in items])
        return iter(items)

    Tree.traverse = logged_traverse

    truediv = Tree.__truediv__

    def logged_truediv(self, path):
        try:
            item = truediv(self, path)
        except KeyError:
            log("lookup", tree=self.hexsha, path=path, found=False)
            raise
        data = item.data_stream.read() if item.type == "blob" else None
        log("lookup", tree=self.hexsha, path=path, found=True, type=item.type, **(text(data) or {}))
        return item

    Tree.__truediv__ = logged_truediv


def main(argv: list[str]) -> int | None:
    for k, v in SETTINGS.items():
        os.environ.setdefault(k, v)
    observe()
    import git
    repo = git.Repo(os.getcwd(), search_parent_directories=True)
    log("command", argv=argv, cwd=os.getcwd(), head=None if repo.head.is_detached else repo.head.ref.name,
        head_sha=repo.head.commit.hexsha, date=datetime.datetime.now().strftime("%Y-%m-%d"),
        settings={k: os.environ[k] for k in SETTINGS})
    from pr_agent import cli
    code = None
    try:
        code = cli.run(inargs=argv)
    finally:
        log("end", exit=code, date=datetime.datetime.now().strftime("%Y-%m-%d"))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
