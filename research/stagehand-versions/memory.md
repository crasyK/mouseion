# Stagehand 4.5.0: memory

None between calls or runs, except the action cache: `cache: true` (or per call) stores act/observe/extract results
server-side at Browserbase, keyed by instruction and page; off by default and unavailable without Browserbase. The
browser profile (`userDataDir`) keeps cookies; the run uses a fresh temporary profile per trial.
