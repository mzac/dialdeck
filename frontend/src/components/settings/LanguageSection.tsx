import { useState } from "react";
import { formatDate, formatTime, weekdays } from "../../lib/format";
import { getFormatPrefs, getLanguagePref, LANGUAGES, saveLocalePrefs, useT } from "../../lib/i18n";

/** Settings > Language and formats: UI language, 12/24-hour clock and first day of the week (saved on the server). */
export default function LanguageSection() {
  const t = useT();
  const [err, setErr] = useState("");
  const { hourCycle, weekStart } = getFormatPrefs();
  const save = (patch: Parameters<typeof saveLocalePrefs>[0]) => {
    setErr("");
    saveLocalePrefs(patch).catch(() => setErr(t("settings.language.saveFailed")));
  };
  const now = new Date();
  return (
    <section className="card space-y-3 p-4" aria-labelledby="lang-title">
      <h2 id="lang-title" className="font-medium">
        {t("settings.language.title")}
      </h2>
      <div>
        <label className="label" htmlFor="lang-select">
          {t("settings.language.language")}
        </label>
        <select id="lang-select" className="input" value={getLanguagePref()} onChange={(e) => save({ language: e.target.value })}>
          <option value="">{t("settings.language.auto")}</option>
          {LANGUAGES.map((l) => (
            <option key={l.code} value={l.code} lang={l.code}>
              {l.name}
            </option>
          ))}
        </select>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="label" htmlFor="hour-cycle">
            {t("settings.language.hourCycle")}
          </label>
          <select id="hour-cycle" className="input" value={hourCycle} onChange={(e) => save({ hourCycle: e.target.value as "" | "h12" | "h23" })}>
            <option value="">{t("settings.language.hourAuto")}</option>
            <option value="h12">{t("settings.language.h12")}</option>
            <option value="h23">{t("settings.language.h23")}</option>
          </select>
        </div>
        <div>
          <label className="label" htmlFor="week-start">
            {t("settings.language.weekStart")}
          </label>
          <select id="week-start" className="input" value={weekStart} onChange={(e) => save({ weekStart: Number(e.target.value) })}>
            <option value={-1}>{t("settings.language.weekAuto")}</option>
            {[...weekdays("long")].sort((a, b) => a.day - b.day).map((d) => (
              <option key={d.day} value={d.day}>
                {d.label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p className="text-xs text-muted" data-testid="lang-preview">
        {t("settings.language.preview", { date: formatDate(now, "long"), time: formatTime(now) })}
      </p>
      {err && <p className="text-sm text-danger">{err}</p>}
    </section>
  );
}
