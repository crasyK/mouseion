import fs from 'node:fs';
globalThis.__mouseionChatHook = (chat, params, model, promptId) => {
  if (chat.isForkedChat) return;
  fs.writeFileSync(process.env.HOOK_OUT, JSON.stringify({ model, promptId, history: chat.getHistory(), params: { message: params.message, configKeys: Object.keys(params.config ?? {}) } }, null, 1));
};
