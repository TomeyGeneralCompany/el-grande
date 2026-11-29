import type { AgentOutcomeKind } from "../../../src/lib/calls/contract";

export type AgentHandlers = {
  play(pcm: ArrayBuffer, rate: number): void;
  interrupt(): void;
  hangup(reason: string): void;
  outcome(report: { outcome: AgentOutcomeKind; summary: string | null; when: string | null; whenAt: string | null }): void;
  ready?(): void;
  transcript?(who: "lead" | "agent", text: string, why: "turn" | "interrupted"): void;
  trace(step: string): void;
};

/** Compatibility shell for call UI flows; hosted voice model sockets are removed. */
export class LiveAgent {
  private closed = false;

  constructor(private readonly handlers: AgentHandlers) {}

  async start(): Promise<void> {
    this.closed = true;
    this.handlers.trace("AI agent: no session — automated voice AI is disabled; use a human operator for calls.");
  }

  prepareGreeting(): void {}
  greet(): void {}
  async greetingHeld(_maxMs: number): Promise<boolean> { return false; }
  sendAudio(_pcm: ArrayBuffer): void {}
  takeHeardAudio(): Int16Array | null { return null; }
  close(): void { this.closed = true; }
}
