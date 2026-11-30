import { type FormEvent, useEffect, useState } from "react";
import { api } from "../../api";
import { type MessageKey, useT } from "../../lib/i18n";
import type { Mode } from "../../lib/modes";

type Out = { mode: Mode; locked: boolean; expires_at: string | null };

/** `datetime-local` value (local time, no zone) from an ISO string, and back to ISO (UTC) for the API. */
const toLocalInput = (iso: string | null) => {
  const d = iso ? new Date(iso) : new Date(Date.now() + 24 * 3600 * 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};

/**
 * Admin: the mode of one user (Users page). Kiosk and guest accounts are read-only on the server; a guest needs an
 * expiry. Mount it per user: `<UserModeEditor userId={u.id} username={u.username} isAdmin={u.role === "admin"} />`.
 */
export default function UserModeEditor({ userId, username, isAdmin }: { userId: number; username: string; isAdmin: boolean }) {
  const t = useT();
  const [mode, setMode] = useState<Mode>("normal");
  const [expires, setExpires] = useState(toLocalInput(null));
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    api
      .get<Out>(`/api/admin/users/${userId}/mode`)
      .then((r) => {
        setMode(r.mode);
        if (r.expires_at) setExpires(toLocalInput(r.expires_at));
      })
      .catch(() => {});
  }, [userId]);

  async function save(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    try {
      await api.put(`/api/admin/users/${userId}/mode`, { mode, expires_at: mode === "guest" ? new Date(expires).toISOString() : null });
      setMsg({ ok: true, text: t("modes.admin.saved") });
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message || t("modes.admin.failed") });
    }
  }

  const LABEL: Record<Mode, MessageKey> = { normal: "modes.admin.normal", simple: "modes.admin.simple", kiosk: "modes.admin.kiosk", guest: "modes.admin.guest" };
  const modes: Mode[] = isAdmin ? ["normal", "simple"] : ["normal", "simple", "kiosk", "guest"];
  return (
    <form onSubmit={(e) => void save(e)} className="space-y-3 rounded-xl bg-surface-2 p-3" aria-label={`${t("modes.admin.title")}: ${username}`}>
      <div>
        <label className="label" htmlFor={`mode-${userId}`}>
          {t("modes.admin.title")}
        </label>
        <select id={`mode-${userId}`} className="input" value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
          {modes.map((m) => (
            <option key={m} value={m}>
              {t(LABEL[m])}
            </option>
          ))}
        </select>
      </div>
      {mode === "guest" && (
        <div>
          <label className="label" htmlFor={`mode-exp-${userId}`}>
            {t("modes.admin.expires")}
          </label>
          <input id={`mode-exp-${userId}`} className="input" type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} required />
        </div>
      )}
      <p className="text-xs text-muted">{t("modes.admin.hint")}</p>
      <button type="submit" className="btn-primary min-h-11">
        {t("modes.admin.save")}
      </button>
      {msg && (
        <p role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-danger"}`}>
          {msg.text}
        </p>
      )}
    </form>
  );
}
