import type { AiProviderDefinition } from "../types";

export const EL_GRANDE_QWEN_PROVIDER: AiProviderDefinition = {
  key: "el_grande_qwen",
  name: "El Grande local Qwen",
  description: "Local Qwen3 inference controlled by El Grande's stage-gated task controller.",
  websiteUrl: "https://github.com/TomeyGeneralCompany/el-grande",
  iconText: "QW",
  iconBackground: "#7c3aed",
  auth: { fields: [{ key: "apiKey", label: "El Grande controller token", inputType: "password", required: true }] },
  models: [{ key: "qwen3:4b", name: "Qwen3 4B", description: "Local CPU or GPU model through Ollama.",
    modelId: "qwen3:4b", useCases: ["content"], creditsPerRun: 0, maxOutputTokens: 2048 }],
};
