---
name: harness-diagrams
description: Draw any harness (a Fausth harness file, or a system of them) in Mouseion's diagram grammar, and rebuild the Mouseion site (site/) that shows every entry with clickable parts. Use when adding an entry to the site, drawing a new harness or multi-part system, or changing how the diagrams look.
---

# Harness diagrams

The site in `site/` draws every public Mouseion entry from its Fausth files and shows the data behind each part on
click. `tools/site/build.py` writes the data (`site/data/*.json`); `site/app.js` draws it in the browser (plain SVG,
no build step, no dependencies). The grammar below is the one the drawings follow; keep new drawings inside it.

## The grammar

**One agent** (a model with tools), on one axis from left to right:

| Part | Meaning |
|---|---|
| Black pill `model` (cpu icon) | the model with its context |
| Ring around the pill | the **in** junction: hooks before each request (`session_start`, `user_prompt`, `pre_request`) |
| Two arrows ⇌ | call (top) and result (bottom) |
| Triangle on the top arrow | the **reply** junction (`post_response`) |
| White tool box, one icon per capability | the tools, as a matrix (columns = ⌈√n⌉) |
| Ring around the tool box | the **call** junction (`pre_check`, `pre_tool`) |
| Reverse triangle on the bottom arrow | the **result** junction (`post_tool`) |
| Line out to a black disc with a white square | the end; the bar on it is the **end** junction (`stop`) |

- Amber means the harness steps in there; grey (dashed rings, grey triangles, grey bar) means nothing is there.
- The stop bar: solid amber = it can keep the model going (keep, rewrite), dotted = it acts without blocking
  (spawn, cut), grey = none.
- Amber chips (round, icon only, no numbers) name the hook families at each junction, in grids: 4 columns over
  the pill, 3 over each arrow, the tool box's columns over the tool box, one column over the stop bar. A family
  with several hooks at one junction draws as a stacked chip. A chip's status: live (solid), unproven (white,
  dashed), stale (faded), off (grey, struck through); a junction whose hooks are all off draws grey.
- Blue badges: prompt size (`log`) and tool-schema size (`code`) under the pill, tool count (`apps`) on the tool box
  corner, the step cap (`history`) on the arrows only if one is set. All badges and triangles have a white border.

**A model call without tools**: the same pill and in ring, then one end line carrying a reply triangle, the stop
bar and the end disc.

**Systems** (more than one model, or a program around models):
- Each unit inside a system is a **card** (white, grey border); its end disc becomes a **hand-off** (play icon) on
  the card's right edge. Only the outermost harness ends in ■.
- A **code card** (code icon) is a program step.
- Program flow: solid arrows; forks and merges where the program branches; ⟳ marks a loop the program runs.
- A **green membrane** is a program step that hosts another lineage, with a green hand-off on its edge.
- **Stacked cards** with a blue `×n` badge run in parallel.
- A **section** (dashed grey frame, small caps label) only groups; it hosts nothing.
- A **column** of alternatives has rails on both sides: one way in, one hand-off out on the first item's axis.
- Long sequences **wrap** into rows joined by a return line; loops across rows run in the left margin.
- **Stores** (blue cylinders in a lane above a sequence) are state its steps share: dashed blue lines into the
  store are writes, out of it reads.
- **Gates** sit on the flow line: a person acts (diamond, person icon), the program waits (circle, clock), something
  leaves the system (dark box, upload icon).
- A **list** card holds many like things (state files, lessons, checks) with status dots; a **ref** (dashed blue
  pill) points to another map; a **grid** sets blocks side by side without flow.
- Structure, not inventory: draw only what changes the path a run takes; inventories go into lists or an atlas's
  catalogue tables (Draw page). Code titles wrap to two lines and are measured.
- A model that starts other models with a tool (an agentic system): the started units sit below it; the brief runs
  dashed from its tool box down, the result dashed back up. Models never talk to each other directly; only through
  tools (peer links run tool box ↔ tool box, dotted).
- Side calls the host makes at a junction of an agent (Nod's curators, title agents, summaries, memory extraction)
  hang on that junction with dashed amber links; a cosmetic one, whose answer never reaches the agent (a session
  title), links in dotted grey. Every call carries its aim as a subtitle under its title (`does`), and its panel
  shows the task's own instructions with file:line when its file's prompt is a placeholder (`instructions`). A
  simple model call is defined by its prompt and its aim; both should be visible.

The **hook families** (14, `tools/site/families.py`) sort every hook and built-in mechanism by purpose:
squeeze (archive), inject (pin), remind (bell), rerender (sync), repair (tools), guard (shield), reask (redo),
loop (iterations), limit (hourglass), fallback (arrow-switch), trim (filter), annotate (tag), finish (goal),
spawn (repo-forked). Icons are GitHub Octicons (MIT), in `site/octicons.json`.

## The data

- `tools/site/interventions.json`: every catalogued intervention of the public entries,
  `[entry, junction, verb, what, hook|mech, note]`. Built-in mechanisms come from the atlas's catalogue
  (`tools/atlas/mechanisms_all.csv`); hooks from the harness files. A unit marked `rows: true` (and every entry's
  main file) is drawn from these.
- Other harness files are drawn from their own hooks (`build.py`'s `hook_family`).
- `tools/site/systems.yaml`: the layout of the multi-part entries (ChatDev, pine, Open Deep Research, Nod, and the
  program-driven ones). Its header documents the node types (`seq`, `fork`, `exchange`, `column`, `membrane`,
  `group`, `caller`/`sub`) and the per-unit fields (`title`, `rows`, `J`, `stop`, `curators`, `does`,
  `instructions`, `cosmetic`). An entry drawn from its harness file alone lists its side calls as
  `<entry>: {curators: {in|call|result|end: [...]}}`.
- Numbers come from the atlas (`tools/atlas/harnesses.csv`, `q3_entries_all.csv`): the main file's prompt, schema
  and tool count are the ones measured on the wire; other files' are counted from the file.

## Adding or changing an entry

1. A single-harness entry needs nothing: `build.py` draws its main harness file (and the harnesses its tools
   launch). Its interventions must be in `interventions.json`.
2. A multi-part entry gets a block in `systems.yaml`. Units point at harness files relative to the entry's folder.
   Use `J`/`stop` by hand only where the file can't tell (say why in the commit).
3. Rebuild and look:
   ```
   .venv/bin/python tools/site/build.py
   cd site && python3 -m http.server 8765 --bind 127.0.0.1   # then open http://127.0.0.1:8765/
   ```
4. Before committing, run the public scrub (CONTRIBUTING.md): no private texts, IPs, local paths or names.

## Drawing a harness that isn't in Mouseion

The renderer takes any **map** (JSON: units, nodes, junctions, families), with no Fausth file behind it. The site's
Draw page (`#/draw`, `site/draw.js`) edits one live, copies a link (`#/draw/<base64url JSON>`) and downloads an SVG;
`#/howto` explains it for people and `site/draw.md` is the full spec for agents (served at
https://crasyk.github.io/mouseion/draw.md). Keep `draw.md`, the How-to page and `normMap` in `draw.js` in step
when the grammar changes.

## Publishing

`.github/workflows/pages.yml` deploys `site/` to GitHub Pages on every push to `main` that touches it (Settings →
Pages → Source: GitHub Actions, once). The data is committed, so the workflow only uploads files.
