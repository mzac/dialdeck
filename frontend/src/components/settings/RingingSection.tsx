import { BellRing } from "lucide-react";
import { type ReactNode } from "react";
import { type MessageKey, useT } from "../../lib/i18n";
import { RING_MODES, type RingMode, setRingStyle, useRingStyle } from "../../lib/ringStyle";
import { SettingsCard, Toggle } from "./ui";

const MODE_KEY: Record<RingMode, MessageKey> = {
  ring: "ringing.modeRing",
  vibrate: "ringing.modeVibrate",
  silent: "ringing.modeSilent",
  flash: "ringing.modeFlash",
};

function RingToggle({ label, help, on, onChange }: { label: string; help: string; on: boolean; onChange: (v: boolean) => void }): ReactNode {
  return <Toggle label={label} help={help} checked={on} onChange={onChange} asSwitch />;
}

/** Settings > Ringing on this device (ring style, per browser: localStorage). Mounted by the integrator. */
export default function RingingSection() {
  const t = useT();
  const s = useRingStyle();
  return (
    <SettingsCard title={t("ringing.title")} icon={BellRing} help={t("ringing.intro")}>
      <div>
        <label className="label" htmlFor="ring-mode">
          {t("ringing.mode")}
        </label>
        <select id="ring-mode" className="input" value={s.ringMode} onChange={(e) => setRingStyle({ ringMode: e.target.value as RingMode })}>
          {RING_MODES.map((m) => (
            <option key={m} value={m}>
              {t(MODE_KEY[m])}
            </option>
          ))}
        </select>
        {s.ringMode === "flash" && <p className="mt-1 text-xs text-muted">{t("ringing.flashHelp")}</p>}
      </div>
      <RingToggle label={t("ringing.escalate")} help={t("ringing.escalateHelp")} on={s.escalate} onChange={(v) => setRingStyle({ escalate: v })} />
      <RingToggle label={t("ringing.slide")} help={t("ringing.slideHelp")} on={s.slideToAnswer} onChange={(v) => setRingStyle({ slideToAnswer: v })} />
      <RingToggle label={t("ringing.speak")} help={t("ringing.speakHelp")} on={s.speakCaller} onChange={(v) => setRingStyle({ speakCaller: v })} />
      <RingToggle label={t("ringing.ringHere")} help={t("ringing.ringHereHelp")} on={s.ringHere} onChange={(v) => setRingStyle({ ringHere: v })} />
      {s.ringHere && (
        <>
          <RingToggle label={t("ringing.schedule")} help={t("ringing.scheduleHelp")} on={s.schedule} onChange={(v) => setRingStyle({ schedule: v })} />
          {s.schedule && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="label" htmlFor="ring-from">
                  {t("ringing.from")}
                </label>
                <input id="ring-from" type="time" dir="ltr" className="input" value={s.from} onChange={(e) => e.target.value && setRingStyle({ from: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor="ring-to">
                  {t("ringing.to")}
                </label>
                <input id="ring-to" type="time" dir="ltr" className="input" value={s.to} onChange={(e) => e.target.value && setRingStyle({ to: e.target.value })} />
              </div>
            </div>
          )}
        </>
      )}
    </SettingsCard>
  );
}
