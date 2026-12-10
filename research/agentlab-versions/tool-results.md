# Tool results

There are no tools. The model writes one Python call (`click('13')`) inside `<action>`; BrowserGym's action set
turns it into Playwright code and runs it. The result returns only through the next observation: the new page, and
`last_action_error` (e.g. `ValueError: Could not find element with bid "zzz"`), shown as `## Error from previous
action:` in the next request. The action itself returns as text in the history section (`## step i` / `<action>`).
