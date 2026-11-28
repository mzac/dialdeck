import { useState } from "react";
import { type PostCallMode, parseMarks, setInCallPrefs, useInCallPrefs } from "../../lib/incallPrefs";
import { useT } from "../../lib/i18n";

/** Settings > In-call tools (this device): hold beep, minute chimes, hang-up guard, post-call sheet. */
export default function InCallSection() {
  const t = useT();
  const p = useInCallPrefs();
  const [marks, setMarks] = useState(p.chimes.join(", "));
  return (
    <section className="card space-y-4 p-4" aria-labelledby="ict-title">
      <div>
        <h2 id="ict-title" className="font-medium">
          {t("settings.incall.title")}
        </h2>
        <p className="mt-1 text-xs text-muted">{t("settings.incall.help")}</p>
      </div>

      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" checked={p.holdBeep} onChange={(e) => setInCallPrefs({ holdBeep: e.target.checked })} />
        {t("settings.incall.holdBeep")}
      </label>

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
        <label className="flex items-center gap-3 text-sm">
          <input type="checkbox" checked={p.guard} onChange={(e) => setInCallPrefs({ guard: e.target.checked })} />
          {t("settings.incall.guard")}
        </label>
        <p className="mt-1 text-xs text-muted">{t("settings.incall.guardHelp")}</p>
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
    </section>
  );
}
