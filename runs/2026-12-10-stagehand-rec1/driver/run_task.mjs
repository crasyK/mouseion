// Mouseion, Stagehand 4.5.0 recording run 1: one task of tasks.json, driven as a Stagehand v4 user writes a script.
//
//   node /opt/mouseion/driver/run_task.mjs <task>        (the image's entrypoint; record-stagehand.sh starts it)
//
// Stagehand v4 has no agent loop of its own: the SDK drives a browser extension, and the extension makes one model
// call per primitive (act: 1, 2 with twoStep; observe: 1; extract: 2). So the "loop" here is a fixed script per task
// (tasks.json `steps`), the same in every trial; only Stagehand's answers decide what happens inside a step.
//
// The model: Stagehand.create({ browser, model: { generate } }), the bring-your-own-LLM callback (ClientLLM). The
// extension builds every request (prompts, accessibility tree, schema) and hands the callback its LLMGenerateParams;
// the callback below is the extension's own code path for a provider model (packages/extension/llm/aiSdkClient.ts at
// tag @browserbasehq/stagehand@4.5.0, MIT, Copyright 2026 Browserbase, Inc.: AiSdkMessagesSchema's transform and
// generateWithAiSdk, copied with the protocol package's schema checks left out), with the same AI SDK versions the
// extension bundles (ai 7.0.155, @ai-sdk/openai 4.0.8), pointed at the recording proxy. What the callback changes
// against the extension's built-in `openai/<model>` path: createOpenAI gets `baseURL` (the extension has none) and
// the model is `openai.chat(...)` (Chat Completions) instead of `openai.responses(...)`, which the extension uses
// unless stop sequences are set; the request leaves from Node's fetch, not the extension's service worker
// (headers differ, the body doesn't). Nothing else is added: no temperature, effort or token limit (Stagehand
// sets none).
//
// The world log (/out/world.jsonl, decision 32): per model call, before the request, the page's hybrid snapshot as
// Stagehand's public page.snapshot() gives it (the same captureHybridSnapshot the services call, default options),
// the page's URL and the params the extension handed over; after it, the result returned to the extension. Per
// step, what the driver asked and what Stagehand answered. The MiniWoB reward comes from the page server
// (rewards.jsonl).
import { appendFileSync, readFileSync, existsSync, writeFileSync } from "node:fs";
import { createOpenAI } from "@ai-sdk/openai";
import { generateText, jsonSchema, Output } from "ai";
import { z } from "zod/v4";
import { localBrowser, Stagehand } from "@browserbasehq/stagehand";

const TASK = process.argv[2];
const OUT = process.env.OUT_DIR ?? "/out";
const BASE_URL = process.env.OPENAI_BASE_URL;
const MODEL = process.env.MOUSEION_MODEL ?? "z-ai/glm-5.3-flash";
const KEY = process.env.OPENAI_API_KEY;
const tasks = JSON.parse(readFileSync(new URL("../tasks.json", import.meta.url), "utf8"));
const task = tasks.find((t) => t.name === TASK);
if (!task || !BASE_URL || !KEY) {
  console.error("usage: run_task.mjs <task> (OPENAI_BASE_URL, OPENAI_API_KEY in the environment)");
  process.exit(2);
}

let seq = 0;
const log = (entry) => appendFileSync(`${OUT}/world.jsonl`, `${JSON.stringify({ seq: seq++, t: Date.now(), ...entry })}\n`);

// ---------- the extension's own AI SDK path (aiSdkClient.ts, 4.5.0), with the protocol's zod checks left out ----------

function aiSdkMessages(messages) {
  const toolNames = new Map();
  const result = [];
  for (const message of messages) {
    const blocks = Array.isArray(message.content) ? message.content : [message.content];
    const standardBlocks = blocks.filter((block) => block.type === "text" || block.type === "image");
    if (standardBlocks.length > 0) {
      if (message.role === "user") {
        result.push({
          role: "user",
          content: standardBlocks.map((block) => {
            if (block.type === "text") return { type: "text", text: block.text };
            return { type: "image", image: block.data, mediaType: block.mimeType };
          }),
        });
      } else {
        result.push({
          role: "assistant",
          content: standardBlocks.map((block) => {
            if (block.type === "text") return { type: "text", text: block.text };
            return { type: "file", data: block.data, mediaType: block.mimeType };
          }),
        });
      }
    }
    for (const block of blocks) {
      if (block.type === "tool_use") {
        toolNames.set(block.id, block.name);
        result.push({ role: "assistant", content: [{ type: "tool-call", toolCallId: block.id, toolName: block.name, input: block.input }] });
      }
      if (block.type === "tool_result") {
        const toolName = toolNames.get(block.toolUseId);
        if (!toolName) throw new TypeError(`Unknown tool call ID: ${block.toolUseId}`);
        result.push({
          role: "tool",
          content: [{
            type: "tool-result",
            toolCallId: block.toolUseId,
            toolName,
            output: block.structuredContent
              ? { type: "json", value: block.structuredContent }
              : { type: "text", value: block.content.map((c) => (c.type === "text" ? c.text : c.data)).join("\n") },
          }],
        });
      }
    }
  }
  return result;
}

async function generateWithAiSdk(model, params) {
  const configuredTools = "tools" in params ? params.tools : undefined;
  const configuredToolChoice = "toolChoice" in params ? params.toolChoice : undefined;
  if (configuredToolChoice && !configuredTools?.length) throw new TypeError("toolChoice requires at least one tool");
  const tools = configuredTools?.length
    ? Object.fromEntries(configuredTools.map((tool) => [tool.name, { description: tool.description, inputSchema: jsonSchema(tool.inputSchema) }]))
    : undefined;
  const response = await generateText({
    model,
    instructions: params.systemPrompt,
    messages: aiSdkMessages(params.messages),
    temperature: params.temperature,
    stopSequences: params.stopSequences,
    tools,
    toolChoice: tools ? (configuredToolChoice?.mode ?? "auto") : undefined,
    ...(params.responseFormat?.type === "json_schema"
      ? {
          output: Output.object({
            name: params.responseFormat.name,
            description: params.responseFormat.description,
            schema: z.fromJSONSchema(params.responseFormat.schema),
          }),
        }
      : {}),
  });
  const value = {
    text: response.text,
    finishReason: response.finishReason,
    toolCalls: response.toolCalls ?? [],
    usage: response.usage,
    ...(params.responseFormat?.type === "json_schema" ? { output: response.output } : {}),
  };
  const content = [
    { type: "text", text: value.text },
    ...value.toolCalls.map((c) => ({ type: "tool_use", id: c.toolCallId, name: c.toolName, input: c.input })),
  ];
  const result = {
    role: "assistant",
    content: content.length === 1 ? content[0] : content,
    stopReason: value.finishReason ?? undefined,
    usage: {
      inputTokens: value.usage.inputTokens ?? 0,
      outputTokens: value.usage.outputTokens ?? 0,
      totalTokens: value.usage.totalTokens ?? 0,
      ...(value.usage.reasoningTokens == null ? {} : { reasoningTokens: value.usage.reasoningTokens }),
      ...(value.usage.cachedInputTokens == null ? {} : { cachedInputTokens: value.usage.cachedInputTokens }),
    },
  };
  return params.responseFormat?.type === "json_schema"
    ? { ...result, outputFormat: "json_schema", structuredContent: value.output }
    : { ...result, outputFormat: "text" };
}

// ---------- the run ----------

const provider = createOpenAI({ baseURL: BASE_URL, apiKey: KEY });
const languageModel = provider.chat(MODEL);
let page;
let calls = 0;

async function snapshotNow() {
  try {
    const s = await Promise.race([page.snapshot(), new Promise((_, no) => setTimeout(() => no(new Error("snapshot timeout")), 20_000))]);
    return { tree: s.formattedTree, xpathMap: s.xpathMap, urlMap: s.urlMap };
  } catch (error) {
    return { error: String(error?.stack ?? error) };
  }
}

async function generate(params) {
  const n = calls++;
  const snapshot = await snapshotNow();
  let url = null;
  try { url = await page.url(); } catch {}
  log({ kind: "call", n, name: params.responseFormat?.name ?? null, url, snapshot, params });
  try {
    const result = await generateWithAiSdk(languageModel, params);
    log({ kind: "result", n, result });
    return result;
  } catch (error) {
    log({ kind: "result", n, error: String(error?.stack ?? error), name: error?.name ?? null });
    throw error;
  }
}

function rewardPosted() {
  const f = `${OUT}/rewards.jsonl`;
  return existsSync(f) && readFileSync(f, "utf8").trim().length > 0;
}

const started = Date.now();
// chromiumSandbox: false, as in any container without user namespaces (Stagehand adds --no-sandbox itself as root or under CI)
const browser = await localBrowser.launch({ headless: true, chromiumSandbox: false, executablePath: process.env.CHROME_PATH ?? "/usr/bin/chromium" });
let exitCode = 0;
let stagehand;
try {
  stagehand = await Stagehand.create({ browser, model: { generate } });
  [page] = await browser.context.pages();
  log({ kind: "start", task: task.name, model: MODEL, base_url_path: new URL(BASE_URL).pathname });
  await page.goto(task.url);
  await page.waitForLoadState("load");
  let query = null;
  if (task.query_selector) {
    query = (await page.locator(task.query_selector).innerText()).trim();
    log({ kind: "query", selector: task.query_selector, text: query });
  }
  const fill = (s) => (query === null ? s : s.replaceAll("{query}", query));
  for (const step of task.steps) {
    const rounds = step.until_reward ?? 1;
    for (let r = 0; r < rounds; r++) {
      if (step.until_reward && rewardPosted()) break;
      const instruction = fill(step.instruction);
      try {
        if (step.op === "act") {
          const res = await stagehand.act(instruction);
          log({ kind: "step", op: "act", instruction, round: r, result: res });
        } else if (step.op === "observe") {
          const res = await stagehand.observe(instruction);
          log({ kind: "step", op: "observe", instruction, round: r, result: res });
          if (step.then === "act_all") {
            for (const action of res.data) {
              const done = await stagehand.act(action);
              log({ kind: "step", op: "act_action", action, round: r, result: done });
            }
          }
        } else if (step.op === "extract") {
          const schema = z.fromJSONSchema(step.schema);
          const res = await stagehand.extract(instruction, schema);
          log({ kind: "step", op: "extract", instruction, round: r, result: res });
        } else throw new Error(`unknown op ${step.op}`);
      } catch (error) {
        log({ kind: "step", op: step.op, instruction, round: r, error: String(error?.stack ?? error), name: error?.name ?? null });
      }
    }
  }
} catch (error) {
  exitCode = 1;
  log({ kind: "fatal", error: String(error?.stack ?? error) });
  console.error(error);
} finally {
  log({ kind: "end", calls, reward: rewardPosted(), seconds: (Date.now() - started) / 1000 });
  try { await stagehand?.close(); } catch {}
  try { await browser.close(); } catch {}
}
writeFileSync(`${OUT}/result.json`, JSON.stringify({ task: task.name, calls, exit: exitCode }, null, 1));
process.exit(exitCode);
