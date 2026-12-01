import { Ban, ShieldOff, X } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import type { Contact } from "../lib/contactsStore";
import { type BlockedNumber, type QuietWindow, type ScreeningPrefs } from "../lib/screening";
import { type MessageKey, useT } from "../lib/i18n";
import Ltr from "../components/Ltr";

const DAYS: MessageKey[] = [
  "settings.screen.day.mon",
  "settings.screen.day.tue",
  "settings.screen.day.wed",
  "settings.screen.day.thu",
  "settings.screen.day.fri",
  "settings.screen.day.sat",
  "settings.screen.day.sun",
];
const ANON: { id: ScreeningPrefs["anonymous"]; label: MessageKey; hint: MessageKey }[] = [
  { id: "allow", label: "settings.screen.anon.allow", hint: "settings.screen.anon.allowHint" },
  { id: "silence", label: "settings.screen.anon.silence", hint: "settings.screen.anon.silenceHint" },
  { id: "reject", label: "settings.screen.anon.reject", hint: "settings.screen.anon.rejectHint" },
];

const localZone = () => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  } catch {
    return "";
  }
};

/** Call screening, enforced by the server for every device. Rendered inside Settings. */
export default function Screening() {
  const t = useT();
  const [blocked, setBlocked] = useState<BlockedNumber[]>([]);
  const [prefs, setPrefs] = useState<ScreeningPrefs | null>(null);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [num, setNum] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    api
      .get<{ blocked: BlockedNumber[]; prefs: ScreeningPrefs }>("/api/screening")
      .then((r) => {
        setBlocked(r.blocked);
        setPrefs(r.prefs.timezone ? r.prefs : { ...r.prefs, timezone: localZone() });
      })
      .catch((e) => setMsg({ ok: false, text: (e as Error).message }));
    api.get<Contact[]>("/api/contacts").then(setContacts).catch(() => {});
  }, []);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!num.trim()) return;
    try {
      const b = await api.post<BlockedNumber>("/api/screening/blocked", { number: num });
      setBlocked((l) => (l.some((x) => x.id === b.id) ? l : [...l, b]));
      setNum("");
      setMsg(null);
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  }

  async function remove(b: BlockedNumber) {
    try {
      await api.del(`/api/screening/blocked/${b.id}`);
      setBlocked((l) => l.filter((x) => x.id !== b.id));
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  }

  function edit(p: Partial<ScreeningPrefs>) {
    setPrefs((cur) => (cur ? { ...cur, ...p } : cur));
    setDirty(true);
    setMsg(null);
  }

  async function save() {
    if (!prefs) return;
    try {
      setPrefs(await api.put<ScreeningPrefs>("/api/screening/prefs", prefs));
      setDirty(false);
      setMsg({ ok: true, text: t("settings.screen.saved") });
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  }

  if (!prefs) return <p className="p-4 text-sm text-muted">{msg ? msg.text : t("settings.loading")}</p>;
  const setWindow = (i: number, w: Partial<QuietWindow>) =>
    edit({ quiet: prefs.quiet.map((x, j) => (j === i ? { ...x, ...w } : x)) });

  return (
    <div className="space-y-5 p-4" aria-label={t("settings.row.screening")}>
      <p className="text-sm text-muted">
        {t("settings.screen.intro")}
      </p>

      <div>
        <div className="mb-1 flex items-center gap-2 font-medium">
          <Ban size={16} className="text-muted" aria-hidden="true" /> {t("settings.screen.blocked")}
        </div>
        <form onSubmit={add} className="flex gap-2">
          <input
            className="input"
            inputMode="tel"
            aria-label={t("settings.screen.numberAria")}
            placeholder={t("settings.screen.numberPh")}
            value={num}
            onChange={(e) => setNum(e.target.value)}
          />
          <button className="btn-primary shrink-0 whitespace-nowrap" aria-label={t("settings.screen.blockAria")} type="submit">
            {t("settings.screen.block")}
          </button>
        </form>
        {blocked.length === 0 ? (
          <p className="mt-2 text-sm text-muted">{t("settings.screen.none")}</p>
        ) : (
          <ul className="mt-2 divide-y divide-border rounded-xl border border-border">
            {blocked.map((b) => (
              <li key={b.id} className="flex items-center gap-2 px-3 py-2">
                <span className="flex-1 truncate">
                  <Ltr>{b.number}</Ltr>
                  {b.label && <span className="text-sm text-muted"> · {b.label}</span>}
                </span>
                <button className="btn-ghost min-h-9 px-2" aria-label={t("settings.screen.unblockAria", { number: b.number })} onClick={() => remove(b)}>
                  <ShieldOff size={16} aria-hidden="true" /> {t("settings.screen.unblock")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <fieldset>
        <legend className="mb-1 font-medium">{t("settings.screen.anon")}</legend>
        <div className="space-y-1">
          {ANON.map((a) => (
            <label key={a.id} className="flex min-h-11 items-center gap-3 rounded-xl px-2 active:bg-surface-2">
              <input type="radio" name="anon" checked={prefs.anonymous === a.id} onChange={() => edit({ anonymous: a.id })} />
              <span>
                {t(a.label)} <span className="text-sm text-muted">· {t(a.hint)}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <div>
        <label className="flex min-h-11 items-center gap-3 font-medium">
          <input type="checkbox" checked={prefs.quiet_enabled} onChange={(e) => edit({ quiet_enabled: e.target.checked })} />
          {t("settings.screen.quiet")}
        </label>
        {prefs.quiet_enabled && (
          <div className="space-y-3">
            <p className="text-sm text-muted">{t("settings.screen.quietHelp")}</p>
            {prefs.quiet.map((w, i) => (
              <div key={i} className="space-y-2 rounded-xl border border-border p-3">
                <div className="flex flex-wrap gap-1" role="group" aria-label={t("settings.screen.daysAria", { n: i + 1 })}>
                  {DAYS.map((d, n) => (
                    <button
                      key={d}
                      type="button"
                      aria-pressed={w.days.includes(n)}
                      aria-label={t("settings.screen.dayAria", { day: t(d), n: i + 1 })}
                      onClick={() => setWindow(i, { days: w.days.includes(n) ? w.days.filter((x) => x !== n) : [...w.days, n].sort() })}
                      className={`min-h-9 rounded-lg px-2 text-sm ${w.days.includes(n) ? "bg-accent text-accent-fg" : "bg-surface-2"}`}
                    >
                      {t(d)}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-2">
                  <input type="time" className="input" aria-label={t("settings.screen.startAria", { n: i + 1 })} value={w.start} onChange={(e) => setWindow(i, { start: e.target.value })} />
                  <span className="text-muted">{t("settings.screen.to")}</span>
                  <input type="time" className="input" aria-label={t("settings.screen.endAria", { n: i + 1 })} value={w.end} onChange={(e) => setWindow(i, { end: e.target.value })} />
                  <button type="button" className="btn-ghost min-h-9 px-2" aria-label={t("settings.screen.removeAria", { n: i + 1 })} onClick={() => edit({ quiet: prefs.quiet.filter((_, j) => j !== i) })}>
                    <X size={16} aria-hidden="true" />
                  </button>
                </div>
              </div>
            ))}
            {prefs.quiet.length < 7 && (
              <button type="button" className="btn-ghost w-full" onClick={() => edit({ quiet: [...prefs.quiet, { days: [0, 1, 2, 3, 4, 5, 6], start: "22:00", end: "07:00" }] })}>
                {t("settings.screen.add")}
              </button>
            )}
            <div>
              <label className="label" htmlFor="screen-tz">
                {t("settings.screen.tz")}
              </label>
              <input id="screen-tz" dir="ltr" className="input text-start" value={prefs.timezone} placeholder={localZone() || "Europe/Berlin"} onChange={(e) => edit({ timezone: e.target.value.trim() })} />
            </div>
            <label className="flex min-h-11 items-center gap-3">
              <input type="checkbox" checked={prefs.bypass_favorites} onChange={(e) => edit({ bypass_favorites: e.target.checked })} />
              {t("settings.screen.favorites")}
            </label>
            {contacts.length > 0 && (
              <div>
                <div className="label">{t("settings.screen.alsoRing")}</div>
                <div className="max-h-48 overflow-y-auto rounded-xl border border-border">
                  {contacts.map((c) => (
                    <label key={c.id} className="flex min-h-11 items-center gap-3 px-3">
                      <input
                        type="checkbox"
                        aria-label={t("settings.screen.bypassAria", { name: c.name })}
                        checked={prefs.bypass_contacts.includes(c.id)}
                        onChange={(e) => edit({ bypass_contacts: e.target.checked ? [...prefs.bypass_contacts, c.id] : prefs.bypass_contacts.filter((x) => x !== c.id) })}
                      />
                      {c.name}
                    </label>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <button className="btn-primary w-full" aria-label={t("settings.screen.saveAria")} disabled={!dirty} onClick={save}>
        {t("shell.common.save")}
      </button>
      {msg && (
        <p role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-danger"}`}>
          {msg.text}
        </p>
      )}
    </div>
  );
}
