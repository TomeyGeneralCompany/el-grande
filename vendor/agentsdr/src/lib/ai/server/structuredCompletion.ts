import "server-only";
import type { LocalQwenModelSelection } from "@/lib/ai/local-qwen-types";
import type { ResolvedPrompt } from "@/lib/observability/langfuse";
import { completeWithElGrandeQwen } from "./qwenController";

export type StructuredCompletionTrace = {
  name: string;
  prompts?: ResolvedPrompt[];
  metadata?: Record<string, unknown>;
  sessionId?: string;
};

export type StructuredCompletionInput = {
  requestedModel?: LocalQwenModelSelection;
  timeoutMs: number;
  systemPrompt: string;
  userPrompt: string;
  maxOutputTokens: number;
  jsonSchema: Record<string, unknown>;
  schemaName: string;
  paragraphPlan?: Record<string, { count: number; min_words?: number; max_words?: number }>;
  schemaDescription?: string;
  accept?: (text: string) => void;
  plugins?: Array<Record<string, unknown>>;
  onRequest?: (request: Record<string, unknown>) => void;
  maxAttempts?: number;
  signal?: AbortSignal;
  trace?: StructuredCompletionTrace;
};

export type StructuredCompletionResult = {
  text: string;
  provider: string;
  model: string;
  request: Record<string, unknown>;
  response: unknown;
  usage: { inputTokens?: number; outputTokens?: number };
  attempts: number;
};

export async function completeStructuredWithQwen(input: StructuredCompletionInput): Promise<StructuredCompletionResult> {
  const request = {
    model: "qwen3:4b",
    operation: input.schemaName,
    schema: input.jsonSchema,
    max_output_tokens: Math.min(input.maxOutputTokens, 2048),
  };
  input.onRequest?.(request);
  const result = await completeWithElGrandeQwen({
    systemPrompt: input.systemPrompt,
    userPrompt: input.userPrompt,
    jsonSchema: input.jsonSchema,
    maxOutputTokens: input.maxOutputTokens,
    timeoutMs: input.timeoutMs,
    signal: input.signal,
    operation: input.schemaName,
    paragraphPlan: input.paragraphPlan,
    requestedModel: input.requestedModel,
  });
  const text = JSON.stringify(result.value);
  input.accept?.(text);
  return {
    text,
    provider: result.provider,
    model: result.model,
    request,
    response: result.response,
    usage: {},
    attempts: 1,
  };
}
