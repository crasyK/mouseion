# AIDE ML 0.2.2: prompt assembly

There is one prompt per request and no conversation. `tree-search.md` gives the sections of each operator's text and
where each value comes from. This file covers the assembly rules and the edge cases the rebuild has to match.

## compile_prompt_to_md (aide/backend/utils.py)

```
def compile_prompt_to_md(prompt, _header_depth=1):
    if isinstance(prompt, str):  return prompt.strip() + "\n"
    if isinstance(prompt, list): return "\n".join([f"- {s.strip()}" for s in prompt] + ["\n"])
    out = []; header_prefix = "#" * _header_depth
    for k, v in prompt.items():
        out.append(f"{header_prefix} {k}\n")
        out.append(compile_prompt_to_md(v, _header_depth + 1))
    return "\n".join(out)
```

`query()` compiles a dict `system_message` before sending it. That makes the texts in `system-prompt-0.2.2-*.txt`
(made by AIDE's own `_draft`, `_improve`, `_debug` and `parse_exec_result` with the `main` scenario's values):

- every section header is followed by an empty line, and a string value is `strip()`ped. A code or output value is
  fenced by `wrap_code` first, so the strip only touches the fences: black's trailing newline stays inside, which
  leaves an empty line before the closing fence (`system-prompt-0.2.2-improve.txt`, line 59);
- an empty value (the first draft's Memory, `""`) leaves `# Memory\n` + `\n` + `\n`: the rebuild's slot
  `${MEMORY}\n# Instructions` carries the value **with** its trailing `"\n"` (empty → nothing). A form like
  `\n\n${MEMORY}\n\n` would have lost a line (found by the static check);
- the task description reaches the Agent as a dict (`load_task_desc`: `{"Task goal": goal, "Task evaluation":
  eval}`, a key left out when it is None; or the `desc_file`'s text as a string), so inside the prompt it compiles one
  level deeper: `## Task goal`, `## Task evaluation` (`system-prompt-0.2.2-review.txt`). `run.py` also compiles it at
  depth 1 for the report, which isn't sent in the run.

## The four texts as Fausth holds them

`harnesses/aide/0.2.2/node.yaml` is generated, not written by hand: `checks/build_yaml.py` runs AIDE's operators
with a sentinel string per value (`\x00TASK\x00`, …), compiles them with AIDE's code and turns each sentinel into a
`${NAME}` host value. Where the sentinel sits inside a fence or a sentence the slot does too (`within ${TIMEOUT}.`,
`` ```python\n${PARENT_CODE}\n``` ``). `first_check.py` asserts the file equals the generator's output, and every
replay compares the filled texts with AIDE's bytes.

## Values that vary inside a run

| Value | Changes | Edge cases |
|---|---|---|
| Memory | after every good node | empty before the first good node; a plan of `""` (extraction gave up) gives `Design: \n`; a metric printed with Python's `repr` of the float (`0.9733333333333334`) |
| Packages | every draft request | 13 backticked names, `, `-joined, in the shuffle's order |
| Parent / node code | per request | black's output; for the "gave up" case the whole reply text |
| Parent / node output | per request | the trimmed `term_out`; may hold any Unicode (sent unescaped, `ensure_ascii=False`) |

## What is not in any text

No date, no working directory, no model name, no step number, no run name, no system information. The workspace path
is replaced in tracebacks (`interpreter.py`), and the scripts are told to use `./input`, `./working` and
`./submission`.
