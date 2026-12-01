import { useState } from "react";
import { useT } from "../../lib/i18n";
import { setDeviceKiosk, setSelfMode, useModeStore } from "../../lib/modes";
import { Smartphone } from "lucide-react";
import { SaveStatus, SettingsCard, Toggle } from "./ui";

/** Settings > Simple mode and kiosk (#177, #199). Simple mode follows the account; the kiosk flag is this device only. */
export default function ModeSection() {
  const t = useT();
  const server = useModeStore((s) => s.server);
  const [error, setError] = useState("");
  const simple = server?.mode === "simple";
  const adminSet = !!server?.locked;
  // leaving needs a PIN (or the password): without a PIN an SSO / proxy-header user could not leave, so require one first
  const hasPin = !!server?.applock_set;

  async function toggle(on: boolean) {
    setError("");
    try {
      await setSelfMode(on ? "simple" : "normal");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <SettingsCard title={t("modes.title")} icon={Smartphone}>
      <Toggle
        label={t("modes.simple.label")}
        help={adminSet ? t("modes.simple.adminSet") : t("modes.simple.hint")}
        checked={simple}
        disabled={adminSet || (!simple && !hasPin)}
        onChange={(v) => void toggle(v)}
      />
      <div className="border-t border-border pt-3">
        <div className="text-sm font-medium">{t("modes.kiosk.label")}</div>
        <p className="mb-2 text-xs text-muted">{t("modes.kiosk.hint")}</p>
        <button type="button" className="btn-ghost min-h-11" disabled={!hasPin} onClick={() => setDeviceKiosk(true)}>
          {t("modes.kiosk.start")}
        </button>
      </div>
      {!hasPin && <p className="text-xs text-muted">{t("modes.applock.noPin")}</p>}
      <SaveStatus msg={error ? { ok: false, text: error } : null} />
    </SettingsCard>
  );
}
