# Harness Atlas data

Figures across Mouseion's entries: sizes, request shapes, tool sets, prompt and tool-name overlap, and the
cross-harness study (Q1–Q5). Every CSV here holds sizes, counts, labels and overlaps, never prompt text.

## Which entries

`entries.py` finds the entries in the tree: every `harnesses/<name>/` of this repo and, when a private collection is
checked out at `private/`, its `private/harnesses/<name>/`. Run without `private/` (or with `MOUSEION_ATLAS_PUBLIC=1`)
the scripts read this repo's entries and write into this folder; with `private/` they read both and write into
`private/tools/atlas/`, so the files committed here always cover the public entries only. Recordings come from
`$MOUSEION_RECORDINGS` (default `recordings/`).

The CSVs in this folder were regenerated for the public entries (43: 25 coding agents and 18 specialized
harnesses) when the library was published. Figures that compare entries (medians, shares, "found in any other",
counts of harnesses per mechanism) are computed over these entries only; `study_sets-public.txt` is
`study_sets.py`'s output on them.

## Scripts

Run from the repository root unless noted.

| Script | Writes | Needs |
|---|---|---|
| `build_all.py` | `harnesses.csv`, `sizes.csv`, `tool_categories.csv`, `requests.csv`, `similarity.csv` | manifests, recordings |
| `q3.py` (from `tools/atlas/`) | `q3_pairs.csv`, `q3_prompt_overlap.csv`, `q3_tool_names.csv` (coding set) | recordings |
| `q3_specialized.py` (from `tools/atlas/`) | `q3_pairs_all.csv`, `q3_entries_all.csv`, `q3_tool_names_all.csv` | recordings |
| `mechanisms.py mechanisms/raw-a.csv mechanisms/raw-b.csv` | `mechanisms.csv`, `mechanisms_counts.csv` | two readers' rows |
| `mechanisms_all.py` | `mechanisms_all.csv`, `mechanisms_counts_all.csv` | `mechanisms.csv`, `mechanisms/raw-c.csv` |
| `primitives.py`, `cluster.py` | `primitives.csv`, `primitives_clusters.csv` | entry folders |
| `anatomy/blocks.py`, `anatomy/label.py`, `anatomy/hand_specialized.py`, `q1_specialized.py` | `anatomy*.csv`, `q1_shares*.csv` | entry folders, hand labels |
| `q4_churn.py`, `q4_specialized.py` | `release_churn*.csv`, `loop_rule_hits*.csv` | clones of the originals in `research/study-sources/` (not in git) |
| `q5_count.py`, `q5_share.py`, `q5_specialized.py` (rules in `q5_rules*.py`) | `loop_share*.csv` | the same clones; hand checks `q5_sample*.tsv` |
| `study_sets.py` | prints each question's figure for coding, specialized and all | the CSVs here |
| `dashboard/build.py` (from `tools/atlas/`) | `dashboard/*.csv` (display names, one row per chart point) | the study CSVs |

`extract.py`, `extra.py`, `cats.py` and `sizes.py` are the first extraction's scripts (`build_all.py` holds their
measures now). The hand-written study data (`mechanisms/raw-*.csv`, the `HAND` tables of `anatomy/label.py` and
`anatomy/hand_specialized.py`, the Q4/Q5 rules) cover the public entries in this repo.
