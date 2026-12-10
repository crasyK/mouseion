// Research hook (loaded with node --import): on the first GeminiClient.processTurn, append the turns of
// $GCAP_INJECT to the chat's initial history and replace the request with its "message" parts.
import fs from 'node:fs';
const F = process.env.GCAP_INJECT;
let done = false;
if (F) {
  const inj = JSON.parse(fs.readFileSync(F, 'utf8'));
  if (inj.forceCompress) globalThis.__gcapForceCompress = true;
  globalThis.__gcapHook = async (client, request) => {
    if (done) return undefined;
    done = true;
    const chat = client.getChat();
    const base = chat.getHistory();
    chat.setHistory([...base, ...inj.turns]);
    if (process.env.GCAP_DUMP) fs.writeFileSync(process.env.GCAP_DUMP, JSON.stringify({ base, request }, null, 1));
    if (inj.loopCheck) { client.loopDetector.checkForLoopWithLLM(new AbortController().signal).catch(() => {}); }
    return inj.message ?? request;
  };
}
