# PR-Agent 0.51.0: compaction

None in the conversation sense (there is no conversation). The analogue is the diff's token budget: past
`max_model_tokens` (256,000 here, `custom_model_max_tokens` 1,048,576 clamped) PR-Agent compresses the diff
(`pr_generate_compressed_diff`: deletion-only hunks dropped, files packed by size until the budget, the rest listed
by name). No task reached it; the copy refuses it (NotCovered) rather than guess.
