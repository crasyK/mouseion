# Trae Agent (e839e55): memory

**None between turns or runs.** One run is one task: the client's in-memory history is the only state the model sees.
Nothing is read at start that an earlier run wrote (no context files, no notes, no sessions to resume). What a run
leaves behind: the trajectory JSON, the patch file, `~/.trae-agent/` (CKG databases, unused here). Under Harbor every
trial starts in a fresh container.
