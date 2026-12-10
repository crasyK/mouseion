# Makes the patched copy of the shipped Qwen Code 0.25.2 bundle used by the hook drivers.
# Two additions to chunks/chunk-IFAUFERF.js, nothing else changes:
#  1. a hook call at the start of LlmChat.sendMessageStream (inject history / dump it);
#  2. globalThis.__mouseionQwen = {runAutoMemoryExtractionByAgent, saveCacheSafeParams, slimCompactionInput}.
# usage: python3 -I patch-bundle.py <copy-of-package>/chunks/chunk-IFAUFERF.js
import sys
p = sys.argv[1]; s = open(p).read()
old = "async sendMessageStream(model,params,prompt_id,goalContext,options2){"
assert s.count(old) == 1
s = s.replace(old, old + "if(globalThis.__mouseionChatHook)globalThis.__mouseionChatHook(this,params,model,prompt_id);")
s += ";globalThis.__mouseionQwen={runAutoMemoryExtractionByAgent,saveCacheSafeParams,slimCompactionInput};\n"
open(p, 'w').write(s)
