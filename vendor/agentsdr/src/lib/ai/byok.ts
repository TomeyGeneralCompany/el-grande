import "server-only";
import type { LocalQwenSettings } from "./local-qwen-types";

const localQwen: LocalQwenSettings = {
  connectionId: null,
  providers: ["el_grande_qwen"],
  modelsByProvider: { el_grande_qwen: ["qwen3:4b"] },
  defaultModel: { provider: "el_grande_qwen", modelId: "qwen3:4b" },
  transcriptionModel: null,
  byokOnlyConfirmed: true,
};

export async function getByokSettings(): Promise<LocalQwenSettings> {
  return localQwen;
}

export async function saveByokSettings(input: LocalQwenSettings): Promise<LocalQwenSettings> {
  void input;
  return localQwen;
}
