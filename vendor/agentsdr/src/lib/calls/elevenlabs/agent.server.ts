import "server-only";
import { CallApiError } from "../sessions";
import type { AgentTokenRequest, AgentTokenResponse } from "../contract";
import type { Rehearsal } from "../rehearsal";
import type { ElevenLabsMode, ElevenLabsSessionResponse, ElevenLabsVoice } from "./contract";
import type { callSessions } from "../schema";

const disabled = () => new CallApiError(410, "Hosted voice AI is disabled. Use a human operator for calls.");

export async function ensureElevenLabsAgent(_mode: ElevenLabsMode): Promise<string> { throw disabled(); }
export function voiceForCall(voiceId: string | null): { voice: string; stillPreparing: string | null } {
  return { voice: voiceId ?? "", stillPreparing: null };
}
export async function warmElevenLabsVoice(_voiceId: string | null): Promise<void> { return; }
export async function callVoiceEngine(_campaignContactId: string | null): Promise<{ engine: "gemini" | "elevenlabs"; voice: string | null }> {
  return { engine: "gemini", voice: null };
}
export async function mintElevenLabsCallToken(
  _row: typeof callSessions.$inferSelect, _request: AgentTokenRequest, _voice: string | null,
): Promise<AgentTokenResponse> { throw disabled(); }
export async function elevenLabsRehearsalSession(
  _rehearsal: Rehearsal, _mode: ElevenLabsMode, _voiceId: string | null,
): Promise<ElevenLabsSessionResponse> { throw disabled(); }
export async function listElevenLabsVoices(): Promise<ElevenLabsVoice[]> { return []; }
