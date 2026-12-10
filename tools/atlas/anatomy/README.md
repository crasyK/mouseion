# Anatomy refresh on Fausth 0.7.5 (study Q1, 2026-12-09)

The 2026-12-04 anatomy (`../anatomy.csv`, `docs/runner-anatomy.md`) was hand-classified; its scripts weren't kept.
This folder rebuilds the block split and carries the hand classification forward by a block diff:

1. `blocks.py ROOT OUT.json`: every runner file of `ROOT/harnesses/*/*/` (scope of `tools/atlas/sizes.py`) split into
   blocks with the anatomy's rules (Python by `ast`, TypeScript by the TypeScript compiler via `tsblocks.js`, whose
   first line names a local `typescript.js`, Rust by a brace scanner; classes and impls over 40 lines into members,
   functions over 80 into statements). Run on `git archive 576267c harnesses` (the anatomy's commit; 40,182 lines,
   as the anatomy) and on HEAD.
2. A multiset diff by (entry, block text hash) gives the added and removed blocks; added and removed blocks with the
   same (entry, file, block name) are paired (a changed block keeps its category, only its line difference counts).
3. `label.py ../anatomy.csv OUT.csv` labels every changed block (category, kind, destination) by the anatomy's
   categories and sub-rules: rules by name and file, with every unpaired block of 6+ lines and every paired block
   with a change of 5+ lines read and labelled by hand (`HAND`). It adds the deltas to the hand-classified 2026-12-04
   table: `../anatomy-0.7.5.csv` (38,919 lines, the same as `sizes.py` on HEAD). The labels of each changed block are
   in `delta-2026-12-04-to-0.7.5.csv`. Three cells went negative by 2–3 lines (mechanics glue/report, rule versus hand
   label) and were folded into the same entry's sibling cell.

Unchanged blocks keep their hand labels; only changed code (7,720 lines added, 9,030 removed, mostly mechanics moved
into `lib/` by phase 2) carries this pass's labels.
