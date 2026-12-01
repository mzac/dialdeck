import { type FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import { useT } from "../lib/i18n";
import type { Tpl } from "./admin/Templates";
import Sheet from "./Sheet";

/**
 * User side of account templates (#194): pick a template, see its server read-only, type only your own username and
 * password. Renders nothing when the admin made no templates. `onAdded` runs after the account exists (reload lines).
 */
export default function TemplatePicker({ onAdded }: { onAdded: () => void }) {
  const t = useT();
  const [tpls, setTpls] = useState<Tpl[]>([]);
  const [open, setOpen] = useState(false);
  const [tid, setTid] = useState("");
  const [f, setF] = useState({ label: "", username: "", auth_username: "", password: "", display_name: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get<Tpl[]>("/api/templates").then(setTpls).catch(() => {});
  }, []);
  if (tpls.length === 0) return null;
  const tpl = tpls.find((x) => String(x.id) === tid);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!tpl) return;
    setBusy(true);
    setError("");
    try {
      await api.post(`/api/profiles/from-template/${tpl.id}`, f);
      setOpen(false);
      setF({ label: "", username: "", auth_username: "", password: "", display_name: "" });
      onAdded();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const set = (k: keyof typeof f, v: string) => setF((p) => ({ ...p, [k]: v }));

  return (
    <>
      <button type="button" className="btn-ghost" onClick={() => setOpen(true)}>
        {t("tpl.pick.open")}
      </button>
      {open && (
        <Sheet label={t("tpl.pick.title")} onClose={() => setOpen(false)} onSubmit={add}>
          <div className="space-y-2 p-4">
            <h2 className="text-lg font-semibold">{t("tpl.pick.title")}</h2>
            <select className="input" aria-label={t("tpl.pick.template")} value={tid} onChange={(e) => { setTid(e.target.value); const x = tpls.find((y) => String(y.id) === e.target.value); if (x && !f.label) set("label", x.name); }}>
              <option value="">{t("tpl.pick.template")}</option>
              {tpls.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.name}
                </option>
              ))}
            </select>
            {tpl && (
              <>
                <input className="input opacity-70" readOnly aria-label={t("tpl.pick.server")} value={`${tpl.server_host}${tpl.server_port ? `:${tpl.server_port}` : ""} (${tpl.transport.toUpperCase()})`} />
                <input className="input" required maxLength={64} aria-label={t("tpl.pick.label")} placeholder={t("tpl.pick.label")} value={f.label} onChange={(e) => set("label", e.target.value)} />
                <input className="input" required maxLength={64} autoCapitalize="none" autoCorrect="off" aria-label={t("tpl.pick.username")} placeholder={t("tpl.pick.username")} value={f.username} onChange={(e) => set("username", e.target.value)} />
                <input className="input" maxLength={64} autoCapitalize="none" autoCorrect="off" aria-label={t("tpl.pick.auth")} placeholder={t("tpl.pick.auth")} value={f.auth_username} onChange={(e) => set("auth_username", e.target.value)} />
                <input className="input" required type="password" autoComplete="new-password" maxLength={128} aria-label={t("tpl.pick.password")} placeholder={t("tpl.pick.password")} value={f.password} onChange={(e) => set("password", e.target.value)} />
                <input className="input" maxLength={64} aria-label={t("tpl.pick.display")} placeholder={t("tpl.pick.display")} value={f.display_name} onChange={(e) => set("display_name", e.target.value)} />
              </>
            )}
            {error && <p className="text-sm text-danger">{error}</p>}
            <button type="submit" className="btn-primary w-full" disabled={busy || !tpl}>
              {t("tpl.pick.add")}
            </button>
          </div>
        </Sheet>
      )}
    </>
  );
}
