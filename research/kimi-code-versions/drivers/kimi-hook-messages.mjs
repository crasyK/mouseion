// Append the messages in INJECT_MESSAGES (a JSON array of Kimi internal Message objects, tool results
// already rendered as the context projector renders them) to the first main-loop request, then let
// prepareOpenAIRequest build it. Used for the synthetic example; no reply is processed.
import fs from 'node:fs';
const extra = JSON.parse(fs.readFileSync(process.env.INJECT_MESSAGES, 'utf8'));
let done = false;
globalThis.__mouseionKimiHook = (input) => {
  if (done) return input;
  done = true;
  return { ...input, messages: [...input.messages, ...extra] };
};
