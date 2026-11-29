import { completeStructuredWithQwen } from "@/lib/ai/server/structuredCompletion";
import { getPrompt } from "@/lib/observability/langfuse";
import type { QualificationDebugTrace } from "./types";

export async function resolveParentDomain(domain: string): Promise<string | null> {
  return (await resolveParentDomainWithDebug(domain)).parentDomain;
}

export async function resolveParentDomainWithDebug(domain: string): Promise<{ parentDomain: string | null; debug: NonNullable<QualificationDebugTrace["parentLookup"]> }> {
  const startedAt = new Date().toISOString();
  const systemPrompt = await getPrompt("qualification/parent-domain-system");
  const request: NonNullable<QualificationDebugTrace["parentLookup"]>["request"] = {
    provider: "el_grande_qwen",
    endpoint: process.env.EL_GRANDE_CONTROLLER_URL ?? "http://127.0.0.1:8766",
    model: "qwen3:4b",
    instructions: systemPrompt.text,
    input: domain,
    maxOutputTokens: 256,
    tool: "report_parent_domain",
    tools: [],
  };
  try {
    const result = await completeStructuredWithQwen({
      timeoutMs: 120_000,
      systemPrompt: systemPrompt.text + "\nReturn only a registrable parent domain if the source facts establish one; otherwise return null. Do not use web search or invent ownership.",
      userPrompt: domain,
      maxOutputTokens: 256,
      jsonSchema: { type: "object", additionalProperties: false, required: ["parentDomain"], properties: { parentDomain: { type: ["string", "null"] } } },
      schemaName: "report_parent_domain",
      trace: { name: "qualification-parent-domain", prompts: [systemPrompt], metadata: { domain } },
    });
    const raw = result.text;
    const parsed = JSON.parse(raw) as { parentDomain?: string | null };
    const parentDomain = parsed.parentDomain && /^[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(parsed.parentDomain) ? parsed.parentDomain.toLowerCase() : null;
    return { parentDomain, debug: { request, response: { outputText: raw, output: result.response, usage: result.usage, parsedParentDomain: parentDomain, webSearchUsed: false }, startedAt, finishedAt: new Date().toISOString() } };
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    console.error("[parentLookup] El Grande local Qwen request failed:", message);
    throw new Error(`Local Qwen parent lookup failed: ${message}`, { cause: error });
  }
}
