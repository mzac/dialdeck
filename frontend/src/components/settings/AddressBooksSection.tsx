import { BookUser, RefreshCw, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { type CarddavAccount, carddavApi } from "../../lib/carddavApi";
import { useContacts } from "../../lib/contactsStore";
import { t, useT } from "../../lib/i18n";
import { SaveStatus, SettingsCard, SettingsCardSkeleton } from "./ui";

function ago(ms: number | null): string {
  if (!ms) return t("directory.books.never");
  const m = Math.round((Date.now() - ms) / 60000);
  if (m < 1) return t("directory.books.justNow");
  if (m < 60) return t("directory.books.minAgo", { n: m });
  const h = Math.round(m / 60);
  return h < 48 ? t("directory.books.hAgo", { n: h }) : t("directory.books.dAgo", { n: Math.round(h / 24) });
}

/** "Contact sync": read-only CardDAV address books (Nextcloud, Radicale, iCloud...). */
export default function AddressBooksSection() {
  const t = useT();
  const [accounts, setAccounts] = useState<CarddavAccount[] | null>(null);
  const [enabled, setEnabled] = useState(true);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<number | "add" | null>(null);
  const [error, setError] = useState("");
  const [f, setF] = useState({ label: "", url: "", username: "", password: "" });

  const load = useCallback(async () => {
    try {
      const r = await carddavApi.list();
      setAccounts(r.accounts);
      setEnabled(r.enabled);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const replace = (a: CarddavAccount) => setAccounts((l) => (l ?? []).map((x) => (x.id === a.id ? a : x)));

  async function sync(a: CarddavAccount) {
    setBusy(a.id);
    setError("");
    try {
      replace(await carddavApi.sync(a.id));
      void useContacts.getState().loadSources();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy("add");
    setError("");
    try {
      const a = await carddavApi.create(f);
      setAccounts((l) => [...(l ?? []), a]);
      setAdding(false);
      setF({ label: "", url: "", username: "", password: "" });
      await sync(a);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function remove(a: CarddavAccount) {
    if (!window.confirm(t("directory.books.confirmRemove", { label: a.label }))) return;
    try {
      await carddavApi.remove(a.id);
      setAccounts((l) => (l ?? []).filter((x) => x.id !== a.id));
      void useContacts.getState().loadSources();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!accounts)
    return error ? (
      <SettingsCard title={t("directory.books.title")} icon={BookUser}>
        <SaveStatus msg={{ ok: false, text: error }} />
      </SettingsCard>
    ) : (
      <SettingsCardSkeleton rows={2} title={t("directory.books.title")} />
    );
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  return (
    <SettingsCard
      title={t("directory.books.title")}
      icon={BookUser}
      help={t("directory.books.intro")}
      action={
        enabled && accounts.length < 3 ? (
          <button className="btn-ghost min-h-9 px-2" aria-label={t("directory.books.addAria")} onClick={() => setAdding(!adding)}>
            {t("directory.books.add")}
          </button>
        ) : undefined
      }
    >
      {!enabled && <p className="text-sm text-muted">{t("directory.books.off")}</p>}
      <SaveStatus msg={error ? { ok: false, text: error } : null} />
      {adding && (
        <form onSubmit={add} className="space-y-2 rounded-xl border border-border p-3">
          <input className="input" aria-label={t("directory.books.nameAria")} placeholder={t("directory.books.namePh")} required maxLength={64} value={f.label} onChange={set("label")} />
          <input className="input" aria-label={t("directory.books.urlAria")} placeholder="https://cloud.example.com/remote.php/dav/" required type="url" inputMode="url" autoCapitalize="none" value={f.url} onChange={set("url")} />
          <input className="input" aria-label={t("directory.books.userAria")} placeholder={t("directory.books.userPh")} autoComplete="off" autoCapitalize="none" value={f.username} onChange={set("username")} />
          <input className="input" aria-label={t("directory.books.passAria")} placeholder={t("directory.books.passPh")} type="password" autoComplete="new-password" value={f.password} onChange={set("password")} />
          <button className="btn-primary w-full" type="submit" disabled={busy === "add"}>
            {busy === "add" ? t("directory.books.adding") : t("directory.books.addSync")}
          </button>
        </form>
      )}
      {accounts.length === 0 && !adding && <p className="text-sm text-muted">{t("directory.books.none")}</p>}
      <ul className="divide-y divide-border rounded-xl border border-border empty:hidden">
        {accounts.map((a) => (
          <li key={a.id} className="flex items-center gap-2 px-3 py-2">
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">{a.label}</div>
              <div className="truncate text-sm text-muted">
                {t("directory.books.count", { n: a.card_count })} · {ago(a.last_sync_at)}
              </div>
              {a.last_error && (
                <div role="status" className="text-sm text-danger" aria-label={t("directory.books.errorAria", { label: a.label })}>
                  {a.last_error}
                </div>
              )}
            </div>
            <button className="btn-ghost min-h-9 px-2" aria-label={t("directory.books.syncAria", { label: a.label })} disabled={busy === a.id || !enabled} onClick={() => sync(a)}>
              <RefreshCw size={16} className={busy === a.id ? "animate-spin" : ""} /> {t("directory.books.syncNow")}
            </button>
            <button className="btn-ghost min-h-9 px-2" aria-label={t("directory.books.removeAria", { label: a.label })} onClick={() => remove(a)}>
              <Trash2 size={16} />
            </button>
          </li>
        ))}
      </ul>
    </SettingsCard>
  );
}
