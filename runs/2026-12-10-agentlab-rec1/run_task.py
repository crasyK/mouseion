"""One AgentLab 0.4.2 trial as a study runs it, plus Mouseion's world log.

    python /opt/mouseion/run_task.py <task>        (the image's entrypoint; record-agentlab.sh runs it)

<task> is a MiniWoB++ task name of tasks.json (`click-test` for the smoke). The run is what AgentLab's
`Study(agent_args, "miniwob").run(n_jobs=1)` does for one of its experiments, without the study around it:

    agent_args = GenericAgentArgs(
        chat_model_args=SelfHostedModelArgs(model_name=MODEL, backend="vllm", max_total_tokens=128_000,
                                            max_input_tokens=100_000, max_new_tokens=16_384),
        flags=FLAGS_GPT_4o)                                   # AGENT_4o's flags (the papers' GenericAgent)
    benchmark = bgym.DEFAULT_BENCHMARKS["miniwob"]()          # max_steps 10, five seeds per task
    agent_args.set_benchmark(benchmark, demo_mode=False)      # Study.agents_on_benchmark: HTML on, the action set
    env_args = <the task's first EnvArgs of the benchmark, converted as Study.__post_init__ converts them>
                                                              # (inline: study.py's import needs the network)
    exp_args = ExpArgs(agent_args=agent_args, env_args=env_args)
    agent_args.prepare(); exp_args.prepare(<out>/exp); exp_args.run(); agent_args.close()

The model is reached through AgentLab's own self-hosted ("vllm") backend: an OpenAI client with base URL
VLLM_API_URL and key VLLM_API_KEY (the recording proxy's URL and key; the key only through the environment).

Around AgentLab's own functions, observers that change no argument, return value or order (decision 32: the replay
needs the world's raw answers, not the model text made of them), writing /out/world.jsonl:

  {"kind": "header", ...}        the settings, the task, the seed, versions
  {"kind": "obs", "n", ...}      each observation as BrowserGym's environment hands it to AgentLab
                                 (GenericAgent.obs_preprocessor's argument): the keys AgentLab reads (dom_object,
                                 axtree_object, extra_element_properties, focused_element_bid, last_action,
                                 last_action_error, goal_object, chat_messages, open_pages_urls, open_pages_titles,
                                 active_page_index, url), the screenshot only as shape and sha256; and `texts`, what
                                 AgentLab's preprocessor made of it (axtree_txt, pruned_html, dom_txt), to check the
                                 copy's own serialization against
  {"kind": "env", "n", ...}      each env.reset / env.step result: action, reward, raw_reward, terminated, truncated
  {"kind": "parse", ...}         each reply's parse by MainPrompt._parse_answer: the dict or the ParseError text
  {"kind": "end", ...}           the run's summary_info.json and error, if any

Also /out/connects.jsonl: every socket connect of this process to anything but the loopback and the recording proxy
(refused), /out/result.json, /out/exp/ (AgentLab's own experiment folder: steps, logs, summary).
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import time
import traceback
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("MOUSEION_OUT", "/out"))
WORLD = OUT / "world.jsonl"
PROXY_HOST = os.environ.get("MOUSEION_PROXY_HOST", "192.0.2.1")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
OBS_KEYS = ("dom_object", "axtree_object", "extra_element_properties", "focused_element_bid", "last_action",
            "last_action_error", "goal_object", "chat_messages", "open_pages_urls", "open_pages_titles",
            "active_page_index", "url")


def plain(v):
    """JSON form of what BrowserGym's observation holds (numpy arrays and scalars as lists and numbers)."""
    try:
        import numpy as np
    except ImportError:  # pragma: no cover
        np = None
    if np is not None:
        if isinstance(v, np.ndarray):
            return v.tolist()
        if isinstance(v, np.generic):
            return v.item()
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


def _write(path: Path, entry: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(plain(entry), ensure_ascii=False, default=repr) + "\n")


def guard() -> None:
    orig, orig_ex = socket.socket.connect, socket.socket.connect_ex

    def allowed(sock, addr) -> bool:
        if sock.family == getattr(socket, "AF_UNIX", None):
            return True
        host = addr[0] if isinstance(addr, tuple) else str(addr)
        return host in LOOPBACK or host == PROXY_HOST

    def connect(self, addr):
        if not allowed(self, addr):
            _write(OUT / "connects.jsonl", {"ts": time.time(), "addr": repr(addr)})
            raise ConnectionRefusedError(f"mouseion: offline trial, {addr!r} refused")
        return orig(self, addr)

    def connect_ex(self, addr):
        if not allowed(self, addr):
            _write(OUT / "connects.jsonl", {"ts": time.time(), "addr": repr(addr), "ex": True})
            return 111
        return orig_ex(self, addr)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex


def install_tap() -> None:
    from agentlab.agents.generic_agent import generic_agent_prompt as gap
    from agentlab.agents.generic_agent.generic_agent import GenericAgent
    from agentlab.experiments import loop
    from agentlab.llm.llm_utils import ParseError

    counter = {"obs": 0, "env": 0}
    raw_pre = GenericAgent.obs_preprocessor

    def obs_preprocessor(self, obs):
        out = raw_pre(self, obs)
        shot = obs.get("screenshot")
        entry = {"kind": "obs", "n": counter["obs"], **{k: obs.get(k) for k in OBS_KEYS if k in obs},
                 "screenshot": None if shot is None else {"shape": list(getattr(shot, "shape", [])),
                                                          "sha256": hashlib.sha256(bytes(shot)).hexdigest()},
                 "texts": {k: out.get(k) for k in ("axtree_txt", "pruned_html", "dom_txt")}}
        counter["obs"] += 1
        _write(WORLD, entry)
        return out

    GenericAgent.obs_preprocessor = obs_preprocessor

    raw_reset, raw_step = loop.StepInfo.from_reset, loop.StepInfo.from_step

    def from_reset(self, env, seed, obs_preprocessor):
        r = raw_reset(self, env, seed, obs_preprocessor)
        _write(WORLD, {"kind": "env", "n": counter["env"], "op": "reset", "seed": seed, "reward": self.reward,
                       "terminated": self.terminated, "truncated": self.truncated})
        counter["env"] += 1
        return r

    def from_step(self, env, action, obs_preprocessor):
        try:
            r = raw_step(self, env, action, obs_preprocessor)
        except Exception as e:
            _write(WORLD, {"kind": "env", "n": counter["env"], "op": "step", "action": action,
                           "exception": f"{type(e).__name__}: {e}"})
            counter["env"] += 1
            raise
        _write(WORLD, {"kind": "env", "n": counter["env"], "op": "step", "action": action, "reward": self.reward,
                       "raw_reward": self.raw_reward, "terminated": self.terminated, "truncated": self.truncated,
                       "task_info": self.task_info})
        counter["env"] += 1
        return r

    loop.StepInfo.from_reset, loop.StepInfo.from_step = from_reset, from_step

    raw_parse = gap.MainPrompt._parse_answer

    def _parse_answer(self, text_answer):
        try:
            d = raw_parse(self, text_answer)
        except ParseError as e:
            _write(WORLD, {"kind": "parse", "error": str(e)})
            raise
        except Exception as e:
            _write(WORLD, {"kind": "parse", "exception": f"{type(e).__name__}: {e}"})
            raise
        _write(WORLD, {"kind": "parse", "result": d})
        return d

    gap.MainPrompt._parse_answer = _parse_answer


def main() -> int:
    task = sys.argv[1] if len(sys.argv) > 1 else "smoke"
    tasks = {t["name"]: t for t in json.loads((HERE / "tasks.json").read_text("utf-8"))}
    if task not in tasks:
        raise SystemExit(f"unknown task {task!r}: {', '.join(tasks)}")
    t = tasks[task]
    OUT.mkdir(parents=True, exist_ok=True)
    guard()

    import importlib.metadata as md

    import bgym
    from agentlab.agents.generic_agent.agent_configs import FLAGS_GPT_4o
    from agentlab.agents.generic_agent.generic_agent import GenericAgentArgs
    from dataclasses import asdict

    from agentlab.experiments.loop import EnvArgs, ExpArgs
    from agentlab.llm.chat_api import SelfHostedModelArgs

    model = os.environ.get("MOUSEION_MODEL", "z-ai/glm-5.3-flash")
    max_new = int(os.environ.get("MAX_NEW_TOKENS", "16384"))
    agent_args = GenericAgentArgs(
        chat_model_args=SelfHostedModelArgs(model_name=model, backend="vllm", max_total_tokens=128_000,
                                            max_input_tokens=100_000, max_new_tokens=max_new),
        flags=deepcopy(FLAGS_GPT_4o))
    benchmark = bgym.DEFAULT_BENCHMARKS["miniwob"]()
    agent_args.set_benchmark(benchmark, demo_mode=False)
    # Study.__post_init__'s _convert_env_args: BrowserGym's EnvArgs as AgentLab's (agentlab.experiments.study isn't
    # imported: it imports browsergym.webarena, which downloads NLTK data at import time; the trial is offline)
    env_args = next(EnvArgs(**asdict(e)) for e in benchmark.env_args_list if e.task_name == t["task_name"])
    if "seed" in t and t["seed"] != env_args.task_seed:
        raise SystemExit(f"tasks.json's seed {t['seed']} is not the benchmark's {env_args.task_seed}")

    WORLD.write_text("", encoding="utf-8")
    install_tap()
    _write(WORLD, {"kind": "header", "task": task, "task_name": env_args.task_name, "seed": env_args.task_seed,
                   "max_steps": env_args.max_steps, "model": model, "base_url": os.environ.get("VLLM_API_URL"),
                   "chat_model_args": {k: v for k, v in vars(agent_args.chat_model_args).items()},
                   "flags": agent_args.flags.asdict(), "max_retry": agent_args.max_retry,
                   "versions": {p: md.version(p) for p in ("agentlab", "browsergym-core", "browsergym-miniwob",
                                                            "playwright", "openai", "tiktoken", "beautifulsoup4",
                                                            "lxml", "pyparsing")},
                   "miniwob_url": os.environ.get("MINIWOB_URL")})

    exp = ExpArgs(agent_args=agent_args, env_args=env_args)
    result: dict = {"task": task}
    try:
        agent_args.prepare()
        exp.prepare(OUT / "exp")
        exp.run()
        agent_args.close()
        summary = json.loads((Path(exp.exp_dir) / "summary_info.json").read_text("utf-8"))
        result.update(summary=summary, err_msg=exp.err_msg)
    except Exception as e:  # noqa: BLE001
        result.update(error=f"{type(e).__name__}: {e}", trace=traceback.format_exc())
    _write(WORLD, {"kind": "end", **{k: v for k, v in result.items() if k != "task"}})
    (OUT / "result.json").write_text(json.dumps(plain(result), indent=1, default=repr), encoding="utf-8")
    print(json.dumps({k: result.get(k) for k in ("task", "err_msg", "error")}), flush=True)
    return 0 if "error" not in result else 1


if __name__ == "__main__":
    sys.exit(main())
