import { EyeOff } from "lucide-react";
import { useT } from "../lib/i18n";
import { linePrivacyMode, usePrivacy } from "../lib/privacy";

/**
 * "Hide my number for this call": applies to the next call only. Renders nothing unless the line has caller-ID privacy
 * set up (Account > Hide my number). Integrator: mount next to the line chip in Phone.
 */
export default function PrivacyToggle({ profileId }: { profileId: number }) {
  const t = useT();
  const on = usePrivacy((s) => s.on);
  if (linePrivacyMode(profileId) === "none") return null;
  return (
    <button
      type="button"
      aria-label={t("intercom.privacy.label")}
      aria-pressed={on}
      title={on ? t("intercom.privacy.on") : t("intercom.privacy.label")}
      onClick={() => usePrivacy.getState().toggle()}
      className={`inline-flex h-10 w-10 items-center justify-center rounded-full ${on ? "bg-accent text-white" : "bg-surface-2 text-muted"}`}
    >
      <EyeOff size={18} aria-hidden="true" />
    </button>
  );
}
