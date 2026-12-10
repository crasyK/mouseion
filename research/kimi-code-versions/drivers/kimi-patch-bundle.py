# Patched copy of Kimi Code 2.2.0's dist/main.mjs for offline request rebuilding: one hook call at the start of
# prepareOpenAIRequest(input, options) that may replace input (e.g. inject recorded history). Nothing else changes.
import sys
p = sys.argv[1]; s = open(p).read()
old = "function prepareOpenAIRequest(input, options) {\n"
assert s.count(old) == 1
s = s.replace(old, old + "\tif (globalThis.__mouseionKimiHook) input = globalThis.__mouseionKimiHook(input, options) ?? input;\n")
open(p, 'w').write(s)
print('patched')
