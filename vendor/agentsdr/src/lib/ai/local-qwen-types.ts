export type LocalQwenModelSelection = {
  provider: "el_grande_qwen";
  modelId: "qwen3:4b";
};

export type LocalQwenSettings = {
  connectionId: null;
  providers: ["el_grande_qwen"];
  modelsByProvider: { el_grande_qwen: ["qwen3:4b"] };
  defaultModel: LocalQwenModelSelection;
  transcriptionModel: null;
  byokOnlyConfirmed: true;
};
