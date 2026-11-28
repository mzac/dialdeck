import { useState } from "react";
import { getRingMap, setRingMap } from "../../lib/alertInfo";
import { useT } from "../../lib/i18n";
import { MAX_SECONDS_CHOICES, saveIntercomSettings, useIntercomSettings } from "../../lib/intercom";
import { useRingtones } from "../../lib/ringtones";

/** Settings > Intercom and auto-answer, plus the distinctive-ring tone mapping. Mount in the integrator's settings page. */
export default function IntercomSection() {
  const t = useT();
  const s = useIntercomSettings();
  const rt = useRingtones();
  const [ring, setRing] = useState(getRingMap());
  const [text, setText] = useState(s.numbers.join("\n"));
  const changeRing = (k: "internal" | "external", v: string) => {
    const next = { ...ring, [k]: v };
    setRing(next);
    setRingMap(next);
  };
  const tones = [...rt.builtins.map((b) => ({ id: b.id, label: b.label })), ...rt.customs.map((c) => ({ id: `custom:${c.id}`, label: c.label }))];
  return (
    <section className="card space-y-4 p-4" aria-labelledby="ic-title">
      <div>
        <h2 id="ic-title" className="font-medium">
          {t("intercom.settings.title")}
        </h2>
        <p className="mt-1 text-xs text-muted">{t("intercom.settings.help")}</p>
      </div>
      <div>
        <label className="label" htmlFor="ic-who">
          {t("intercom.settings.who")}
        </label>
        <select id="ic-who" className="input" value={s.mode} onChange={(e) => saveIntercomSettings({ mode: e.target.value as typeof s.mode })}>
          <option value="nobody">{t("intercom.settings.nobody")}</option>
          <option value="listed">{t("intercom.settings.listed")}</option>
          <option value="all">{t("intercom.settings.all")}</option>
        </select>
      </div>
      {s.mode === "listed" && (
        <div className="space-y-2">
          <label className="label" htmlFor="ic-numbers">
            {t("intercom.settings.numbers")}
          </label>
          <textarea
            id="ic-numbers"
            dir="ltr"
            className="input"
            rows={3}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onBlur={() =>
              saveIntercomSettings({
                numbers: text
                  .split(/[\n,]/)
                  .map((x) => x.trim().slice(0, 32))
                  .filter(Boolean)
                  .slice(0, 50),
              })
            }
          />
          <label className="flex min-h-11 items-center justify-between gap-3">
            <span>{t("intercom.settings.contacts")}</span>
            <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={s.contacts} onChange={(e) => saveIntercomSettings({ contacts: e.target.checked })} />
          </label>
        </div>
      )}
      {s.mode !== "nobody" && <p className="text-xs text-muted">{t("intercom.settings.spoof")}</p>}
      <label className="flex min-h-11 items-center justify-between gap-3">
        <span>{t("intercom.settings.chime")}</span>
        <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={s.chime} onChange={(e) => saveIntercomSettings({ chime: e.target.checked })} />
      </label>
      <label className="flex min-h-11 items-center justify-between gap-3">
        <span>
          {t("intercom.settings.muted")}
          <span className="block text-xs text-muted">{t("intercom.settings.mutedHelp")}</span>
        </span>
        <input type="checkbox" className="h-5 w-5 shrink-0 accent-[var(--accent)]" checked={s.muted} onChange={(e) => saveIntercomSettings({ muted: e.target.checked })} />
      </label>
      <div>
        <label className="label" htmlFor="ic-max">
          {t("intercom.settings.max")}
        </label>
        <select id="ic-max" className="input" value={s.maxSeconds} onChange={(e) => saveIntercomSettings({ maxSeconds: Number(e.target.value) })}>
          {MAX_SECONDS_CHOICES.map((n) => (
            <option key={n} value={n}>
              {n >= 60 ? t("intercom.settings.minutes", { count: n / 60 }) : t("intercom.settings.seconds", { count: n })}
            </option>
          ))}
        </select>
      </div>
      <div className="space-y-3 border-t border-border pt-3">
        <h3 className="text-sm font-medium">{t("intercom.settings.ringTitle")}</h3>
        {(["internal", "external"] as const).map((k) => (
          <div key={k}>
            <label className="label" htmlFor={`ic-ring-${k}`}>
              {t(k === "internal" ? "intercom.settings.ringInternal" : "intercom.settings.ringExternal")}
            </label>
            <select id={`ic-ring-${k}`} className="input" value={ring[k]} onChange={(e) => changeRing(k, e.target.value)}>
              <option value="">{t("intercom.settings.ringDefault")}</option>
              {tones.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.label}
                </option>
              ))}
            </select>
          </div>
        ))}
      </div>
    </section>
  );
}
