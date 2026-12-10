// Gemini CLI 0.71.1's local loop detection (services/loopDetectionService.ts, tag v0.71.1): repeated tool calls (a
// cycle of 1-5 calls repeated 5 times) and "chanting" text (a 50-character chunk seen 10 times close together), fed
// with the stream's events in order; plus the LLM check's schedule (from turn 30, every 10 turns while it fails).
// Apache-2.0, Copyright 2025 Google LLC (the notice is in NOTES.md).
import { createHash } from "node:crypto";

const TOOL_CALL_LOOP_THRESHOLD = 5;
const CONTENT_LOOP_THRESHOLD = 10;
const CONTENT_CHUNK_SIZE = 50;
const MAX_HISTORY_LENGTH = 5000;
const sha = (s: string) => createHash("sha256").update(s).digest("hex");

export type LoopEvent = { kind: "content"; text: string } | { kind: "call"; name: string; args: object };

export class LoopDetector {
  private toolCallHistory: string[] = [];
  private streamContentHistory = "";
  private contentStats = new Map<string, number[]>();
  private lastContentIndex = 0;
  private loopDetected = false;
  detectedCount = 0;
  lastDetail?: string;
  private inCodeBlock = false;
  turnsInCurrentPrompt = 0;
  llmCheckInterval = 10;
  lastCheckTurn = 0;

  /** addAndCheck: the detection count (0 = none). */
  addAndCheck(e: LoopEvent): number {
    if (this.loopDetected) return this.detectedCount;
    let isLoop = false;
    let detail: string | undefined;
    if (e.kind === "call") {
      this.resetContentTracking();
      isLoop = this.checkToolCallLoop(e);
      if (isLoop) detail = `Repeated tool call: ${e.name} with arguments ${JSON.stringify(e.args)}`;
    } else {
      isLoop = this.checkContentLoop(e.text);
      if (isLoop) {
        detail = `Repeating content detected: "${this.streamContentHistory.substring(Math.max(0, this.lastContentIndex - 20), this.lastContentIndex + CONTENT_CHUNK_SIZE).trim()}..."`;
      }
    }
    if (!isLoop) return 0;
    this.loopDetected = true;
    this.detectedCount++;
    this.lastDetail = detail;
    return this.detectedCount;
  }

  /** turnStarted's bookkeeping: whether the LLM check runs at this turn (it never confirms a loop through KIT). */
  turnStarted(afterTurns: number): boolean {
    if (this.loopDetected) return false;
    this.turnsInCurrentPrompt++;
    if (this.turnsInCurrentPrompt >= afterTurns && this.turnsInCurrentPrompt - this.lastCheckTurn >= this.llmCheckInterval) {
      this.lastCheckTurn = this.turnsInCurrentPrompt;
      return true;
    }
    return false;
  }

  /** The LLM check answered with a confidence below 0.9 (updateCheckInterval). */
  updateCheckInterval(confidence: number): void {
    this.llmCheckInterval = Math.round(5 + (15 - 5) * (1 - confidence));
  }

  clearDetection(): void {
    this.loopDetected = false;
  }

  private checkToolCallLoop(call: { name: string; args: object }): boolean {
    this.toolCallHistory.push(sha(`${call.name}:${JSON.stringify(call.args)}`));
    const max = 5 * TOOL_CALL_LOOP_THRESHOLD;
    if (this.toolCallHistory.length > max) this.toolCallHistory = this.toolCallHistory.slice(-max);
    const n = this.toolCallHistory.length;
    const R = TOOL_CALL_LOOP_THRESHOLD;
    for (let k = 1; k <= 5; k++) {
      const required = k * R;
      if (n < required) continue;
      const cycle = this.toolCallHistory.slice(-k);
      let match = true;
      for (let i = 0; i < required; i++) {
        if (this.toolCallHistory[n - (required - i)] !== cycle[i % k]) { match = false; break; }
      }
      if (match) return true;
    }
    return false;
  }

  private checkContentLoop(content: string): boolean {
    const numFences = (content.match(/```/g) ?? []).length;
    const hasTable = /(^|\n)\s*(\|.*\||[|+-]{3,})/.test(content);
    const hasListItem = /(^|\n)\s*[*-+]\s/.test(content) || /(^|\n)\s*\d+\.\s/.test(content);
    const hasHeading = /(^|\n)#+\s/.test(content);
    const hasBlockquote = /(^|\n)>\s/.test(content);
    const isDivider = /^[+-_=*─-╿]+$/.test(content);
    if (numFences || hasTable || hasListItem || hasHeading || hasBlockquote || isDivider) this.resetContentTracking();
    const wasInCodeBlock = this.inCodeBlock;
    this.inCodeBlock = numFences % 2 === 0 ? this.inCodeBlock : !this.inCodeBlock;
    if (wasInCodeBlock || this.inCodeBlock || isDivider) return false;
    this.streamContentHistory += content;
    this.truncateAndUpdate();
    return this.analyzeContentChunksForLoop();
  }

  private truncateAndUpdate(): void {
    if (this.streamContentHistory.length <= MAX_HISTORY_LENGTH) return;
    const cut = this.streamContentHistory.length - MAX_HISTORY_LENGTH;
    this.streamContentHistory = this.streamContentHistory.slice(cut);
    this.lastContentIndex = Math.max(0, this.lastContentIndex - cut);
    for (const [hash, old] of this.contentStats.entries()) {
      const adj = old.map((i) => i - cut).filter((i) => i >= 0);
      if (adj.length > 0) this.contentStats.set(hash, adj);
      else this.contentStats.delete(hash);
    }
  }

  private analyzeContentChunksForLoop(): boolean {
    while (this.lastContentIndex + CONTENT_CHUNK_SIZE <= this.streamContentHistory.length) {
      const chunk = this.streamContentHistory.substring(this.lastContentIndex, this.lastContentIndex + CONTENT_CHUNK_SIZE);
      if (this.isLoopDetectedForChunk(chunk, sha(chunk))) return true;
      this.lastContentIndex++;
    }
    return false;
  }

  private isLoopDetectedForChunk(chunk: string, hash: string): boolean {
    const existing = this.contentStats.get(hash);
    if (!existing) {
      this.contentStats.set(hash, [this.lastContentIndex]);
      return false;
    }
    if (this.streamContentHistory.substring(existing[0]!, existing[0]! + CONTENT_CHUNK_SIZE) !== chunk) return false;
    existing.push(this.lastContentIndex);
    if (existing.length < CONTENT_LOOP_THRESHOLD) return false;
    const recent = existing.slice(-CONTENT_LOOP_THRESHOLD);
    const avg = (recent.at(-1)! - recent[0]!) / (CONTENT_LOOP_THRESHOLD - 1);
    if (avg > CONTENT_CHUNK_SIZE * 5) return false;
    const periods = new Set<string>();
    for (let i = 0; i < recent.length - 1; i++) periods.add(this.streamContentHistory.substring(recent[i]!, recent[i + 1]!));
    return periods.size <= Math.floor(CONTENT_LOOP_THRESHOLD / 2);
  }

  private resetContentTracking(): void {
    this.streamContentHistory = "";
    this.contentStats.clear();
    this.lastContentIndex = 0;
  }
}
