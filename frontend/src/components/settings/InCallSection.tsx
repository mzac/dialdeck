import { useState } from "react";
import { type PostCallMode, parseMarks, setInCallPrefs, useInCallPrefs } from "../../lib/incallPrefs";
import { useT } from "../../lib/i18n";
import { PhoneCall } from "lucide-react";
import { SettingsCard, Toggle } from "./ui";

/** Settings > In-call tools (this device): hold beep, minute chimes, hang-up guard, post-call sheet. */
export default function InCallSection() {
  const t = useT();
  const p = useInCallPrefs();
  const [marks, setMarks] = useState(p.chimes.join(", "));
  return (
    <SettingsCard title={t("settings.incall.title")} icon={PhoneCall} help={t("settings.incall.help")}>
      <Toggle label={t("settings.incall.holdBeep")} checked={p.holdBeep} onChange={(v) => setInCallPrefs({ holdBeep: v })} />

      <div>
        <label className="label" htmlFor="ict-marks">
          {t("settings.incall.chimes")}
        </label>
        <input
          id="ict-marks"
          className="input"
          dir="ltr"
          inputMode="numeric"
          autoComplete="off"
          placeholder="10, 30"
          aria-describedby="ict-marks-help"
          value={marks}
          onChange={(e) => setMarks(e.target.value)}
          onBlur={() => {
            const list = parseMarks(marks);
            setInCallPrefs({ chimes: list });
            setMarks(list.join(", "));
          }}
        />
        <p id="ict-marks-help" className="mt-1 text-xs text-muted">
          {t("settings.incall.chimesHelp")}
        </p>
      </div>

      <div>
        <Toggle label={t("settings.incall.guard")} help={t("settings.incall.guardHelp")} checked={p.guard} onChange={(v) => setInCallPrefs({ guard: v })} />
        {p.guard && (
          <div className="mt-2">
            <label className="label" htmlFor="ict-guard-min">
              {t("settings.incall.guardMin")}
            </label>
            <input
              id="ict-guard-min"
              className="input w-24"
              type="number"
              dir="ltr"
              min={0}
              max={600}
              value={p.guardMin}
              onChange={(e) => setInCallPrefs({ guardMin: Number(e.target.value) })}
            />
          </div>
        )}
      </div>

      <div>
        <label className="label" htmlFor="ict-post">
          {t("settings.incall.postCall")}
        </label>
        <select id="ict-post" className="input" value={p.postCall} onChange={(e) => setInCallPrefs({ postCall: e.target.value as PostCallMode })}>
          <option value="off">{t("settings.incall.postOff")}</option>
          <option value="long">{t("settings.incall.postLong")}</option>
        </select>
      </div>
    </SettingsCard>
  );
}
