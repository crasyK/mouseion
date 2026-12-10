// Rebuild the post-answer memory-extraction request: inject the recorded main
// history into Qwen's chat, save the cache-safe params as the client does after a
// completed turn, and call the extraction agent directly. Its first request is
// captured; no model reply is processed.
import fs from 'node:fs';
const rows = fs.readFileSync(process.env.INJECT_SESSION, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const turns = rows.filter((r) => r.type === 'assistant' || r.type === 'tool_result');
let done = false;
globalThis.__mouseionChatHook = (chat, params) => {
  if (chat.isForkedChat || done) return;
  done = true;
  const msg = Array.isArray(params.message) ? params.message : [params.message];
  chat.addHistory({ role: 'user', parts: msg.map((p) => (typeof p === 'string' ? { text: p } : p)) });
  for (const t of turns) chat.addHistory(structuredClone(t.message));
  const Q = globalThis.__mouseionQwen;
  const config = chat.config;
  const hist = chat.getHistoryTailShallow(40, true);
  const slim = Q.slimCompactionInput(hist, config.getEffectiveInputModalities()).slimmedHistory;
  Q.saveCacheSafeParams(chat.getGenerationConfig(), slim, config.getModel(), config.getSessionId());
  Q.runAutoMemoryExtractionByAgent(config, config.getProjectRoot()).catch((e) => fs.appendFileSync(process.env.CAPTURE_OUT, JSON.stringify({ kind: 'hook-error', e: String(e && e.stack) }) + '\n'));
  params.message = ['(hold)'];
};
