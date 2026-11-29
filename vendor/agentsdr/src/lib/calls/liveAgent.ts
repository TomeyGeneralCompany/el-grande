import "server-only";

import { and, asc, eq, inArray } from "drizzle-orm";
import { db } from "@/lib/db";
import { crmKnowledgeDocuments, crmKnowledgeDocumentVersions } from "@/lib/crm/schema";
import { inOrg, maybeCurrentOrganizationId } from "@/lib/tenancy/scope";
import { pcm16Wav } from "../../../extensions/whatsapp-recorder/src/wav";
import { renderAiInstructions } from "@/lib/crm/ai/instructions";
import { DEFAULT_CALLING_INSTRUCTIONS, fillCallingPlaceholders } from "./callingInstructions";
import { goalVariables, loadAgentContext, loadCampaignKnowledgeIds, type AgentPromptContext } from "./agentContext";
import {
  AGENT_OUTCOMES,
  AGENT_VOICES,
  DEFAULT_AGENT_NAME,
  DEFAULT_AGENT_VOICE,
  MAX_AGENT_BRIEF_CHARS,
  MAX_AGENT_NAME_CHARS,
  type AgentOutcome,
  type AgentTokenRequest,
  type AgentCallNotes,
  type AgentTokenResponse,
  type RecorderLead,
} from "./contract";
import type { callSessions } from "./schema";
import { CallApiError } from "./sessions";
import { fillPrompt } from "@/lib/prompts/template";
import { PROMPTS, type PromptName } from "@/lib/prompts/registry";
import { getPromptTemplate, getPromptTemplates, traceGeneration, type ResolvedPrompt } from "@/lib/observability/langfuse";

type CallSessionRow = typeof callSessions.$inferSelect;

/** Hosted voice AI is disabled in this local Qwen integration. */
const LIVE_MODEL = "disabled";
const NEW_SESSION_WINDOW_MS = 2 * 60_000;
const TOKEN_LIFETIME_MS = 30 * 60_000;

export function parseAgentTokenRequest(value: unknown): AgentTokenRequest {
  if (!value || typeof value !== "object") throw new CallApiError(400, "Expected a JSON object");
  const body = value as Record<string, unknown>;
  const brief = typeof body.brief === "string" ? body.brief.trim() : "";
  if (!brief) throw new CallApiError(400, "The agent needs a brief");
  if (brief.length > MAX_AGENT_BRIEF_CHARS) throw new CallApiError(400, `The brief is over ${MAX_AGENT_BRIEF_CHARS} characters`);
  return { brief, lead: parseLead(body.lead), name: parseAgentName(body.name), voice: parseAgentVoice(body.voice) };
}

/** The agent's name, or null for the default. */
export function parseAgentName(value: unknown): string | null {
  const name = typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";
  if (!name) return null;
  if (name.length > MAX_AGENT_NAME_CHARS) throw new CallApiError(400, `The agent's name is over ${MAX_AGENT_NAME_CHARS} characters`);
  return name;
}

/** One of AGENT_VOICES, or null for the default. */
export function parseAgentVoice(value: unknown): string | null {
  if (value === undefined || value === null || value === "") return null;
  if (typeof value !== "string" || !AGENT_VOICES.some((voice) => voice.id === value)) {
    throw new CallApiError(400, "Unknown voice for the agent");
  }
  return value;
}

/** The body of POST …/outcome: what the agent's record_outcome tool was called with. */
export function parseAgentOutcome(value: unknown): AgentOutcome {
  if (!value || typeof value !== "object") throw new CallApiError(400, "Expected a JSON object");
  const body = value as Record<string, unknown>;
  const outcome = AGENT_OUTCOMES.find((kind) => kind === body.outcome);
  if (!outcome) throw new CallApiError(400, "Unknown outcome");
  const text = (key: string, max: number) => {
    const raw = typeof body[key] === "string" ? (body[key] as string).trim() : "";
    return raw ? raw.slice(0, max) : null;
  };
  return { outcome, summary: text("summary", 500), when: text("when", 120), whenAt: parseWhenAt(body.whenAt), recordedAt: new Date().toISOString() };
}

const WHEN_AT_PAST_MS = 60 * 60_000;
const WHEN_AT_FUTURE_MS = 60 * 24 * 60 * 60_000;

/** The agreed instant, kept only if it is an ISO 8601 time between an hour ago and 60 days ahead; a model's arithmetic slips. */
export function parseWhenAt(value: unknown, now = Date.now()): string | null {
  if (typeof value !== "string") return null;
  const text = value.trim();
  // The offset is required: without one Date.parse reads the server's own zone (UTC), hours off for the lead.
  if (!/^\d{4}-\d{2}-\d{2}T.*(Z|[+-]\d{2}:?\d{2})$/i.test(text)) return null;
  const at = Date.parse(text);
  if (Number.isNaN(at) || at < now - WHEN_AT_PAST_MS || at > now + WHEN_AT_FUTURE_MS) return null;
  return text;
}

function parseLead(value: unknown): RecorderLead | null {
  if (!value || typeof value !== "object") return null;
  const lead = value as Record<string, unknown>;
  const text = (key: string) => (typeof lead[key] === "string" ? (lead[key] as string).slice(0, 200) : null);
  return { name: text("name"), detail: text("detail"), firstName: text("firstName"), company: text("company") };
}

/** Hosted voice AI is disabled; the call workflow requires a human operator. */
export async function mintAgentToken(_row: CallSessionRow, _request: AgentTokenRequest): Promise<AgentTokenResponse> {
  throw new CallApiError(410, "Hosted voice AI is disabled. Use a human operator for calls.");
}

const CALL_NOTE_PROMPTS = {
  greeting: "calls/note-greeting",
  silenceCheck: "calls/note-silence-check",
  carryOn: "calls/note-carry-on",
  sayGoodbye: "calls/note-say-goodbye",
  silenceGoodbye: "calls/note-silence-goodbye",
} as const satisfies Record<keyof AgentCallNotes, PromptName>;

/** The mid-call notes, from Langfuse (or code), for the extension and rehearsals. */
export async function callNotes(): Promise<{ notes: AgentCallNotes; prompts: ResolvedPrompt[] }> {
  const keys = Object.keys(CALL_NOTE_PROMPTS) as (keyof AgentCallNotes)[];
  const resolved = await getPromptTemplates(keys.map((key) => CALL_NOTE_PROMPTS[key]));
  return {
    notes: Object.fromEntries(keys.map((key) => [key, fillPrompt(resolved[CALL_NOTE_PROMPTS[key]].text, {})])) as AgentCallNotes,
    prompts: Object.values(resolved),
  };
}

/** Voice rehearsal is disabled with hosted voice AI. */
export async function mintRehearsalToken(_request: AgentTokenRequest, _knowledge: KnowledgeDocument[], _context: AgentPromptContext): Promise<AgentTokenResponse> {
  throw new CallApiError(410, "Hosted voice AI is disabled.");
}

/** The Langfuse prompts a live session is built from (src/lib/prompts/calls.ts). */
export const LIVE_SETUP_PROMPTS = [
  "calls/agent-system",
  "calls/tool-record-outcome",
  "calls/tool-record-outcome-kinds",
  "calls/tool-wait-for-them",
  "calls/tool-end-call",
] as const satisfies readonly PromptName[];
export type LiveSetupTemplates = Record<(typeof LIVE_SETUP_PROMPTS)[number], string>;
/** The copies in code: what tests and an unconfigured Langfuse use. */
export const CODE_LIVE_SETUP_TEMPLATES = Object.fromEntries(LIVE_SETUP_PROMPTS.map((name) => [name, PROMPTS[name].template])) as LiveSetupTemplates;

/** The live templates from Langfuse (or code), with the versions used, for tracing. */
export async function resolveLiveSetupTemplates(): Promise<{ templates: LiveSetupTemplates; prompts: ResolvedPrompt[] }> {
  const resolved = await getPromptTemplates(LIVE_SETUP_PROMPTS);
  const prompts = LIVE_SETUP_PROMPTS.map((name) => resolved[name]);
  return { templates: Object.fromEntries(prompts.map((prompt) => [prompt.name, prompt.text])) as LiveSetupTemplates, prompts };
}

/** The Live session, in the API's own JSON shape (BidiGenerateContentSetup). */
export function liveSetup(
  request: AgentTokenRequest,
  knowledge: KnowledgeDocument[],
  context: AgentPromptContext = {},
  templates: LiveSetupTemplates = CODE_LIVE_SETUP_TEMPLATES,
) {
  return {
    model: `models/${LIVE_MODEL}`,
    generationConfig: {
      responseModalities: ["AUDIO"],
      speechConfig: { voiceConfig: { prebuiltVoiceConfig: { voiceName: request.voice ?? DEFAULT_AGENT_VOICE } } },
    },
    // Background noise on the lead's line counted as them talking: the agent
    // held its greeting for 8.5 s after the pick-up, until the noise paused
    // (23 Oct 2026). Low start-of-speech sensitivity needs clearer speech
    // before it yields; everything else stays at Gemini's defaults.
    realtimeInputConfig: { automaticActivityDetection: { startOfSpeechSensitivity: "START_SENSITIVITY_LOW" } },
    systemInstruction: { parts: [{ text: agentInstructions(request, knowledge, context, templates["calls/agent-system"]) }] },
    tools: [
      {
        functionDeclarations: [
          {
            name: "record_outcome",
            description: fillPrompt(templates["calls/tool-record-outcome"], {}),
            parameters: {
              type: "OBJECT",
              properties: {
                outcome: {
                  type: "STRING",
                  enum: [...AGENT_OUTCOMES],
                  description: fillPrompt(templates["calls/tool-record-outcome-kinds"], {}),
                },
                summary: { type: "STRING", description: "One sentence on what happened and anything they asked for." },
                when: {
                  type: "STRING",
                  description: "For meeting_booked, human_callback or call_back: the day and time as agreed, in their words (\"Thursday around 4 pm\").",
                },
                whenAt: {
                  type: "STRING",
                  description:
                    "The exact instant of an agreed meeting or call-back time, ISO 8601 with UTC offset (2026-10-29T16:00:00+05:30), worked out from the current date and time in your instructions. Omit if no time was agreed.",
                },
              },
              required: ["outcome", "summary"],
            },
          },
          {
            name: "wait_for_them",
            description: fillPrompt(templates["calls/tool-wait-for-them"], {}),
            parameters: { type: "OBJECT", properties: {} },
          },
          {
            name: "end_call",
            description: fillPrompt(templates["calls/tool-end-call"], {}),
            parameters: {
              type: "OBJECT",
              properties: { reason: { type: "STRING", description: "Why the call is ending, in a few words." } },
            },
          },
        ],
      },
    ],
    inputAudioTranscription: {},
    outputAudioTranscription: {},
  };
}

/**
 * The agent's system prompt (calls/agent-system in Langfuse): a short fixed
 * part about being on a phone call, then everything the organization writes.
 * Only what the calling system depends on is worded there: that it is a live
 * cold phone call (one voice, one point at a time, wait for answers), who the
 * agent is, honesty that it is an AI, what will actually happen after the
 * call, and its tools. How it opens, pitches, handles objections, proposes
 * the next step and ends belongs to the calling instructions (Settings →
 * Instructions → Calling; the defaults in callingInstructions.ts). Rules like
 * "never quote a number unless asked" used to sit in code, out of sight, and
 * overrode what organizations wrote (persona test, 4 Nov 2026).
 */
export function agentInstructions(
  { brief, lead, name, voice }: AgentTokenRequest,
  knowledge: KnowledgeDocument[],
  context: AgentPromptContext = {},
  template: string = PROMPTS["calls/agent-system"].template,
  /** ElevenLabs sends no call notes; telling it about them made it write its own, spoken aloud. */
  engine: "gemini" | "elevenlabs" = "gemini",
): string {
  const agentName = name ?? DEFAULT_AGENT_NAME;
  const female = (AGENT_VOICES.find((option) => option.id === voice)?.gender ?? "female") === "female";
  const firstName = lead?.firstName?.trim() || null;
  return fillPrompt(template, {
    agent_name: agentName,
    who: [lead?.name, lead?.company ?? null, lead?.detail].filter(Boolean).join(", "),
    inbound: !!context.inbound,
    call_notes: engine === "gemini",
    now: context.now ?? null,
    female,
    ...goalVariables(context.goal ?? null),
    brief,
    knowledge: knowledge.map((document) => `## ${document.title}\n${document.content}`).join("\n"),
    history: context.history?.lines ?? null,
    spoke_before: !!context.history?.spokeBefore,
    calling_instructions:
      renderAiInstructions(context.callingInstructions?.length ? context.callingInstructions : DEFAULT_CALLING_INSTRUCTIONS)
        ?.split("\n")
        .map((line) => fillCallingPlaceholders(line, { agentName, firstName }))
        .join("\n") ?? "",
  });
}

export type KnowledgeDocument = { title: string; content: string };

/** Most useful first: company and product before case studies. */
const KNOWLEDGE_ORDER = ["company", "product", "pricing", "faq", "objection", "scheduling", "custom", "case_study"];

/**
 * The CRM Knowledge an agent call is grounded in: the documents an AI
 * campaign selected (`ids`; empty = none), or else the organization's
 * documents marked "always include" — the same set that grounds the
 * call-transcript classification (leadStage.ts). Archived ones never count.
 */
export async function agentKnowledge(ids: string[] | null = null): Promise<KnowledgeDocument[]> {
  if (ids && !ids.length) return [];
  const rows = await db
    .select({ title: crmKnowledgeDocuments.title, kind: crmKnowledgeDocuments.kind, content: crmKnowledgeDocumentVersions.content })
    .from(crmKnowledgeDocuments)
    .innerJoin(
      crmKnowledgeDocumentVersions,
      and(
        eq(crmKnowledgeDocumentVersions.documentId, crmKnowledgeDocuments.id),
        eq(crmKnowledgeDocumentVersions.version, crmKnowledgeDocuments.latestVersion),
      ),
    )
    .where(
      and(
        inOrg(crmKnowledgeDocuments),
        eq(crmKnowledgeDocuments.active, true),
        ids ? inArray(crmKnowledgeDocuments.id, ids) : eq(crmKnowledgeDocuments.alwaysInclude, true),
      ),
    )
    .orderBy(asc(crmKnowledgeDocuments.title));
  return orderKnowledge(rows);
}

/**
 * Every selected document, whole. A cap of 5,000 characters a document and
 * 12,000 in all gave the agent 41% of one organization's knowledge (4 Nov
 * 2026): their pricing section never reached a call, so it told two leads it
 * could not discuss price. CRM drafts dropped their budget for the same reason.
 */
export function orderKnowledge(rows: { title: string; kind: string; content: string }[]): KnowledgeDocument[] {
  const rank = (kind: string) => {
    const index = KNOWLEDGE_ORDER.indexOf(kind);
    return index === -1 ? KNOWLEDGE_ORDER.length : index;
  };
  return [...rows]
    .sort((a, b) => rank(a.kind) - rank(b.kind))
    .map((row) => ({ title: row.title, content: row.content.trim() }))
    .filter((document) => document.content);
}

/** Test option: the extension uploads the exact audio the model heard (see AgentTokenResponse). */
export function saveHeardAudio(): boolean {
  return process.env.AGENT_SAVE_HEARD_AUDIO?.trim() === "true";
}

// --- Rehearsal ----------------------------------------------------------------

export type RehearsalTurn = { role: "lead" | "agent"; text: string };
export type RehearsalResult = { reply: string; tools: { name: string; args: Record<string, unknown> }[] };

/**
 * One agent turn of a rehearsal: the real session setup (liveSetup, so the
 * prompt is exactly a call's) over a server-side Gemini Live socket, the typed
 * conversation sent as text, the agent's speech read back as its transcript.
 * Runs in the organization scope; the caller supplies the context.
 */
export async function rehearseAgent(
  _request: AgentTokenRequest,
  _knowledge: KnowledgeDocument[],
  _context: AgentPromptContext,
  _turns: RehearsalTurn[],
): Promise<RehearsalResult> {
  throw new CallApiError(410, "Hosted voice AI is disabled.");
}

/** Voice samples are disabled with hosted voice AI. */
export function voiceSample(_voice: string | null, _name: string | null): Promise<Uint8Array<ArrayBuffer>> {
  return Promise.reject(new CallApiError(410, "Hosted voice AI is disabled."));
}
