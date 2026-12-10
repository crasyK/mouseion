# Compaction

No conversation, so nothing is compacted. The one shrinking rule is `fit_tokens` (see `request-assembly.md`): it
shrinks the history and the observation until the prompt fits 40 000 cl100k tokens. Not reached on MiniWoB; the rebuild
checks the budget and stops if a step would need it (gap 7).
