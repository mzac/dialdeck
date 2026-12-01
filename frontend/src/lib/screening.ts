import { api } from "../api";
import { toast } from "./toast";
import { t } from "./i18n";

export type BlockedNumber = { id: number; number: string; label: string; created_at: number };
export type QuietWindow = { days: number[]; start: string; end: string }; // days: 0 = Monday .. 6 = Sunday
export type ScreeningPrefs = {
  anonymous: "allow" | "silence" | "reject";
  quiet_enabled: boolean;
  quiet: QuietWindow[];
  timezone: string;
  bypass_favorites: boolean;
  bypass_contacts: number[];
};

/**
 * Integration hook for "Block number" in the Recents row menu and ContactDetail:
 * `blockNumber(call.remote_number, call.remote_name)`. Resolves true when the number is now blocked.
 */
export async function blockNumber(number: string, label = ""): Promise<boolean> {
  try {
    const row = await api.post<BlockedNumber>("/api/screening/blocked", { number, label: label.slice(0, 64) });
    toast(t("shell.screen.blocked", { number }), {
      tone: "success",
      action: {
        label: t("shell.undo"),
        run: () => {
          api.del(`/api/screening/blocked/${row.id}`).catch((e) => toast((e as Error).message || t("shell.screen.unblockFailed"), { tone: "error" }));
        },
      },
    });
    return true;
  } catch (e) {
    toast((e as Error).message || t("shell.screen.blockFailed"), { tone: "error" });
    return false;
  }
}
