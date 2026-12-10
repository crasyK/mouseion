"""The steps of AIDE ML 0.2.2 that turn the world into model text with AIDE's own libraries and Python (NOTES.md gaps
4 and 7): the code taken from a reply (extract_code: its regexes, `compile` under AIDE's Python, black 24.3.0) and
the data preview (utils/data_preview.generate: pandas 2.1.4, numpy 1.26.2, genson, humanize 4.8.0). Their outputs
depend on those versions (a newer Python accepts code 3.10 refuses; pandas formats numbers its own way), so the
replay runs them in a Python that has them, AIDE's own versions (runs/2026-12-10-aide-rec1/requirements-lock-py310.txt),
as a side process:

    <aide python> -I world.py extract    < {"text": ...}          -> {"code": ..., "plan": ...}
    <aide python> -I world.py preview <workspace dir>              -> {"text": ...}

run.py finds that Python in --aide-python or $MOUSEION_AIDE_PYTHON; without one it takes these texts from the
recording and says so. This file imports nothing from AIDE.

Ported from AIDE ML 0.2.2 (MIT License, Copyright (c) 2024 Weco AI Ltd).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


# ---------------------------------------------------------------- utils/response.py

def is_valid_python_script(script: str) -> bool:
    try:
        compile(script, "<string>", "exec")
        return True
    except SyntaxError:
        return False


def format_code(code: str) -> str:
    import black
    try:
        return black.format_str(code, mode=black.FileMode())
    except black.parsing.InvalidInput:  # type: ignore[attr-defined]
        return code


def extract_code(text: str) -> str:
    parsed = [m[1] for m in re.findall(r"```(python)?\n*(.*?)\n*```", text, re.DOTALL)]
    if len(parsed) == 0:
        matches = re.findall(r"^(```(python)?)?\n?(.*?)\n?(```)?$", text, re.DOTALL)
        if matches:
            parsed.append(matches[0][2])
    valid = [format_code(c) for c in parsed if is_valid_python_script(c)]
    return format_code("\n\n".join(valid))


def extract_text_up_to_code(s: str) -> str:
    if "```" not in s:
        return ""
    return s[: s.find("```")].strip()


# ---------------------------------------------------------------- utils/data_preview.py

code_files = {".py", ".sh", ".yaml", ".yml", ".md", ".html", ".xml", ".log", ".rst"}
plaintext_files = {".txt", ".csv", ".json", ".tsv"} | code_files


def get_file_len_size(f: Path) -> tuple[int, str]:
    import humanize
    if f.suffix in plaintext_files:
        num_lines = sum(1 for _ in open(f))
        return num_lines, f"{num_lines} lines"
    s = f.stat().st_size
    return s, humanize.naturalsize(s)


def file_tree(path: Path, depth: int = 0) -> str:
    result = []
    files = [p for p in Path(path).iterdir() if not p.is_dir()]
    dirs = [p for p in Path(path).iterdir() if p.is_dir()]
    max_n = 4 if len(files) > 30 else 8
    for p in sorted(files)[:max_n]:
        result.append(f"{' ' * depth * 4}{p.name} ({get_file_len_size(p)[1]})")
    if len(files) > max_n:
        result.append(f"{' ' * depth * 4}... and {len(files) - max_n} other files")
    for p in sorted(dirs):
        result.append(f"{' ' * depth * 4}{p.name}/")
        result.append(file_tree(p, depth + 1))
    return "\n".join(result)


def _walk(path: Path):
    for p in sorted(Path(path).iterdir()):
        if p.is_dir():
            yield from _walk(p)
            continue
        yield p


def preview_csv(p: Path, file_name: str, simple: bool = True) -> str:
    import pandas as pd
    from pandas.api.types import is_numeric_dtype
    df = pd.read_csv(p)
    out = [f"-> {file_name} has {df.shape[0]} rows and {df.shape[1]} columns."]
    if simple:
        cols = df.columns.tolist()
        sel_cols = 15
        res = f"The columns are: {', '.join(cols[:sel_cols])}"
        if len(cols) > sel_cols:
            res += f"... and {len(cols) - sel_cols} more columns"
        out.append(res)
    else:
        out.append("Here is some information about the columns:")
        for col in sorted(df.columns):
            dtype = df[col].dtype
            name = f"{col} ({dtype})"
            nan_count = df[col].isnull().sum()
            if dtype == "bool":
                v = df[col][df[col].notnull()].mean()
                out.append(f"{name} is {v * 100:.2f}% True, {100 - v * 100:.2f}% False")
            elif df[col].nunique() < 10:
                out.append(f"{name} has {df[col].nunique()} unique values: {df[col].unique().tolist()}")
            elif is_numeric_dtype(df[col]):
                out.append(f"{name} has range: {df[col].min():.2f} - {df[col].max():.2f}, {nan_count} nan values")
            elif dtype == "object":
                out.append(f"{name} has {df[col].nunique()} unique values. Some example values: "
                           f"{df[col].value_counts().head(4).index.tolist()}")
    return "\n".join(out)


def preview_json(p: Path, file_name: str) -> str:
    from genson import SchemaBuilder
    builder = SchemaBuilder()
    with open(p) as f:
        builder.add_object(json.load(f))
    return f"-> {file_name} has auto-generated json schema:\n" + builder.to_json(indent=2)


def generate(base_path: Path, include_file_details: bool = True, simple: bool = False) -> str:
    out = [f"```\n{file_tree(base_path)}```"]
    if include_file_details:
        for fn in _walk(base_path):
            file_name = str(fn.relative_to(base_path))
            if fn.suffix == ".csv":
                out.append(preview_csv(fn, file_name, simple=simple))
            elif fn.suffix == ".json":
                out.append(preview_json(fn, file_name))
            elif fn.suffix in plaintext_files:
                if get_file_len_size(fn)[0] < 30:
                    with open(fn) as f:
                        content = f.read()
                        if fn.suffix in code_files:
                            content = f"```\n{content}\n```"
                        out.append(f"-> {file_name} has content:\n\n{content}")
    result = "\n\n".join(out)
    if len(result) > 6_000 and not simple:
        return generate(base_path, include_file_details=include_file_details, simple=True)
    return result


def main(argv: list[str]) -> int:
    if argv[:1] == ["extract"]:
        text = json.loads(sys.stdin.read())["text"]
        out = {"code": extract_code(text), "plan": extract_text_up_to_code(text)}
    elif argv[:1] == ["preview"] and len(argv) == 2:
        out = {"text": generate(Path(argv[1]))}
    elif argv[:1] == ["versions"]:
        from importlib.metadata import version
        out = {"python": sys.version.split()[0],
               **{p: version(p) for p in ("black", "pandas", "numpy", "genson", "humanize")}}
    else:
        sys.stderr.write(__doc__)
        return 2
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
