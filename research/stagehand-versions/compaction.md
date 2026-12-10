# Stagehand 4.5.0: compaction

None. Every call is one system and one user message built from the current page; nothing accumulates. The snapshot
isn't cut either (the whole tree goes in; `extract`'s v3 chunking is gone: the Metadata prompt still mentions chunks,
but v4 makes one Extraction call).
