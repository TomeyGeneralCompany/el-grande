import { SettingsPage } from "@/components/settings/SettingsPage";

export const metadata = { title: "AI provider" };
export const dynamic = "force-dynamic";

export default function AiSettingsPage() {
  const configured = (process.env.EL_GRANDE_CONTROLLER_TOKEN?.length ?? 0) >= 32;
  return (
    <SettingsPage title="AI provider" description="AgentSDR sends text tasks to El Grande's local, stage-gated Qwen3 controller.">
      <section className="flex flex-col gap-3 pt-4">
        <h3 className="text-label-md text-text-strong-950">El Grande local Qwen3</h3>
        <p className="max-w-2xl text-paragraph-sm text-text-sub-600">
          Model: qwen3:4b. Requests are read and written through controller-owned stages and local checkpoints. No hosted model key is used.
        </p>
        <p role="status" className="text-paragraph-sm text-text-sub-600">
          {configured ? "Controller token is configured for this application." : "Controller token is not configured. Set EL_GRANDE_CONTROLLER_TOKEN in the AgentSDR runtime."}
        </p>
      </section>
    </SettingsPage>
  );
}
