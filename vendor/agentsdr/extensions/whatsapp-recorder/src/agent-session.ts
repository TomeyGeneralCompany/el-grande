import type { AgentHandlers } from "./live-agent";

/** AI calling now fails closed; audio remains available for the human operator. */
export class AgentSession {
  constructor(private readonly handlers: AgentHandlers) {}

  async start(): Promise<void> {
    this.handlers.trace("Automated voice AI is disabled; use a human operator for calls.");
  }

  prepareGreeting(): void {}
  greet(): void {}
  async greetingHeld(_maxMs: number): Promise<boolean> { return false; }
  sendAudio(_pcm: ArrayBuffer): void {}
  takeHeardAudio(): Int16Array | null { return null; }
  close(): void {}
}
