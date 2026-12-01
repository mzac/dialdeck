import { type FormEvent, useState } from "react";
import { api } from "../../api";
import { configureLock, LOCK_AFTER_MINUTES, type LockAfter, lockNow, useAppLock } from "../../lib/appLock";
import { useT } from "../../lib/i18n";
import { loadMode, useModeStore } from "../../lib/modes";

/** Settings > App lock (#195): the PIN, the idle time, and a "lock now" button. Per device; never synced. */
export default function AppLockSection() {
  const t = useT();
  const cfg = useAppLock((s) => s.cfg);
  const hasPin = useModeStore((s) => s.server?.applock_set ?? false);
  const [editing, setEditing] = useState(false);
  const [pin, setPin] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await api.put("/api/me/applock", { pin, admin_password: password });
      await loadMode();
      setEditing(false);
      setMsg({ ok: true, text: t("modes.applock.saved") });
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message || t("modes.applock.failed") });
    } finally {
      setBusy(false);
      setPin("");
      setPassword("");
    }
  }

  async function remove() {
    const pw = window.prompt(t("modes.applock.password")); // a one-off confirmation; the value is only sent to the server
    if (pw === null) return;
    try {
      await api.post("/api/me/applock/remove", { admin_password: pw });
      configureLock({ on: false });
      await loadMode();
      setMsg({ ok: true, text: t("modes.applock.removed") });
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message || t("modes.applock.failed") });
    }
  }

  return (
    <section className="card space-y-3 p-4" aria-labelledby="applock-title">
      <h2 id="applock-title" className="font-medium">
        {t("modes.applock.title")}
      </h2>
      <p className="text-sm text-muted">{t("modes.applock.privacy")}</p>

      <label className="flex min-h-11 items-center gap-3 text-sm">
        <input type="checkbox" checked={cfg.on} disabled={!hasPin} onChange={(e) => configureLock({ on: e.target.checked })} />
        <span>{t("modes.applock.enable")}</span>
      </label>
      {!hasPin && <p className="text-xs text-muted">{t("modes.applock.noPin")}</p>}

      {cfg.on && (
        <div>
          <label className="label" htmlFor="applock-after">
            {t("modes.applock.after")}
          </label>
          <select id="applock-after" className="input" value={cfg.after} onChange={(e) => configureLock({ after: Number(e.target.value) as LockAfter })}>
            {LOCK_AFTER_MINUTES.map((n) => (
              <option key={n} value={n}>
                {t("modes.applock.minutes", { n })}
              </option>
            ))}
          </select>
        </div>
      )}

      {editing ? (
        <form onSubmit={(e) => void save(e)} className="space-y-3">
          <div>
            <label className="label" htmlFor="applock-pin">
              {t("modes.applock.pin")}
            </label>
            <input id="applock-pin" className="input" type="password" inputMode="numeric" pattern="[0-9]{4,8}" minLength={4} maxLength={8} autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value.replace(/[^0-9]/g, ""))} required />
            <p className="mt-1 text-xs text-muted">{t("modes.applock.pinHint")}</p>
          </div>
          <div>
            <label className="label" htmlFor="applock-pw">
              {t("modes.applock.password")}
            </label>
            <input id="applock-pw" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          <div className="flex gap-2">
            <button type="submit" className="btn-primary min-h-11 flex-1" disabled={busy || pin.length < 4}>
              {t("modes.applock.save")}
            </button>
            <button type="button" className="btn-ghost min-h-11 flex-1" onClick={() => setEditing(false)}>
              {t("modes.applock.cancel")}
            </button>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-ghost min-h-11" onClick={() => setEditing(true)}>
            {hasPin ? t("modes.applock.changePin") : t("modes.applock.setPin")}
          </button>
          {hasPin && (
            <button type="button" className="btn-ghost min-h-11" onClick={() => void remove()}>
              {t("modes.applock.remove")}
            </button>
          )}
          {cfg.on && (
            <button type="button" className="btn-primary min-h-11" onClick={() => lockNow()}>
              {t("modes.applock.lockNow")}
            </button>
          )}
        </div>
      )}
      {msg && (
        <p role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-danger"}`}>
          {msg.text}
        </p>
      )}
    </section>
  );
}
