"""The harness file around the Fausth engine: loaded with host values filled and checked, a hook's `with`, how the
run ended."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

from fausth.harness import fill_host_values, harness_errors, read_harness_file

ALLOW = {"ok": True, "result": {"decision": "allow"}}


def decision(name: str, **members: Any) -> dict[str, Any]:
    """A binding's answer carrying a hook decision."""
    return {"ok": True, "result": {"decision": name, **members}}


def load(path: str | Path, values: dict[str, Any] | None = None, when: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read a harness file with its `$include`s resolved (Fausth 0.7.3 §2), fill the host's values (§2.1) when given,
    and refuse an invalid one. `when` maps hook ids to conditions that replace those hooks' `when` (Fausth 0.7.4 §5.5)
    before the check, as the original's own setting (a configured threshold or window) changes its trigger; a hook id
    the file doesn't have is an error."""
    try:
        h = read_harness_file(path)
    except ValueError as e:
        raise SystemExit(f"invalid harness: {e}") from None
    for hook_id, cond in (when or {}).items():
        set_when(h, hook_id, cond)
    if values is not None:
        h = fill_host_values(h, values)
    errors = harness_errors(h)
    if errors:
        raise SystemExit("invalid harness: " + "; ".join(errors))
    return h


def set_when(h: dict[str, Any], hook_id: str, when: Any) -> None:
    """Replace the `when` of the hook with this id (SystemExit when there is none)."""
    for hk in h.get("hooks") or []:
        if hk.get("id") == hook_id:
            hk["when"] = when
            return
    raise SystemExit(f"invalid harness: no hook {hook_id}")


def when_with_bound(path: str | Path, hook_id: str, bound: Any) -> Any:
    """The `when` of the hook with this id in the file at `path`, with `bound` added to its `tokens` count's `min`,
    which becomes a list of bounds (Fausth 0.7.5 §5.5: the count reaches the smallest), as the original's own setting
    (a configured threshold) adds one to the file's own; for `load`'s `when`. SystemExit when the hook has no single
    `tokens` count with a `min`."""
    hook = next((hk for hk in read_harness_file(path).get("hooks") or [] if hk.get("id") == hook_id), None)
    if hook is None:
        raise SystemExit(f"invalid harness: no hook {hook_id}")
    given = hook.get("when")
    conds = given if isinstance(given, list) else [] if given is None else [given]
    counts = [c for c in conds if c.get("count") == "tokens" and "min" in c]
    if len(counts) != 1:
        raise SystemExit(f"invalid harness: hook {hook_id} has no single tokens count with a min")
    when = [{**c, "min": [bound, *(c["min"] if isinstance(c["min"], list) else [c["min"]])]} if c is counts[0] else c
            for c in conds]
    return when if isinstance(given, list) else when[0]


def prompt_template(path: str | Path) -> str:
    """The prompt as the harness file holds it (placeholders unfilled): the template `template_values` reads against."""
    return str(read_harness_file(path).get("prompt") or "")


def template_values(text: str, template: str, *, multiline: Iterable[str] = (), lazy: bool = False) -> dict[str, str] | None:
    """The host values a rendered text shows, read against its template (`${NAME}` placeholders): each value one line
    (`[^\\n]*`), or any text for the names in `multiline`; `lazy` makes the values match as little as they can. A name
    in several places must have one value. None when the text doesn't fit the template."""
    multi = set(multiline)
    q = "?" if lazy else ""
    names: list[str] = []
    parts = re.split(r"\$\{([A-Z_]+)\}", template)
    pattern = ""
    for i, p in enumerate(parts):
        if i % 2 == 0:
            pattern += re.escape(p)
        else:
            names.append(p)
            pattern += f"([\\s\\S]*{q})" if p in multi else f"([^\\n]*{q})"
    m = re.fullmatch(pattern, text)
    if not m:
        return None
    values: dict[str, str] = {}
    for n, v in zip(names, m.groups()):
        if n in values and values[n] != v:
            raise ValueError(f"host value {n} differs between its places")
        values[n] = v
    return values


def hook_with(h: dict[str, Any], hook_id: str) -> dict[str, Any]:
    """The `with` of the hook with this id."""
    for x in h.get("hooks") or []:
        if x.get("id") == hook_id:
            return x.get("with") or {}
    raise SystemExit(f"the harness has no hook {hook_id}")


def run_end(log: Any) -> str:
    """The run's end reason (`stop`, `harness_end`, `host_end`, …)."""
    return next((e.get("reason", "") for e in reversed(log.entries) if e["type"] == "run_end"), "")


def end_text(log: Any) -> str:
    """The text of the hook decision that ended the run (`harness_end`)."""
    return next((e.get("text", "") for e in reversed(log.entries) if e["type"] == "hook" and e["decision"] == "end"), "")
