"""Load Code Puppy's plugins offline and list every registered callback by phase (no model, no network)."""
import collections, sys
from code_puppy import callbacks, plugins
loaded = plugins.load_plugin_callbacks()
print("loaded:", {k: len(v) for k, v in loaded.items()})
print("builtin:", " ".join(sorted(loaded["builtin"])))
reg = getattr(callbacks, "_callbacks", None)
for phase in sorted(reg):
    fns = reg[phase]
    if fns:
        print(f"{phase}: " + ", ".join(sorted({(getattr(f, '__module__', '?') or '?').replace('code_puppy_core_plugins.', 'cpp.').replace('.register_callbacks', '') for f in fns})))
