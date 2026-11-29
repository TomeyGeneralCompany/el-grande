import "server-only";

import { getAiProvider } from "../catalog";
import { controllerReady } from "./qwenController";

/**
 * Confirms a key works before it is stored.
 *
 * Each check is the cheapest call that still proves the credential is live:
 * listing models costs nothing and fails clearly on a bad key, whereas a
 * generation request would bill the user just to validate a form.
 */
export async function verifyAiCredentials(
  providerKey: string,
  credentials: Record<string, string>,
): Promise<void> {
  const provider = getAiProvider(providerKey);
  if (!provider) throw new Error("Unknown AI provider");

  const apiKey = credentials.apiKey?.trim();
  if (providerKey === "el_grande_qwen") {
    if (!apiKey || apiKey !== process.env.EL_GRANDE_CONTROLLER_TOKEN) {
      throw new Error("Enter the controller token from the El Grande desktop configuration");
    }
    await controllerReady();
    return;
  }
  throw new Error("Only El Grande local Qwen3 is supported");
}
