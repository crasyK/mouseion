// Research driver: build Cline 3.0.75's model requests with its own @cline/llms 0.2.1 gateway (same AI SDK versions as
// the binary's lockfile), offline: the stub on 127.0.0.1 records the request and never answers; the process is killed.
// argv: <port> <first-request.json captured from the binary> <scenario: first|history>
import fs from 'node:fs';
const ENV = '/tmp/claude-1000/-home-mark-research/2afae0b1-d0ce-466e-bd43-ec4677d169a0/scratchpad/dl/cline-llms-env/node_modules';
const { createGateway } = await import(ENV + '/@cline/llms/dist/index.js');
const [port, capFile, scenario] = process.argv.slice(2);
const cap = JSON.parse(JSON.parse(fs.readFileSync(capFile, 'utf8').split('\n')[0]).body_text);
const gw = createGateway({ providerConfigs: [{ providerId: 'openai-compatible', apiKey: 'sk-DUMMY-KEY', baseUrl: `http://127.0.0.1:${port}/r/TRIAL/v1` }] });
const model = gw.createAgentModel({ providerId: 'openai-compatible', modelId: 'kit.glm-5.3-flash' });
const tools = cap.tools.map((t) => ({ name: t.function.name, description: t.function.description, inputSchema: t.function.parameters }));
let n = 0; const msg = (role, content) => ({ id: `m${n++}`, role, content, createdAt: 0 });
const messages = [msg('user', [{ type: 'text', text: cap.messages[1].content }]), msg('user', [{ type: 'text', text: cap.messages[2].content }])];
if (scenario === 'history') {
  messages.push(msg('assistant', [
    { type: 'reasoning', text: 'I should look at the directory first.' },
    { type: 'text', text: 'Let me inspect /app.' },
    { type: 'tool-call', toolCallId: 'call_7f3a91', toolName: 'run_commands', input: { commands: ['ls -la /app', 'cat /app/notes.txt'] } },
    { type: 'tool-call', toolCallId: 'call_2b8c44', toolName: 'read_files', input: { files: [{ path: '/app/regex.txt', start_line: null, end_line: null }] } }]));
  messages.push(msg('tool', [{ type: 'tool-result', toolCallId: 'call_7f3a91', toolName: 'run_commands', output: [
    { query: 'ls -la /app', result: 'total 8\ndrwxr-xr-x 2 root root 4096 Nov 26 00:00 .\ndrwxr-xr-x 1 root root 4096 Nov 26 00:00 ..\n', success: true },
    { query: 'cat /app/notes.txt', result: 'cat: /app/notes.txt: No such file or directory\n', error: 'Command exited with code 1', success: false }], isError: false }]));
  messages.push(msg('tool', [{ type: 'tool-result', toolCallId: 'call_2b8c44', toolName: 'read_files', output: [
    { query: '/app/regex.txt', result: '', error: 'Error reading file: ENOENT: no such file or directory, open \'/app/regex.txt\'', success: false }], isError: false }]));
  messages.push(msg('assistant', [{ type: 'reasoning', text: 'Nothing there yet; write the file.' }, { type: 'text', text: 'Writing the regex now.' }]));
  messages.push(msg('user', [{ type: 'text', text: cap.messages[2].content }]));
}
const stream = await model.stream({ systemPrompt: cap.messages[0].content, messages, tools, options: { reasoning: { enabled: true, effort: 'high' } } });
for await (const ev of stream) { if (ev.type === 'error') { console.error(JSON.stringify(ev).slice(0, 300)); break; } }
