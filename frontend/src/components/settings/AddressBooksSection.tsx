import { BookUser, RefreshCw, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { type CarddavAccount, carddavApi } from "../../lib/carddavApi";

function ago(ms: number | null): string {
  if (!ms) return "never synced";
  const m = Math.round((Date.now() - ms) / 60000);
  if (m < 1) return "synced just now";
  if (m < 60) return `synced ${m} min ago`;
  const h = Math.round(m / 60);
  return h < 48 ? `synced ${h} h ago` : `synced ${Math.round(h / 24)} days ago`;
}

/** "Contact sync": read-only CardDAV address books (Nextcloud, Radicale, iCloud...). */
export default function AddressBooksSection() {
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
    if (!window.confirm(`Remove address book "${a.label}"? Its contacts disappear from this app only.`)) return;
    try {
      await carddavApi.remove(a.id);
      setAccounts((l) => (l ?? []).filter((x) => x.id !== a.id));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!accounts) return <p className="p-4 text-sm text-muted">{error || "Loading…"}</p>;
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  return (
    <div className="space-y-3 p-4">
      <div className="flex items-center gap-2">
        <BookUser size={16} className="text-muted" />
        <h2 className="font-semibold">Contact sync</h2>
        {enabled && accounts.length < 3 && (
          <button className="btn-ghost ms-auto min-h-9 px-2" aria-label="Add address book" onClick={() => setAdding(!adding)}>
            Add
          </button>
        )}
      </div>
      <p className="text-sm text-muted">
        Read-only copies of a CardDAV address book. Your edits stay in DialDeck and never go back to the server. Use an app
        password, not your main one.
      </p>
      {!enabled && <p className="text-sm text-muted">Address-book sync is turned off by your admin.</p>}
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {adding && (
        <form onSubmit={add} className="space-y-2 rounded-xl border border-border p-3">
          <input className="input" aria-label="Address book name" placeholder="Name (e.g. Nextcloud)" required maxLength={64} value={f.label} onChange={set("label")} />
          <input className="input" aria-label="Address book URL" placeholder="https://cloud.example.com/remote.php/dav/" required type="url" inputMode="url" autoCapitalize="none" value={f.url} onChange={set("url")} />
          <input className="input" aria-label="Address book username" placeholder="Username" autoComplete="off" autoCapitalize="none" value={f.username} onChange={set("username")} />
          <input className="input" aria-label="Address book app password" placeholder="App password" type="password" autoComplete="new-password" value={f.password} onChange={set("password")} />
          <button className="btn-primary w-full" type="submit" disabled={busy === "add"}>
            {busy === "add" ? "Adding…" : "Add and sync"}
          </button>
        </form>
      )}
      {accounts.length === 0 && !adding && <p className="text-sm text-muted">No address books yet.</p>}
      <ul className="divide-y divide-border rounded-xl border border-border empty:hidden">
        {accounts.map((a) => (
          <li key={a.id} className="flex items-center gap-2 px-3 py-2">
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">{a.label}</div>
              <div className="truncate text-sm text-muted">
                {a.card_count} contacts · {ago(a.last_sync_at)}
              </div>
              {a.last_error && (
                <div role="status" className="text-sm text-danger" aria-label={`Sync error for ${a.label}`}>
                  {a.last_error}
                </div>
              )}
            </div>
            <button className="btn-ghost min-h-9 px-2" aria-label={`Sync address book ${a.label}`} disabled={busy === a.id || !enabled} onClick={() => sync(a)}>
              <RefreshCw size={16} className={busy === a.id ? "animate-spin" : ""} /> Sync now
            </button>
            <button className="btn-ghost min-h-9 px-2" aria-label={`Remove address book ${a.label}`} onClick={() => remove(a)}>
              <Trash2 size={16} />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
