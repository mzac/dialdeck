import { useState } from "react";
import { useT } from "../../lib/i18n";
import { setDeviceKiosk, setSelfMode, useModeStore } from "../../lib/modes";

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
    <section className="card space-y-4 p-4" aria-labelledby="modes-title">
      <h2 id="modes-title" className="font-medium">
        {t("modes.title")}
      </h2>
      <div>
        <label className="flex min-h-11 items-center gap-3 text-sm">
          <input type="checkbox" checked={simple} disabled={adminSet || (!simple && !hasPin)} onChange={(e) => void toggle(e.target.checked)} />
          <span>{t("modes.simple.label")}</span>
        </label>
        <p className="text-xs text-muted">{adminSet ? t("modes.simple.adminSet") : t("modes.simple.hint")}</p>
      </div>
      <div className="border-t border-border pt-3">
        <div className="text-sm font-medium">{t("modes.kiosk.label")}</div>
        <p className="mb-2 text-xs text-muted">{t("modes.kiosk.hint")}</p>
        <button type="button" className="btn-ghost min-h-11" disabled={!hasPin} onClick={() => setDeviceKiosk(true)}>
          {t("modes.kiosk.start")}
        </button>
      </div>
      {!hasPin && <p className="text-xs text-muted">{t("modes.applock.noPin")}</p>}
      {error && <p className="text-sm text-danger">{error}</p>}
    </section>
  );
}
