"""R&D-Agent 1.0.0 as `rdagent data_science` starts it, plus Mouseion's world log.

    python mouseion_rd-agent.py --competition <task> --loop-n <n>

is `rdagent data_science --competition <task> --loop-n <n>` (the console script `rdagent = rdagent.app.cli:app`, a
Typer app reading sys.argv[1:]; it loads `.env` from the working directory first, and there is none), with observers
around R&D-Agent's own functions where its code meets the world. None changes an argument, a return value or the
order of anything R&D-Agent does; none touches the model's requests. They write one JSON line per event to
$MOUSEION_WORLD_LOG (default `mouseion-world.jsonl` in the working directory):

  {"kind": "start", ...}         argv, Python, package versions, the working directory, R&D-Agent's settings as its
                                 pydantic settings parsed them (DS_RD_SETTING, RD_AGENT_SETTINGS, the LLM settings,
                                 the CoSTEER settings; no key among them: the sandbox's key is a placeholder)
  {"kind": "exec", ...}          each LocalEnv._run (the subprocess R&D-Agent starts in the code environment): the
                                 command as R&D-Agent built it, the workspace, the environment it added, and the raw
                                 answer: the combined stdout/stderr text and the exit code, before R&D-Agent's
                                 timeout note, truncation, filtering or path replacement
  {"kind": "env_run", ...}       each Env.run: what R&D-Agent's cache and retry layer made of it: whether the answer
                                 came from its pickle cache (no exec line before it) and the EnvResult it returns
                                 (full_stdout with R&D-Agent's own additions, exit code, running_time: the wall
                                 clock, a world value), then the workspace's files after the run (name, size,
                                 sha256; for scores.csv and submission.csv the text; for trace.log the lines
                                 R&D-Agent's check reads: those with "openat")
  {"kind": "scores", ...}        after each run that leaves a scores.csv: the values R&D-Agent's checks and prompts
                                 take from it through pandas (str(DataFrame), the column list, the index checks, the
                                 NaN rows, the ensemble value's str/round(3), or the exception's text), computed here
                                 by the same pandas; the copy uses them as world values (NOTES.md: pandas renderings)
  {"kind": "description", ...}   the competition's description.md as R&D-Agent read it (DataScienceScen._get_description)
  {"kind": "data_folder", ...}   describe_data_folder_v2's input files (name, size, sha256) and its returned text
                                 (pandas' description of the CSVs; a world value for the copy as well)
  {"kind": "embed", ...}         each embedding call's inputs and R&D-Agent's distance matrix (numpy), for checks
  {"kind": "tokens", ...}        each token count R&D-Agent makes (LiteLLM's token_counter over the messages, used by
                                 filter_redundant_text to decide whether a long stdout needs its LLM filter): the
                                 messages' sha256 and length and the count (tiktoken's; the copy has no tokenizer)
  {"kind": "test_eval", ...}     the sample submission file's name R&D-Agent finds in the task folder, and whether its
                                 test evaluation is enabled (no eval/ folder here), once per distinct answer
  {"kind": "evolve_step", ...}   after each step of a CoSTEER evolve loop: the wall clock since develop() began and
                                 its limit (get_develop_max_seconds), which R&D-Agent checks to stop evolving
  {"kind": "rank"/"rank_pick"}   the hypothesis ranking pandas computes (Series.to_string, the sorted order) and the
                                 index R&D-Agent picks from its md5, for checks: the copy computes both itself
  {"kind": "end", "error": ...}  when the CLI returns or raises

The copy (harnesses/rd-agent/1.0.0/run.py replay --world <this log>) rebuilds the model's text from these.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

LOG = Path(os.environ.get("MOUSEION_WORLD_LOG", "mouseion-world.jsonl"))
_lock = threading.Lock()
_seq = [0]


def _write(entry: dict) -> None:
    with _lock:
        _seq[0] += 1
        entry = {"n": _seq[0], "ts": time.time(), **entry}
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=repr) + "\n")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _files(root: Path) -> list[dict]:
    out = []
    if not root.is_dir():
        return out
    for p in sorted(root.rglob("*")):
        try:
            if p.is_symlink():
                out.append({"path": str(p.relative_to(root)), "symlink": os.readlink(p)})
            elif p.is_file():
                out.append({"path": str(p.relative_to(root)), "size": p.stat().st_size, "sha256": _sha(p)})
        except OSError as e:
            out.append({"path": str(p.relative_to(root)), "error": repr(e)})
    return out


def _scores(fp: Path) -> dict:
    """What R&D-Agent reads from scores.csv through pandas (pipeline/eval.py, runner/eval.py, runner/__init__.py,
    the feedback and proposal prompts), computed by the same pandas the run uses."""
    import pandas as pd

    out: dict = {"text": fp.read_text(errors="replace")}
    try:
        df = pd.read_csv(fp, index_col=0)
    except Exception as e:  # noqa: BLE001
        out["read_error"] = str(e)
        out["read_error_type"] = type(e).__name__
        return out
    out["str"] = str(df)
    out["columns"] = [str(c) for c in df.columns.tolist()]
    out["columns_repr"] = repr(df.columns.tolist())
    out["index"] = [str(i) for i in df.index.tolist()]
    out["index_unique"] = bool(df.index.is_unique)
    try:
        out["any_null"] = bool(df.isnull().values.any())
        if out["any_null"]:
            out["nan_rows_str"] = str(df[df.isnull().any(axis=1)])
    except Exception as e:  # noqa: BLE001
        out["null_error"] = str(e)
    try:
        v = df.loc["ensemble"].iloc[0]
        out["ensemble"] = {"str": str(v), "repr": repr(v), "type": type(v).__name__}
        try:
            out["ensemble"]["round3_str"] = str(v.round(3))
        except Exception as e:  # noqa: BLE001
            out["ensemble"]["round3_error"] = str(e)
    except Exception as e:  # noqa: BLE001
        out["ensemble_error"] = f"{type(e).__name__}: {e}"
    return out


def install() -> None:
    from importlib.metadata import version

    import rdagent.utils.env as E

    versions = {}
    for p in ("rdagent", "litellm", "openai", "httpx", "pandas", "numpy", "scikit-learn", "jinja2", "tiktoken",
              "pydantic", "pydantic-settings", "regex"):
        try:
            versions[p] = version(p)
        except Exception:  # noqa: BLE001
            versions[p] = None
    settings = {}
    try:
        from rdagent.app.data_science.conf import DS_RD_SETTING
        from rdagent.core.conf import RD_AGENT_SETTINGS
        from rdagent.oai.llm_conf import LLM_SETTINGS
        settings["DS_RD_SETTING"] = DS_RD_SETTING.model_dump(mode="json")
        settings["RD_AGENT_SETTINGS"] = RD_AGENT_SETTINGS.model_dump(mode="json")
        llm = LLM_SETTINGS.model_dump(mode="json")
        settings["LLM_SETTINGS"] = {k: ("<set>" if "key" in k.lower() and v else v) for k, v in llm.items()}
    except Exception as e:  # noqa: BLE001
        settings["error"] = repr(e)
    _write({"kind": "start", "argv": sys.argv[1:], "python": sys.version.split()[0], "cwd": os.getcwd(),
            "versions": versions, "settings": settings,
            "env": {k: v for k, v in os.environ.items() if k.startswith(("DS_", "CHAT_", "EMBEDDING_", "REASONING",
                                                                       "LITELLM", "OPENAI_API_BASE", "OPENAI_BASE"))}})

    state = threading.local()

    raw_run = E.LocalEnv._run

    def observed_raw(self, entry=None, local_path=None, env=None, running_extra_volume=None, **kw):
        state.execs = getattr(state, "execs", 0) + 1
        args = (entry, local_path, env) if running_extra_volume is None else (entry, local_path, env,
                                                                              running_extra_volume)
        t0 = time.time()
        try:
            out, rc = raw_run(self, *args, **kw)
        except BaseException as e:
            _write({"kind": "exec", "entry": entry, "local_path": local_path, "env": env, "error": repr(e)})
            raise
        _write({"kind": "exec", "entry": entry, "local_path": local_path, "env": env,
                "timeout": self.conf.running_timeout_period, "extra_volumes": self.conf.extra_volumes,
                "running_extra_volume": dict(running_extra_volume or {}),
                "output": out, "exit_code": rc, "wall": time.time() - t0})
        return out, rc

    E.LocalEnv._run = observed_raw

    env_run = E.Env.run

    def observed_env_run(self, entry=None, local_path=".", *a, **k):
        before = getattr(state, "execs", 0)
        r = env_run(self, entry, local_path, *a, **k)
        root = Path(local_path)
        entry_ = {"kind": "env_run", "entry_arg": entry, "local_path": local_path,
                  "cache": "miss" if getattr(state, "execs", 0) > before else "hit",
                  "enable_cache": self.conf.enable_cache, "timeout": self.conf.running_timeout_period,
                  "full_stdout": r.full_stdout, "exit_code": r.exit_code, "running_time": r.running_time,
                  "files": _files(root)}
        for name in ("scores.csv", "submission.csv"):
            if (root / name).is_file():
                entry_[name] = (root / name).read_text(errors="replace")
        if (root / "trace.log").is_file():
            entry_["trace_openat"] = [ln for ln in (root / "trace.log").read_text(errors="replace").splitlines()
                                      if "openat" in ln]
        _write(entry_)
        if (root / "scores.csv").is_file():
            _write({"kind": "scores", "local_path": local_path, **_scores(root / "scores.csv")})
        return r

    E.Env.run = observed_env_run

    import rdagent.scenarios.data_science.scen as scen_mod

    describe = scen_mod.describe_data_folder_v2

    def observed_describe(base_path, *a, **k):
        text = describe(base_path, *a, **k)
        _write({"kind": "data_folder", "base_path": str(base_path), "args": [repr(x) for x in a],
                "kwargs": {kk: repr(v) for kk, v in k.items()}, "files": _files(Path(base_path)), "text": text})
        return text

    scen_mod.describe_data_folder_v2 = observed_describe

    get_desc = scen_mod.DataScienceScen._get_description

    def observed_desc(self):
        text = get_desc(self)
        _write({"kind": "description", "competition": self.competition, "text": text})
        return text

    scen_mod.DataScienceScen._get_description = observed_desc

    try:
        import rdagent.components.coder.CoSTEER.knowledge_management as km
        dist = km.calculate_embedding_distance_between_str_list

        def observed_dist(source, target, *a, **k):
            r = dist(source, target, *a, **k)
            _write({"kind": "embed", "source": list(source), "target": list(target),
                    "distance": [[float(x) for x in row] for row in r]})
            return r

        km.calculate_embedding_distance_between_str_list = observed_dist
    except Exception as e:  # noqa: BLE001
        _write({"kind": "note", "text": f"embedding observer not installed: {e!r}"})

    try:
        from rdagent.oai.backend.litellm import LiteLLMAPIBackend
        count = LiteLLMAPIBackend._calculate_token_from_messages

        def observed_count(self, messages):
            n = count(self, messages)
            text = json.dumps(messages, ensure_ascii=False)
            _write({"kind": "tokens", "sha256": hashlib.sha256(text.encode()).hexdigest(), "chars": len(text),
                    "tokens": n})
            return n

        LiteLLMAPIBackend._calculate_token_from_messages = observed_count
    except Exception as e:  # noqa: BLE001
        _write({"kind": "note", "text": f"token observer not installed: {e!r}"})

    try:
        import rdagent.scenarios.data_science.test_eval as TE
        seen: set = set()
        sub_name, enabled = TE.TestEvalBase.get_sample_submission_name, TE.TestEval.enabled

        def observed_sub_name(self, competition):
            r = sub_name(self, competition)
            if ("sub", competition, r) not in seen:
                seen.add(("sub", competition, r))
                _write({"kind": "test_eval", "competition": competition, "sample_submission_name": r})
            return r

        def observed_enabled(self, competition):
            r = enabled(self, competition)
            if ("en", competition, r) not in seen:
                seen.add(("en", competition, r))
                _write({"kind": "test_eval", "competition": competition, "enabled": bool(r)})
            return r

        TE.TestEvalBase.get_sample_submission_name = observed_sub_name
        TE.TestEval.enabled = observed_enabled
    except Exception as e:  # noqa: BLE001
        _write({"kind": "note", "text": f"test_eval observer not installed: {e!r}"})

    try:
        # CoSTEER.develop stops evolving when the wall clock since its start passes get_develop_max_seconds(): the
        # copy needs the clock (a world value) at each check. Logged after each step the evolve agent yields.
        import rdagent.components.coder.CoSTEER as C
        from rdagent.core.evolving_agent import RAGEvoAgent
        develop, evolve = C.CoSTEER.develop, RAGEvoAgent.multistep_evolve

        def observed_develop(self, exp):
            prev = getattr(state, "develop", None)
            state.develop = {"start": time.time(), "cls": type(self).__name__,
                             "max_seconds": self.get_develop_max_seconds()}
            try:
                return develop(self, exp)
            finally:
                state.develop = prev

        def observed_evolve(self, evo, eva):
            for i, x in enumerate(evolve(self, evo, eva)):
                d = getattr(state, "develop", None) or {}
                _write({"kind": "evolve_step", "developer": d.get("cls"), "step": i,
                        "elapsed": time.time() - d["start"] if "start" in d else None,
                        "max_seconds": d.get("max_seconds")})
                yield x

        C.CoSTEER.develop = observed_develop
        RAGEvoAgent.multistep_evolve = observed_evolve
    except Exception as e:  # noqa: BLE001
        _write({"kind": "note", "text": f"evolve observer not installed: {e!r}"})

    try:
        import rdagent.scenarios.data_science.proposal.exp_gen.proposal as P
        cls = P.DSProposalV2ExpGen
        top, pick = cls.compute_top_scores, cls.select_hypothesis

        def observed_top(self, *a, **k):
            r = top(self, *a, **k)
            _write({"kind": "rank", "to_string": r.to_string(), "index": [str(i) for i in r.index],
                    "values": [repr(float(v)) for v in r.values]})
            return r

        def observed_pick(self, *a, **k):
            r = pick(self, *a, **k)
            _write({"kind": "rank_pick", "index": int(r),
                    "scen_prob_multiplier": getattr(self, "scen_prob_multiplier", None)})
            return r

        cls.compute_top_scores, cls.select_hypothesis = observed_top, observed_pick
    except Exception as e:  # noqa: BLE001
        _write({"kind": "note", "text": f"rank observer not installed: {e!r}"})


def main() -> int:
    install()
    from rdagent.app.cli import app

    try:
        app(args=sys.argv[1:] if sys.argv[1:2] == ["data_science"] else ["data_science", *sys.argv[1:]],
            prog_name="rdagent", standalone_mode=False)
    except BaseException as e:  # noqa: BLE001
        _write({"kind": "end", "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()})
        raise
    _write({"kind": "end", "error": None})
    return 0


if __name__ == "__main__":
    sys.exit(main())
