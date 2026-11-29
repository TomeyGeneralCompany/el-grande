import "server-only";
import { randomUUID } from "node:crypto";
import { isIP } from "node:net";
import type { LocalQwenModelSelection } from "../local-qwen-types";

const CONTROLLER = process.env.EL_GRANDE_CONTROLLER_URL ?? "http://127.0.0.1:8766";
const TOKEN = process.env.EL_GRANDE_CONTROLLER_TOKEN ?? "";

function controllerOrigin(): string {
  let url: URL;
  try { url = new URL(CONTROLLER); } catch { throw new Error("Invalid El Grande controller URL"); }
  const host = url.hostname.toLowerCase().replace(/^\[|\]$/g, "");
  const octets = host.split(".").map(Number);
  const loopback = host === "localhost" || host === "::1" || (isIP(host) === 4 && octets[0] === 127);
  const privateV4 = isIP(host) === 4 && (octets[0] === 10 || (octets[0] === 172 && octets[1] >= 16 && octets[1] <= 31) || (octets[0] === 192 && octets[1] === 168));
  const dockerHost = host === "host.docker.internal";
  if (url.protocol !== "http:" || url.username || url.password || url.pathname !== "/" || url.search || url.hash
      || !(loopback || privateV4 || dockerHost)) {
    throw new Error("El Grande controller URL must point to a local or private-network host");
  }
  return url.origin;
}

export async function controllerReady(): Promise<void> {
  if (TOKEN.length < 32) throw new Error("El Grande Qwen controller token is not configured");
  const response = await fetch(`${controllerOrigin()}/health`, {
    headers: { Authorization: `Bearer ${TOKEN}` }, signal: AbortSignal.timeout(5_000),
  });
  const payload = await response.json() as { ok?: boolean; model?: string };
  if (!response.ok || payload.ok !== true || payload.model !== "qwen3:4b") {
    throw new Error("El Grande local Qwen3 controller is unavailable");
  }
}

export async function completeWithElGrandeQwen(input: {
  systemPrompt: string;
  userPrompt: string;
  jsonSchema: Record<string, unknown>;
  maxOutputTokens: number;
  timeoutMs: number;
  signal?: AbortSignal;
  operation: string;
  paragraphPlan?: Record<string, { count: number; min_words?: number; max_words?: number }>;
  requestedModel?: LocalQwenModelSelection;
}) {
  if (TOKEN.length < 32) throw new Error("El Grande Qwen controller token is not configured");
  if (input.requestedModel && (input.requestedModel.provider !== "el_grande_qwen"
      || input.requestedModel.modelId !== "qwen3:4b")) {
    throw new Error("Only El Grande local Qwen3 is enabled");
  }
  const response = await fetch(`${controllerOrigin()}/v1/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${TOKEN}` },
    signal: input.signal ?? AbortSignal.timeout(input.timeoutMs),
    body: JSON.stringify({
      task_id: `agentsdr:${randomUUID()}`,
      service: "agentsdr",
      operation: input.operation,
      system_prompt: input.systemPrompt,
      source_text: input.userPrompt,
      output_schema: input.jsonSchema,
      max_output_tokens: Math.min(input.maxOutputTokens, 2048),
      ...(input.paragraphPlan ? { paragraph_plan: input.paragraphPlan } : {}),
    }),
  });
  const payload = await response.json() as { stage?: string; result?: Record<string, unknown>; error?: string };
  if (!response.ok || payload.stage !== "COMPLETE" || !payload.result) {
    throw new Error(payload.error ?? `El Grande Qwen controller failed (${response.status})`);
  }
  return { value: payload.result, provider: "el_grande_qwen", model: "qwen3:4b", request: {}, response: payload, usage: {} };
}
