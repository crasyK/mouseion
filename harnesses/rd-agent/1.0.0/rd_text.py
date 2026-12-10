"""R&D-Agent 1.0.0's text: what its Python code makes of prompts, replies and run outputs, ported for the copy.

- `Templates.r(uri, **ctx)`: rdagent/utils/agent/tpl.py's T(uri).r(): Jinja2 (StrictUndefined, includes by URI) over
  prompts.yaml, then `.strip("\\n")` and "\\n\\n\\n" → "\\n\\n" until none is left.
- `JSONParser`, `code_block`: rdagent/oai/backend/base.py's reply parsers; `python_agent_out`: utils/agent/ret.py.
- `validate_target`: pydantic's TypeAdapter(json_target_type).validate_json for the target types the loop uses.
- `filter_redundant_text`, `shrink_text`, `env_stdout`: rdagent/utils (`regex` there, `re` here: the patterns use
  nothing where the two differ; NOTES.md gap), utils/fmt.py, utils/env.py's EnvResult.stdout and path replacement.
- The objects the templates read (feedback, hypothesis, task, workspace, experiment) with R&D-Agent's __str__ texts.

Ported from R&D-Agent (rdagent 1.0.0, MIT License, Copyright (c) Microsoft Corporation).
"""
from __future__ import annotations

import difflib
import fnmatch
import hashlib
import io
import json
import re
import tokenize
from typing import Any

import jinja2

# ---------------------------------------------------------------- templates


class Templates:
    def __init__(self, files: dict[str, Any]) -> None:
        self.files = files
        self.env = jinja2.Environment(undefined=jinja2.StrictUndefined,
                                      loader=jinja2.FunctionLoader(self._load))

    def get(self, uri: str) -> str:
        path, _, trace = uri.partition(":")
        x = self.files[path]
        for k in trace.split(".") if trace else []:
            x = x[k]
        return x

    def _load(self, uri: str) -> str:
        return self.get(uri)

    def r(self, uri: str, **ctx: Any) -> str:
        out = self.env.from_string(self.get(uri)).render(**ctx).strip("\n")
        while "\n\n\n" in out:
            out = out.replace("\n\n\n", "\n\n")
        return out


# ---------------------------------------------------------------- reply parsing


class JSONDecodeFailure(Exception):
    """JSONParser.parse's json.JSONDecodeError (its `message` attribute R&D-Agent's retry loop reads)."""

    def __init__(self, message: str, has_json_hint: bool) -> None:
        super().__init__(message)
        self.message = message
        self.has_json_hint = has_json_hint


def _direct_parse(content: str) -> str:
    try:
        json.loads(content)
        return content
    except json.JSONDecodeError as e:
        if "Extra data" in str(e):
            obj, _ = json.JSONDecoder().raw_decode(content)
            return json.dumps(obj)
        raise


def _from_code_block(content: str) -> str:
    m = re.search(r"```json\s*(.*?)\s*```", content, re.DOTALL)
    if not m:
        raise json.JSONDecodeError("No JSON code block found", content, 0)
    return _direct_parse(m.group(1).strip())


def fix_python_booleans(s: str) -> str:
    repl = {"True": "true", "False": "false", "None": "null"}
    try:
        out = []
        for tok in tokenize.generate_tokens(io.StringIO(s).readline):
            out.append(repl[tok.string] if tok.type == tokenize.NAME and tok.string in repl else tok.string)
        return "".join(out)
    except (tokenize.TokenError, json.JSONDecodeError, SyntaxError):
        # CPython 3.11's tokenize raises TokenError where 3.12+ raises SyntaxError for some inputs (NOTES.md gap)
        for py, js in repl.items():
            s = re.sub(rf"\b{py}\b", js, s)
        return s


def _fix_syntax(content: str) -> str:
    return _direct_parse(fix_python_booleans(content))


def _combined(content: str) -> str:
    fixed = fix_python_booleans(content)
    m = re.search(r"```json\s*(.*?)\s*```", fixed, re.DOTALL)
    if m:
        fixed = m.group(1).strip()
    return _direct_parse(fixed)


JSON_HINT = ("Failed to parse JSON after all attempts, maybe because 'messages' must contain the word 'json' in some "
             "form")


def json_parse(content: str, add_json_in_prompt: bool) -> str:
    for strategy in (_direct_parse, _from_code_block, _fix_syntax, _combined):
        try:
            return strategy(content)
        except json.JSONDecodeError:
            continue
    if not add_json_in_prompt:
        raise JSONDecodeFailure(JSON_HINT, True)
    raise JSONDecodeFailure("Failed to parse JSON after all attempts", False)


def checked_json(reply: dict[str, Any], add_json_in_prompt: bool) -> str:
    """JSONParser.parse over the engine's lenient reading of the reply (`reply_check {lenient: [fence, prose,
    literals]}`): the value written back (`output_text`), or JSONParser's failure."""
    if "output_text" in reply:
        return reply["output_text"]
    if not add_json_in_prompt:
        raise JSONDecodeFailure(JSON_HINT, True)
    raise JSONDecodeFailure("Failed to parse JSON after all attempts", False)


def python_agent_out(resp: str) -> str:
    m = re.search(r".*```[Pp]ython\n(.*?)\n```.*", resp, re.DOTALL)
    if m:
        return re.sub(r"</?code>", "", m.group(1), flags=re.IGNORECASE)
    return resp


# ---------------------------------------------------------------- pydantic's validate_json, for the target types used

class ValidationFailed(Exception):
    pass


def _is_int(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    return isinstance(v, float) and v.is_integer()


class U(tuple):
    """A union of types: any member."""


def _ok(v: Any, t: Any) -> bool:
    """pydantic 2 lax mode over JSON input, for str / int / bool / list[str] / dict[str, X] / unions of them."""
    if isinstance(t, U):
        return any(_ok(v, m) for m in t)
    if t == "str":
        return isinstance(v, str)
    if t == "int":
        return _is_int(v) or (isinstance(v, str) and re.fullmatch(r"\s*[+-]?\d+\s*", v) is not None)
    if t == "bool":
        if isinstance(v, bool):
            return True
        if _is_int(v):
            return v in (0, 1)
        return isinstance(v, str) and v.strip().lower() in ("0", "off", "f", "false", "n", "no", "1", "on", "t",
                                                            "true", "y", "yes")
    if t == "any":
        return True
    kind, arg = t
    if kind == "list":
        return isinstance(v, list) and all(_ok(x, arg) for x in v)
    if kind == "dict":
        return isinstance(v, dict) and all(_ok(x, arg) for x in v.values())
    raise ValueError(t)


TARGETS = {  # json_target_type in R&D-Agent's calls, spelled for _ok
    "Dict[str, str | int | bool]": ("dict", U(("str", "int", "bool"))),
    "Dict[str, Dict[str, str]]": ("dict", ("dict", "str")),
    "Dict[str, Dict[str, str | Dict[str, str | int]]]": ("dict", ("dict", U(("str", ("dict", U(("str", "int"))))))),
    "Dict[str, str | List[str] | Dict[str, str]]": ("dict", U(("str", ("list", "str"), ("dict", "str")))),
    "Dict[str, str | bool | int]": ("dict", U(("str", "bool", "int"))),
    "dict": ("dict", "any"),
}


def validate_target(text: str, target: str) -> None:
    try:
        v = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValidationFailed(f"invalid JSON: {e}") from e
    if not _ok(v, TARGETS[target]):
        raise ValidationFailed(f"validation error for {target}")


# ---------------------------------------------------------------- run outputs

def md5_hash(s: str) -> str:
    return hashlib.md5(s.encode("utf-8"), usedforsecurity=False).hexdigest()


PROGRESS_BAR = r"""(
        \d+/\d+\s+[━]+\s+\d+s?\s+\d+ms/step.*?\u0008+ |  # e.g. "10/100 ━━━━━━ 3s 50ms/step"
        \d+/\d+\s+[━]+\s+\d+s?\s+\d+ms/step |            # e.g. "10/100 ━━━━━━ 3s 50ms/step" (no backspaces)
        \d+/\d+\s+[━]+\s+\d+s?\s+\d+ms/step.* |           # e.g. partial lines
        \d+/\d+\s+[━]+.*?\u0008+ |                       # e.g. with backspaces
        \d+/\d+\s+[━]+.* |                                # e.g. partial bars
        [ ]*\u0008+ |                                     # stray backspaces
        \d+%\|[█▏▎▍▌▋▊▉]+\s+\|\s+\d+/\d+\s+\[\d{2}:\d{2}<\d{2}:\d{2},\s+\d+\.\d+it/s\] |  # tqdm‐style
        \d+%\|[█]+\|\s+\d+/\d+\s+\[\d{2}:\d{2}<\d{2}:\d{2},\s*\d+\.\d+it/s\]
    )"""


def trim_redundant(stdout: str) -> str:
    """rdagent/utils/__init__.py filter_redundant_text's regex part: escape codes, progress bars, blank runs, lines
    repeated more than a tenth of the time (or 10). The model's part is rd_loop.Loop.filter_redundant_text."""
    s = re.sub(r"\x1B\[[0-?]*[ -/]*[@-~]", "", stdout)
    s = re.sub(PROGRESS_BAR, "", s, flags=re.VERBOSE)
    s = re.sub(r"\s*\n", "\n", s)
    lines = s.splitlines()
    counts: dict[str, int] = {}
    for line in lines:
        counts[line] = counts.get(line, 0) + 1
    return "\n".join(line for line in lines if counts[line] <= max(len(lines) // 10, 10))


def try_regex_sub(pattern: Any, text: str, replace_with: str = "") -> str:
    """try_regex_sub: a pattern that fails is skipped (R&D-Agent uses the `regex` module with a 120 s timeout; the
    copy `re`: NOTES.md gap 13)."""
    try:
        return re.sub(pattern, replace_with, text)
    except Exception:  # noqa: BLE001
        return text


def shrink_text(text: str, context_lines: int = 200, line_len: int = 5000, *, row_shrink: bool = True,
                col_shrink: bool = True) -> str:
    lines = text.splitlines()
    total = len(lines)
    new = []
    for line in lines:
        if col_shrink and len(line) > line_len:
            line = (f"{line[:line_len // 2]}... ({len(line) - line_len} chars are hidden) ..."
                    f"{line[- line_len + line_len // 2:]}")
        new.append(line)
    lines = new
    if not row_shrink or total <= context_lines:
        return "\n".join(lines)
    half = context_lines // 2
    return (f"{chr(10).join(lines[:half])}\n... ({total - half * 2} lines are hidden) ...\n"
            f"{chr(10).join(lines[-half:])}")


def remove_eda_part(stdout: str) -> str:
    return re.sub(r"=== Start of EDA part ===(.*)=== End of EDA part ===", "", stdout, flags=re.DOTALL)


def generate_diff_from_dict(d1: dict, d2: dict, pattern: str = "*.py") -> list[str]:
    out: list[str] = []
    for f in sorted(set(d1) | set(d2)):
        if not fnmatch.fnmatch(f, pattern):
            continue
        diff = list(difflib.unified_diff(d1.get(f, "").splitlines(keepends=True), d2.get(f, "").splitlines(keepends=True),
                                         fromfile=f if f in d1 else f + " (empty file)",
                                         tofile=f if f in d2 else f + " (empty file)"))
        out.extend(diff)
    return out


def convert2bool(value: Any) -> bool:
    if isinstance(value, str):
        v = value.lower().strip()
        if v in ("true", "yes", "ok"):
            return True
        if v in ("false", "no"):
            return False
        raise ValueError(f"Can not convert {value} to bool")
    if isinstance(value, bool):
        return value
    raise ValueError(f"Unknown value type {value} to bool")


# ---------------------------------------------------------------- the objects the templates read

class NpFloat:
    """A numpy float64 scalar as R&D-Agent's templates print it (str: the shortest repr, numpy 2)."""

    def __init__(self, s: str, round3: str | None = None) -> None:
        self.s, self.r3 = s, round3
        self.v = float(s)

    def __str__(self) -> str:
        return self.s

    def round(self, n: int) -> "NpFloat":
        assert n == 3 and self.r3 is not None
        return NpFloat(self.r3)

    def __bool__(self) -> bool:
        return self.v != 0.0

    def __float__(self) -> float:
        return self.v


class _Row:
    def __init__(self, v: NpFloat) -> None:
        self.iloc = [v]


class ScoreFrame:
    """exp.result: pandas' DataFrame of scores.csv, as the world log rendered it (NOTES.md gap: pandas renderings)."""

    def __init__(self, entry: dict[str, Any]) -> None:
        self.entry = entry
        e = entry.get("ensemble")
        self._ens = NpFloat(e["str"], e.get("round3_str")) if isinstance(e, dict) else None
        self.loc = {"ensemble": _Row(self._ens)} if self._ens is not None else {}

    def __str__(self) -> str:
        return self.entry["str"]


class Hypothesis:
    def __init__(self, hypothesis: str | None, reason: str | None = None) -> None:
        self.hypothesis, self.reason = hypothesis, reason

    def __str__(self) -> str:
        return f"Hypothesis: {self.hypothesis}\nReason: {self.reason}"


class DSHypothesis(Hypothesis):
    def __init__(self, component: str, hypothesis: str | None = None, reason: str | None = None,
                 problem_name: str | None = None, problem_desc: str | None = None,
                 problem_label: str = "FEEDBACK_PROBLEM", appendix: str | None = None) -> None:
        super().__init__(hypothesis, reason)
        self.component, self.problem_name, self.problem_desc = component, problem_name, problem_desc
        self.problem_label, self.appendix = problem_label, appendix

    def __str__(self) -> str:
        if self.hypothesis is None:
            return f"No hypothesis available. Trying to construct the first runnable {self.component} component."
        lines = []
        if self.problem_name is not None:
            lines.append(f"Target Problem Name: {self.problem_name}")
        if self.problem_desc is not None:
            lines.append(f"Target Problem: {self.problem_desc}")
        lines.append(f"Chosen Component: {self.component}")
        lines.append(f"Hypothesis: {self.hypothesis}")
        if self.reason is not None:
            lines.append(f"Reason: {self.reason}")
        if self.appendix is not None:
            lines.append(f"Appendix: {self.appendix}")
        return "\n".join(lines)


class ExperimentFeedback:
    def __init__(self, reason: str, *, decision: bool, code_change_summary: str | None = None,
                 eda_improvement: str | None = None, exception: Exception | None = None) -> None:
        self.decision, self.eda_improvement, self.reason = decision, eda_improvement, reason
        self.exception, self.code_change_summary = exception, code_change_summary

    def __bool__(self) -> bool:
        return bool(self.decision)

    def __str__(self) -> str:
        res = f"Decision: {self.decision}\nReason: {self.reason}"
        if self.code_change_summary is not None:
            res += "\nCode Change Summary: " + self.code_change_summary
        return res

    @classmethod
    def from_exception(cls, e: Exception) -> "ExperimentFeedback":
        return cls(decision=False, reason=f"The experiment fails due to {e!s}", exception=e)


class HypothesisFeedback(ExperimentFeedback):
    def __init__(self, reason: str, decision: bool, code_change_summary: str = "", *, observations: str | None = None,
                 hypothesis_evaluation: str | None = None, new_hypothesis: str | None = None,
                 eda_improvement: str | None = None, acceptable: bool | None = None) -> None:
        super().__init__(reason, decision=decision, code_change_summary=code_change_summary,
                         eda_improvement=eda_improvement)
        self.observations, self.hypothesis_evaluation = observations, hypothesis_evaluation
        self.new_hypothesis, self.acceptable = new_hypothesis, acceptable

    def __str__(self) -> str:
        s = super().__str__()
        for label, v in (("Observations", self.observations), ("Hypothesis Evaluation", self.hypothesis_evaluation),
                         ("New Hypothesis", self.new_hypothesis), ("EDA Improvement", self.eda_improvement),
                         ("Overall Acceptable", self.acceptable)):
            if v is not None:
                s += f"\n{label}: {v}"
        return s


class SingleFeedback:
    """CoSTEERSingleFeedback (a dataclass: execution, return_checking, code, final_decision, raw_execution,
    source_feedback) and its subclasses' fields, built as `cls(**resp_dict)` builds them."""

    FIELDS: tuple[tuple[str, Any], ...] = (("execution", ...), ("return_checking", ...), ("code", ...),
                                           ("final_decision", None), ("raw_execution", ""), ("source_feedback", None))
    NAME = "CoSTEERSingleFeedback"

    def __init__(self, **kw: Any) -> None:
        names = [n for n, _ in self.FIELDS]
        for k in kw:
            if k not in names:
                raise TypeError(f"{self.NAME}.__init__() got an unexpected keyword argument '{k}'")
        missing = [n for n, d in self.FIELDS if d is ... and n not in kw]
        if missing:
            if len(missing) == 1:
                raise TypeError(f"{self.NAME}.__init__() missing 1 required positional argument: '{missing[0]}'")
            q = [f"'{m}'" for m in missing]   # CPython's format_missing
            names = f"{q[0]} and {q[1]}" if len(q) == 2 else f"{', '.join(q[:-1])}, and {q[-1]}"
            raise TypeError(f"{self.NAME}.__init__() missing {len(missing)} required positional arguments: {names}")
        for n, d in self.FIELDS:
            setattr(self, n, kw[n] if n in kw else ({} if n == "source_feedback" else d))

    def base_str(self) -> str:
        return (f"------------------Execution------------------\n{self.execution}\n"
                f"------------------Return Checking------------------\n"
                f"{self.return_checking if self.return_checking is not None else 'No return checking'}\n"
                f"------------------Code------------------\n{self.code}\n"
                f"------------------Final Decision------------------\n"
                f"This implementation is {'SUCCESS' if self.final_decision else 'FAIL'}.\n")

    def __str__(self) -> str:
        return self.base_str()

    def __bool__(self) -> bool:
        return bool(self.final_decision)

    def is_acceptable(self) -> bool:
        return bool(self.final_decision)


class DSCoderFeedback(SingleFeedback):
    FIELDS = SingleFeedback.FIELDS + (("requires_documentation_search", None), ("error_message", None))
    NAME = "DSCoderFeedback"

    @staticmethod
    def val_and_update_init_dict(data: dict) -> dict:
        if "final_decision" not in data:
            raise ValueError("'final_decision' is required")
        if isinstance(data["final_decision"], str):
            if data["final_decision"] in ("false", "False"):
                data["final_decision"] = False
            elif data["final_decision"] in ("true", "True"):
                data["final_decision"] = True
        if not isinstance(data["final_decision"], bool):
            raise ValueError(f"'final_decision' must be a boolean, not {py_type(data['final_decision'])}")
        for attr in ("execution", "return_checking", "code"):
            if data.get(attr) is not None and not isinstance(data[attr], str):
                data[attr] = json.dumps(data[attr], indent=2, ensure_ascii=False)
        if "requires_documentation_search" in data:
            v = data["requires_documentation_search"]
            if isinstance(v, str):
                if v in ("false", "False"):
                    data["requires_documentation_search"] = False
                elif v in ("true", "True"):
                    data["requires_documentation_search"] = True
                else:
                    raise ValueError("'requires_documentation_search' string value must be 'true', 'True', 'false', "
                                     f"or 'False', not '{v}'")
            elif v is not None and not isinstance(v, bool):
                raise ValueError(f"'requires_documentation_search' must be a boolean, string, or None, not {py_type(v)}")
        if "error_message" in data:
            v = data["error_message"]
            if v is not None and not isinstance(v, str):
                raise ValueError(f"'error_message' must be a string or None, not {py_type(v)}")
        return data

    def __str__(self) -> str:
        s = self.base_str()
        if self.requires_documentation_search is not None:
            s += ("-------------------Documentation Search Required------------------\n"
                  f"{self.requires_documentation_search}\n")
        if self.error_message is not None:
            if "### API Documentation Reference:" in self.error_message:
                s += ("-------------------Error Analysis & Documentation Search Results ------------------\n"
                      f"{self.error_message}\n")
            else:
                s += f"-------------------Error Message------------------\n{self.error_message}\n"
        return s

    @classmethod
    def merge(cls, fbs: list["DSCoderFeedback"]) -> "DSCoderFeedback":
        import copy
        fb = copy.deepcopy(fbs[0])
        fb.final_decision = all(f.final_decision for f in fbs)
        for attr in ("execution", "return_checking", "code"):
            setattr(fb, attr, "\n\n".join(getattr(f, attr) for f in fbs if getattr(f, attr) is not None))
        fb.source_feedback = {}
        for f in fbs:
            fb.source_feedback.update(f.source_feedback)
        errs = [f.error_message for f in fbs if f.error_message is not None]
        if errs:
            fb.error_message = "\n\n".join(errs)
        req = [f.requires_documentation_search for f in fbs if f.requires_documentation_search is not None]
        if req:
            fb.requires_documentation_search = any(req)
        return fb


class DSRunnerFeedback(SingleFeedback):
    FIELDS = SingleFeedback.FIELDS + (("acceptable", None), ("hyperparameter_tuning_decision", None),
                                      ("hyperparameter_tuning_suggestion", None), ("score", None))
    NAME = "DSRunnerFeedback"

    def is_acceptable(self) -> bool:
        if self.acceptable is not None:
            return bool(self.acceptable)
        return super().is_acceptable()

    def __str__(self) -> str:
        parts = ["### Execution", str(self.execution), "### Return Check",
                 self.return_checking if self.return_checking is not None else "No return checking",
                 "### Code", str(self.code), "### Validation Score",
                 f"{self.score}" if self.score else "Not available", "### Final Decision",
                 f"This implementation is {'PASSED' if self.acceptable else 'FAILED'}."]
        if self.hyperparameter_tuning_decision:
            parts.append("### Hyperparameter Tuning Suggestion")
            parts.append(str(self.hyperparameter_tuning_suggestion))
        return "\n".join(parts)

    @classmethod
    def merge(cls, fbs: list["DSRunnerFeedback"]) -> "DSRunnerFeedback":
        import copy
        fb = copy.deepcopy(fbs[0])
        fb.final_decision = all(f.final_decision for f in fbs)
        for attr in ("execution", "return_checking", "code"):
            setattr(fb, attr, "\n\n".join(getattr(f, attr) for f in fbs if getattr(f, attr) is not None))
        fb.source_feedback = {}
        for f in fbs:
            fb.source_feedback.update(f.source_feedback)
        return fb


def py_type(v: Any) -> str:
    """type(v) as Python prints it in an f-string, for JSON values."""
    return {bool: "<class 'bool'>", int: "<class 'int'>", float: "<class 'float'>", str: "<class 'str'>",
            list: "<class 'list'>", dict: "<class 'dict'>", type(None): "<class 'NoneType'>"}[type(v)]


class Task:
    def __init__(self, name: str, description: str = "") -> None:
        self.name, self.description = name, description
        self.user_instructions = None
        self.package_info: str | None = None

    def get_task_information(self) -> str:
        # rdagent/core/experiment.py: the user instructions are appended as str() ("None" when there are none)
        return f"Task Name: {self.name}\nDescription: {self.description}{self.user_instructions!s}"


class RunningInfo:
    def __init__(self) -> None:
        self.result: Any = None
        self.running_time: float | None = None


class Workspace:
    """FBWorkspace: file_dict, all_codes, change_summary, running_info; its path (a uuid4 folder) comes from the
    world log the first time it runs."""

    def __init__(self) -> None:
        self.file_dict: dict[str, str] = {}
        self.path: str | None = None
        self.change_summary: str | None = None
        self.running_info = RunningInfo()

    @staticmethod
    def format_code_dict(d: dict[str, str]) -> str:
        return "".join(f"\nFile Path: {k}\n```\n{d[k]}\n```" for k in sorted(d))

    @property
    def all_codes(self) -> str:
        return self.format_code_dict({k: v for k, v in self.file_dict.items() if k.endswith(".py") and "test" not in k})

    def inject(self, **files: str) -> None:
        for k, v in files.items():
            if v == "__DEL__":
                self.file_dict.pop(k, None)
            else:
                self.file_dict[k] = v


class Experiment:
    def __init__(self, tasks: list[list[Task]], hypothesis: DSHypothesis | None) -> None:
        self.pending_tasks_list = tasks
        self.hypothesis = hypothesis
        self.sub_tasks: list[Task] = []
        self.sub_workspace_list: list[Workspace | None] = []
        self.experiment_workspace = Workspace()
        self.running_info = RunningInfo()
        self.format_check_result = None
        self.local_selection: tuple[int, ...] | None = None
        self.user_instructions = None

    @property
    def result(self) -> Any:
        return self.running_info.result

    @result.setter
    def result(self, v: Any) -> None:
        self.running_info.result = v

    def __bool__(self) -> bool:
        return True
