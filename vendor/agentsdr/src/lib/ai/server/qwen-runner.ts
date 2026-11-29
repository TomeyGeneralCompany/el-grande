import "server-only";
import { PermanentRunError } from "@/lib/grid/runners/types";
import type { AiRunner } from "./types";
import { FILL_ROW_PROMPTS, fillRowSystemPrompt } from "./types";
import { resolveTemplates } from "@/lib/prompts/templates.server";
import { completeWithElGrandeQwen } from "./qwenController";

/** Legacy export name retained for persisted AI-column runner records; the implementation is local Qwen only. */
export const runElGrandeQwen: AiRunner = async ({ config, model, prompt, schema, examples, timeoutMs, signal, trace }) => {
  try {
    if (model.key !== "qwen3:4b" && model.modelId !== "qwen3:4b") {
      throw new Error("Only El Grande local Qwen3 is enabled");
    }
    const { templates, prompts } = await resolveTemplates(FILL_ROW_PROMPTS);
    const system = fillRowSystemPrompt(templates, Boolean(schema), examples);
    const activeSchema = schema ?? { type: "object", properties: {
      response: { type: "string", minLength: 1, maxLength: 12000 },
    }, required: ["response"], additionalProperties: false };
    const result = await completeWithElGrandeQwen({
      operation: "grid_ai_column",
      systemPrompt: system,
      userPrompt: prompt,
      jsonSchema: activeSchema,
      maxOutputTokens: Math.min(config.maxTokens ?? model.maxOutputTokens ?? 2048, 2048),
      timeoutMs,
      signal,
    });
    const value = schema ? result.value : (result.value as { response: string }).response;
    return { value, usage: {}, raw: result.response, request: {
      model: "qwen3:4b", prompts: [...prompts, ...(trace?.prompts ?? [])],
    } };
  } catch (cause) {
    throw new PermanentRunError(cause instanceof Error ? cause.message : "El Grande Qwen controller failed", {
      provider: "el_grande_qwen", request: { operation: "grid_ai_column", model: model.key },
    });
  }
};
