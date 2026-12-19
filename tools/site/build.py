"""Builds the data of the Mouseion site (site/data/) from the harness files, the atlas and the interventions.

Usage (from the repo root, the repo's venv):  .venv/bin/python tools/site/build.py

For every public entry it writes site/data/<id>.json: the drawing (a tree of units, tools/site/systems.yaml for the
multi-part entries, else the main harness file and the harnesses its tools launch), the facts of every harness file
drawn (prompt, tools with their schemas, hooks, limits), the catalogued interventions with their families, and the
atlas row with each number's rank among the entries. site/data/index.json lists the entries.
"""
import csv
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "fausth" / "engines" / "py"))
sys.path.insert(0, str(HERE))
from fausth.harness import read_harness_file  # noqa: E402
from families import FAMILIES, family  # noqa: E402

OUT = ROOT / "site" / "data"
ATLAS = ROOT / "tools" / "atlas"
REPO = "https://github.com/crasyK/mouseion/blob/main/"

# The atlas's tool domains (build_all.py's CATS), first match wins.
CATS = [
    ("tool search / MCP", r"tool_search|search_tool|tool_call|tool_describe|use_tool|^mcp|capability_search|toolsearch|mcp_"),
    ("subagents", r"agent|swarm|delegate|^task$|actor|^fork|session"),
    ("skills", r"skill"),
    ("ask the user", r"question|ask|request_user_input|send_message"),
    ("memory", r"memory|recall|scratchpad|history"),
    ("scheduling / background", r"cron|schedule|wakeup|background|^job|monitor|^wait|process|_bash$|^read_bash|stop_bash|"
                                r"list_bash|output|kill|interrupt|write_stdin|heartbeat|snooze"),
    ("plans / todos / goals", r"todo|task_tracker|checklist|plan|steps|goal|sequentialthinking|topic|update_steps|board_|"
                              r"progress|manage_task|^task_"),
    ("web", r"web|fetch|url|browser|sourcegraph|download"),
    ("shell / code exec", r"bash|shell|exec|terminal|run_command|run_shell|run_terminal|python_repl|^eval$|commands|"
                          r"run_typescript|js$|^execute"),
    ("edit", r"edit|replace|patch|str_replace|snippet|undo"),
    ("search files", r"grep|glob|search|list|^ls$|tree|find|lsp|dir|analyze"),
    ("read", r"read|view|open|scroll|image|vision"),
    ("write / create", r"write|create|delete"),
    ("finish", r"submit|finish|done|exit|work_stop"),
]
JUNCTION = {"session_start": "in", "user_prompt": "in", "pre_request": "in", "post_response": "reply",
            "pre_check": "call", "pre_tool": "call", "post_tool": "result", "stop": "end"}
BUILTIN = {"core_context": "context", "core_defer": "gate", "core_end": "control", "core_replace": "rewrite",
           "core_deny": "gate"}
NUMBERS = ["system_prompt_chars", "tools", "tool_schema_bytes", "first_request_bytes", "largest_request_bytes",
           "requests_per_task", "fausth_lines", "runner_lines", "recordings", "token_identical"]


def slug(name):
    return {"DB-GPT": "dbgpt", "DR Tulu 2": "dr-tulu2", "R&D-Agent": "rd-agent"}.get(name, name.lower().replace(" ", "-"))


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def text_of(v):
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return "\n".join(text_of(x) for x in v)
    if isinstance(v, dict):
        return text_of(v.get("text", ""))
    return ""


def domain(name):
    for cat, rx in CATS:
        if re.search(rx, name.lower()):
            return cat
    return "other"


def when_text(w):
    if not w:
        return ""
    if isinstance(w, list):
        return " & ".join(when_text(x) for x in w)
    if "changed" in w:
        return "when changed"
    c, lo, hi = w.get("count"), w.get("min"), w.get("max")
    parts = [f"{c} ≥ {lo}"] if lo is not None and not isinstance(lo, (dict, list)) else []
    if hi is not None:
        parts.append(f"{c} ≤ {hi}")
    return " & ".join(parts) or json.dumps(w, ensure_ascii=False)


def hook_family(h, handlers):
    """The family of a hook from the file alone (for harness files the catalogue doesn't cover)."""
    at = JUNCTION.get(h["on"])
    if not at:
        return None, None, None
    run = h.get("run", "")
    desc = " ".join(((handlers.get(run) or {}).get("description") or "").split())
    w = h.get("with") or {}
    if isinstance(w.get("harness"), dict) or "launch" in desc.lower():
        verb = "spawn"
    elif run == "core_context" or (at == "in" and BUILTIN.get(run) is None and re.search(r"add_context", desc)):
        verb = "add"
    elif BUILTIN.get(run) == "gate" or re.search(r"\b(deny|block|refus)", desc, re.I):
        verb = "block"
    elif h.get("cut") or re.search(r"compact|cut|trim", desc, re.I):
        verb = "cut"
    elif BUILTIN.get(run) == "rewrite" or re.search(r"replace|rewrite|modify|repair", desc, re.I):
        verb = "rewrite" if at != "call" else "repair"
    elif BUILTIN.get(run) == "control" or re.search(r"\b(end|ends|stop)\b", desc, re.I):
        verb = "end" if at != "end" else "keep"
    else:
        verb = "steer" if at != "end" else "keep"
    what = " ".join(filter(None, [h.get("id") or run, when_text(h.get("when")), desc]))
    return at, family(at, verb, what), verb


class Files:
    """Facts of every harness file drawn for one entry, keyed by the path relative to the entry's folder."""

    def __init__(self, entry, folder, atlas_row, q3_row, inter):
        self.entry, self.folder, self.atlas, self.q3, self.inter = entry, folder, atlas_row, q3_row, inter
        self.facts = {}

    def main_file(self):
        if (self.folder / "harness.yaml").exists():
            return "harness.yaml"
        index = self.folder / "nodes" / "index.json"
        return next(iter(json.loads(index.read_text()).values()))

    def get(self, rel, doc=None):
        if rel in self.facts:
            return rel
        if doc is None:
            doc = read_harness_file(self.folder / rel)
        self.facts[rel] = self.read(rel, doc)
        return rel

    def read(self, rel, doc):
        handlers = doc.get("handlers") or {}
        f = {"file": rel, "url": REPO + str((self.folder / rel).relative_to(ROOT)) if (self.folder / rel).exists() else None,
             "name": doc.get("name"), "prompt": text_of(doc.get("prompt", "")), "tools": [], "hooks": [],
             "limits": doc.get("limits") or {}, "settings": {}, "launches": []}
        for k in ["request", "argument_text", "check_arguments", "tool_concurrency", "tool_order", "reasoning_replay",
                  "session", "host_values", "texts"]:
            if k in doc:
                f["settings"][k] = doc[k]
        for name, t in (doc.get("tools") or {}).items():
            tool = {"name": name, "description": text_of(t.get("description", "")), "input": t.get("input"),
                    "chars": len(json.dumps({"d": t.get("description"), "i": t.get("input")}, ensure_ascii=False)),
                    "offered": t.get("offered")}
            if isinstance(t.get("launch"), dict):
                sub = f"{rel}#{name}"
                self.facts[sub] = self.read(sub, t["launch"])
                tool["launch"] = sub
                f["launches"].append({"file": sub, "tool": name, "each": t.get("each"),
                                      "max_concurrent": t.get("max_concurrent")})
                tool["cat"] = "subagents"
            else:
                tool["cat"] = domain(name)
            f["tools"].append(tool)
        for h in doc.get("hooks") or []:
            r = hook_family(h, handlers)
            f["hooks"].append({"id": h.get("id"), "on": h["on"], "run": h.get("run"), "junction": r[0],
                               "family": r[1] if r[0] else None, "verb": r[2] if r[0] else None,
                               "when": when_text(h.get("when")),
                               "handler": " ".join(((handlers.get(h.get("run")) or {}).get("description") or "").split()),
                               "yaml": yaml.safe_dump(h, sort_keys=False, allow_unicode=True, width=100)[:4000]})
        f["J"], f["stop"] = self.junctions_from_hooks(f["hooks"])
        f["prompt_chars"] = len(f["prompt"])
        f["schema_bytes"] = sum(t["chars"] for t in f["tools"])
        f["caps"] = sorted({t["cat"] for t in f["tools"]})
        f["tool_count"] = len(f["tools"])
        ms = (f["limits"] or {}).get("max_steps")
        f["cap"] = ms if isinstance(ms, int) and ms < 100000 else None
        return f

    @staticmethod
    def junctions_from_hooks(hooks):
        J, verbs = {}, set()
        for h in hooks:
            if h["junction"]:
                J.setdefault(h["junction"], {}).setdefault(h["family"], 0)
                J[h["junction"]][h["family"]] += 1
                if h["junction"] == "end":
                    verbs.add(h["verb"])
        return J, stop_kind(verbs)

    def catalogued(self):
        """The entry's catalogued interventions as families per junction, and its stop kind."""
        J, verbs = {}, set()
        for _, at, verb, what, src, note in self.inter:
            fam = family(at, verb, what)
            J.setdefault(at, {}).setdefault(fam, 0)
            J[at][fam] += 1
            if at == "end":
                verbs.add(verb)
        return J, stop_kind(verbs)


def stop_kind(verbs):
    if verbs & {"keep", "rewrite"}:
        return "block"
    return "non" if verbs else "none"


def kb(n):
    return f"{int(n) / 1000:.1f}k" if n not in (None, "") and int(n) > 0 else None


def unit(files, kind, node, main):
    """Resolves one unit: its facts file and what the drawing shows (by hand, the catalogue or the file)."""
    u = {"kind": kind, "title": node.get("title")}
    rel = node.get(kind)
    if kind == "code":
        u["title"] = node["code"]
        return u
    if rel:
        u["file"] = files.get(rel)
        f = files.facts[rel]
    else:
        f = None
    if node.get("J") is not None:
        J, stop, u["source"] = node["J"], node.get("stop", "none"), "hand"
    elif node.get("rows") or (rel == main and node.get("rows") is not False):
        J, stop = files.catalogued()
        u["source"] = "catalogue"
    elif f:
        J, stop, u["source"] = f["J"], f["stop"], "file"
    else:
        J, stop, u["source"] = {}, "none", "none"
    J = {j: dict(f) for j, f in J.items()}
    status = {}
    for e in node.get("extra") or []:  # hand-placed entries beside the catalogue's: curators, unrecorded mechanisms
        j, fam = e["junction"], e["family"]
        seen = J.setdefault(j, {}).get(fam, 0)
        J[j][fam] = seen + 1
        st = e.get("status", "live")
        status.setdefault(j, {})[fam] = "live" if seen and status.get(j, {}).get(fam, "live") == "live" else st
        u.setdefault("extra", []).append(e)
    if status:
        u["status"] = status
    u["J"], u["stop"] = J, node.get("stop", stop)
    use_atlas = rel == main and files.q3
    if f:
        u["prompt"] = kb(files.q3["system_chars"]) if use_atlas else (kb(f["prompt_chars"]) if f["prompt_chars"] >= 50 else None)
        u["schema"] = kb(files.q3["tool_schema_bytes"]) if use_atlas else kb(f["schema_bytes"])
        u["tools"] = int(files.q3["tools"]) if use_atlas else f["tool_count"]
        u["caps"] = sorted(c for c in files.q3["capabilities"].split(";") if c) if use_atlas else f["caps"]
        u["cap"] = f["cap"]
    else:
        u.update(prompt=None, schema=None, tools=0, caps=[], cap=None)
    if kind == "agent" and not u["tools"]:
        u["kind"] = "call"
    for k in ("does", "instructions", "cosmetic"):  # its aim here, its task's own instructions, never seen by the agent
        if node.get(k):
            u[k] = node[k]
    for at, items in (node.get("curators") or {}).items():
        u.setdefault("curators", {})[at] = [dict(unit(files, "call", c, main), n=c.get("n")) for c in items]
    return u


def resolve(files, node, main):
    if "gate" in node:
        return dict(node, kind="gate")
    for kind in ("agent", "call", "code"):
        if kind in node:
            return unit(files, kind, node, main)
    out = {k: v for k, v in node.items() if k not in ("seq", "fork", "exchange", "column", "body", "group", "caller", "sub")}
    for k in ("seq", "fork", "exchange", "column"):
        if k in node:
            out[k] = [resolve(files, n, main) for n in node[k]]
    for k in ("body", "group", "caller", "sub"):
        if k in node:
            out[k] = resolve(files, node[k], main)
    if "loops" in node:
        out["loops"] = [dict(l, via=resolve(files, l["via"], main) if l.get("via") else None) for l in node["loops"]]
    return out


def auto_system(files, main, curators=None):
    """A single harness: its agent (with the side calls its host makes, `curators`), and below it whatever its tools
    launch."""
    top = unit(files, "agent", {"agent": main, "rows": True, "curators": curators}, main)
    launches = files.facts[main]["launches"]
    if not launches:
        return top
    subs = []
    for l in launches:
        s = unit(files, "agent", {"agent": l["file"], "title": l["tool"]}, main)
        subs.append({"group": s, "n": str(l["max_concurrent"]) if l.get("each") or l.get("max_concurrent") else None})
    return {"caller": dict(top, title=None), "sub": subs[0] if len(subs) == 1 else {"column": subs}}


def ranks(atlas_rows):
    pop = {k: sorted(float(r[k]) for r in atlas_rows if r.get(k) not in (None, "")) for k in NUMBERS}
    return pop


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    systems = yaml.safe_load((HERE / "systems.yaml").read_text())
    inter = json.loads((HERE / "interventions.json").read_text())
    atlas_rows = rows(ATLAS / "harnesses.csv")
    atlas = {slug(r["harness"]): r for r in atlas_rows}
    q3 = {slug(r["harness"]): r for r in rows(ATLAS / "q3_entries_all.csv") if r["private"] == "0"}
    versions = {}
    for mf in sorted(ROOT.glob("runs/*-rec1/manifest.json")):
        e, v = json.loads(mf.read_text())["entry"].split("/")
        versions[e] = v
    pop = ranks(atlas_rows)
    index = []
    for entry, version in sorted(versions.items()):
        folder = ROOT / "harnesses" / entry / version
        if not folder.is_dir():
            continue
        a = atlas.get(entry)
        files = Files(entry, folder, a, q3.get(entry), [r for r in inter if r[0] == entry])
        main_rel = files.main_file()
        spec = systems.get(entry)
        try:
            files.get(main_rel)
            tree = (resolve(files, spec["system"], main_rel) if spec and "system" in spec
                    else auto_system(files, main_rel, (spec or {}).get("curators")))
        except Exception as e:  # noqa: BLE001 - report and go on with the rest
            print(f"{entry}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        nums = {}
        if a:
            for k in NUMBERS:
                if a.get(k) not in (None, ""):
                    v = float(a[k])
                    nums[k] = {"value": v, "rank": sum(1 for x in pop[k] if x < v) + 1, "of": len(pop[k])}
        doc = {"id": entry, "name": a["harness"] if a else entry, "version": version,
               "category": a["category"] if a else "native", "group": a["group"] if a else "native",
               "license": a["license"] if a else None, "api": a["api"] if a else None,
               "runner": a["runner"] if a else None, "notation": (spec or {}).get("notation"),
               "cycle": bool((spec or {}).get("cycle")), "tree": tree, "files": files.facts, "numbers": nums,
               "interventions": [{"junction": r[1], "verb": r[2], "what": r[3], "source": r[4], "note": r[5],
                                  "family": family(r[1], r[2], r[3])} for r in files.inter],
               "folder": REPO.replace("/blob/", "/tree/") + str(folder.relative_to(ROOT))}
        (OUT / f"{entry}.json").write_text(json.dumps(doc, ensure_ascii=False))
        index.append({k: doc[k] for k in ("id", "name", "version", "category", "group", "notation", "runner")}
                     | {"tools": (q3.get(entry) or {}).get("tools"), "prompt": (q3.get(entry) or {}).get("system_chars")})
    (OUT / "index.json").write_text(json.dumps({"entries": index, "families": FAMILIES}, ensure_ascii=False))
    print(f"{len(index)} entries -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
