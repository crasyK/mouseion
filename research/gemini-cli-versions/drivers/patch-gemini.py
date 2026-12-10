"""Copy Gemini CLI 0.71.1's bundle and add one hook at the start of GeminiClient.processTurn (history injection)
and a switch to force the compression check. Research only; argv: SRC_BUNDLE DST_BUNDLE."""
import shutil, sys, pathlib
src, dst = map(pathlib.Path, sys.argv[1:3])
if dst.exists(): shutil.rmtree(dst)
shutil.copytree(src, dst)
A = "  async *processTurn(request, signal, prompt_id, boundedTurns, displayContent) {\n"
B = A + "    if (globalThis.__gcapHook) { const __r = await globalThis.__gcapHook(this, request); if (__r !== undefined) request = __r; }\n"
C = "const compressed = await this.tryCompressChat(prompt_id, false, signal);"
D = "const compressed = await this.tryCompressChat(prompt_id, !!globalThis.__gcapForceCompress, signal);"
n = 0
for f in dst.glob("chunk-*.js"):
    t = f.read_text()
    if A in t:
        t = t.replace(A, B, 1).replace(C, D, 1); f.write_text(t); n += 1; print("patched", f.name)
print(n)
