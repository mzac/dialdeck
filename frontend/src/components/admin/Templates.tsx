import { LayoutTemplate, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../../api";
import { useT } from "../../lib/i18n";

export type Tpl = {
  id: number;
  name: string;
  server_host: string;
  server_port: number | null;
  transport: "udp" | "tcp";
  domain: string;
  codecs: string[];
  expiry: number;
  voicemail_number: string;
  video: boolean;
};

const blank = { name: "", server_host: "", server_port: "", transport: "udp" as "udp" | "tcp", domain: "", expiry: "3600", voicemail_number: "", video: false };

/** Admin: account templates (#194). A template holds server settings only, never a username or password. */
export default function Templates() {
  const t = useT();
  const [items, setItems] = useState<Tpl[]>([]);
  const [editing, setEditing] = useState<number | null>(null);
  const [f, setF] = useState(blank);
  const [error, setError] = useState("");

  const load = useCallback(() => api.get<Tpl[]>("/api/admin/templates").then(setItems).catch((e) => setError((e as Error).message)), []);
  useEffect(() => {
    void load();
  }, [load]);

  function edit(x: Tpl) {
    setEditing(x.id);
    setF({ name: x.name, server_host: x.server_host, server_port: x.server_port ? String(x.server_port) : "", transport: x.transport, domain: x.domain, expiry: String(x.expiry), voicemail_number: x.voicemail_number, video: x.video });
  }
  function reset() {
    setEditing(null);
    setF(blank);
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    setError("");
    const body = { ...f, server_port: f.server_port ? Number(f.server_port) : null, expiry: Number(f.expiry) || 3600 };
    try {
      if (editing) await api.put(`/api/admin/templates/${editing}`, body);
      else await api.post("/api/admin/templates", body);
      reset();
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  async function remove(id: number) {
    await api.del(`/api/admin/templates/${id}`).catch((err) => setError((err as Error).message));
    if (editing === id) reset();
    await load();
  }
  const set = <K extends keyof typeof blank>(k: K, v: (typeof blank)[K]) => setF((p) => ({ ...p, [k]: v }));

  return (
    <section className="card mt-6 space-y-3 p-4" aria-label={t("tpl.title")}>
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <LayoutTemplate size={18} aria-hidden="true" /> {t("tpl.title")}
      </h2>
      <p className="text-sm text-muted">{t("tpl.intro")}</p>
      {items.length === 0 ? (
        <p className="text-sm text-muted">{t("tpl.none")}</p>
      ) : (
        <ul className="divide-y divide-border">
          {items.map((x) => (
            <li key={x.id} className="flex items-center gap-2 py-2">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{x.name}</div>
                <div className="truncate text-xs text-muted">
                  {x.server_host}
                  {x.server_port ? `:${x.server_port}` : ""} · {x.transport.toUpperCase()}
                </div>
              </div>
              <button type="button" className="btn-ghost min-h-9 px-3 text-sm" onClick={() => edit(x)}>
                {t("tpl.edit")}
              </button>
              <button type="button" className="btn-ghost min-h-9 min-w-9 p-2" aria-label={`${t("tpl.delete")}: ${x.name}`} onClick={() => void remove(x.id)}>
                <Trash2 size={16} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={save} className="space-y-2">
        <input className="input" required maxLength={64} aria-label={t("tpl.name")} placeholder={t("tpl.name")} value={f.name} onChange={(e) => set("name", e.target.value)} />
        <input className="input" required maxLength={253} aria-label={t("tpl.host")} placeholder={t("tpl.host")} value={f.server_host} onChange={(e) => set("server_host", e.target.value)} />
        <div className="flex gap-2">
          <input className="input min-w-0 flex-1" inputMode="numeric" aria-label={t("tpl.port")} placeholder={t("tpl.port")} value={f.server_port} onChange={(e) => set("server_port", e.target.value.replace(/\D/g, ""))} />
          <select className="input w-24" aria-label={t("tpl.transport")} value={f.transport} onChange={(e) => set("transport", e.target.value as "udp" | "tcp")}>
            <option value="udp">UDP</option>
            <option value="tcp">TCP</option>
          </select>
        </div>
        <input className="input" maxLength={253} aria-label={t("tpl.domain")} placeholder={t("tpl.domain")} value={f.domain} onChange={(e) => set("domain", e.target.value)} />
        <input className="input" inputMode="numeric" aria-label={t("tpl.expiry")} placeholder={t("tpl.expiry")} value={f.expiry} onChange={(e) => set("expiry", e.target.value.replace(/\D/g, ""))} />
        <input className="input" maxLength={20} aria-label={t("tpl.voicemail")} placeholder={t("tpl.voicemail")} value={f.voicemail_number} onChange={(e) => set("voicemail_number", e.target.value)} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="size-5" checked={f.video} onChange={(e) => set("video", e.target.checked)} /> {t("tpl.video")}
        </label>
        {error && <p className="text-sm text-danger">{error}</p>}
        <div className="flex gap-2">
          <button type="submit" className="btn-primary">
            {editing ? t("tpl.update") : t("tpl.save")}
          </button>
          {editing && (
            <button type="button" className="btn-ghost" onClick={reset}>
              {t("tpl.cancel")}
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
