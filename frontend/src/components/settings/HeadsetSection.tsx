import { useEffect } from "react";
import { forgetHeadset, hidSupported, pairHeadset, useHeadset, watchHeadset } from "../../lib/webhid";
import { useT } from "../../lib/i18n";
import { Headphones } from "lucide-react";
import { SaveStatus, SettingsCard } from "./ui";

/** Settings > Headset (WebHID, Chromium only: renders nothing elsewhere). Mount in the integrator's settings page. */
export default function HeadsetSection() {
  const t = useT();
  const h = useHeadset();
  useEffect(() => {
    watchHeadset();
  }, []);
  if (!hidSupported()) return null;
  return (
    <SettingsCard title={t("diag.headset.title")} icon={Headphones} help={t("diag.headset.help")}>
      <p className="text-sm" data-testid="headset-status">
        {h.connected && h.info ? t("diag.headset.connected", { name: h.info.name }) : h.remembered ? t("diag.headset.remembered") : t("diag.headset.none")}
      </p>
      {h.connected && h.info && h.info.vendor !== "Generic" && <p className="text-xs text-muted">{t("diag.headset.vendor", { vendor: h.info.vendor })}</p>}
      {h.error === "no-telephony" ? (
        <p className="text-sm text-warn">{t("diag.headset.noTelephony")}</p>
      ) : (
        <SaveStatus msg={h.error ? { ok: false, text: t("diag.headset.error", { error: h.error }) } : null} />
      )}
      <div className="flex gap-3">
        <button className="btn-ghost flex-1" onClick={() => void pairHeadset()}>
          {t("diag.headset.pair")}
        </button>
        {(h.connected || h.remembered) && (
          <button className="btn-ghost flex-1" onClick={() => void forgetHeadset()}>
            {t("diag.headset.forget")}
          </button>
        )}
      </div>
    </SettingsCard>
  );
}
