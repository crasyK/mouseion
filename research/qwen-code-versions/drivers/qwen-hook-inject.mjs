// Inject recorded turns (board session JSONL) into Qwen's own chat history on the
// first main-chat send, so the chat and pipeline build request K as they would
// after K-1 model turns. No model reply is processed and no tool runs.
import fs from 'node:fs';
const K = Number(process.env.INJECT_K);           // request number to build (2..)
const rows = fs.readFileSync(process.env.INJECT_SESSION, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const turns = rows.filter((r) => r.type === 'assistant' || r.type === 'tool_result');
let done = false;
globalThis.__mouseionChatHook = (chat, params) => {
  if (chat.isForkedChat || done) return;
  done = true;
  const msg = Array.isArray(params.message) ? params.message : [params.message];
  chat.addHistory({ role: 'user', parts: msg.map((p) => (typeof p === 'string' ? { text: p } : p)) });
  // turns: a1, t1, a2, t2, ... ; request K follows a_{K-1}, t_{K-1}
  const upto = 2 * (K - 1);
  for (let i = 0; i < upto - 1; i++) chat.addHistory(structuredClone(turns[i].message));
  params.message = structuredClone(turns[upto - 1].message.parts);
};
