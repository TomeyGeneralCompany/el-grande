"use client";

import type { AiCampaignDetail } from "@/lib/calls/aiCampaigns/api";

export function VoiceCompareTab(_props: { campaign: AiCampaignDetail }) {
  return (
    <section className="rounded-xl border border-stroke-soft-200 p-5">
      <h2 className="text-label-md text-text-strong-950">Hosted voice AI is disabled</h2>
      <p className="mt-2 max-w-2xl text-paragraph-sm text-text-sub-600">
        Local Qwen handles text tasks. Calls require a human operator; automated voice generation is unavailable.
      </p>
    </section>
  );
}
