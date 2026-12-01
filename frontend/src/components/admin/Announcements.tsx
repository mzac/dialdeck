import { Megaphone, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../../api";
import { formatLocale, useT } from "../../lib/i18n";

type Ann = { id: number; text: string; level: "info" | "warn"; starts_at: string | null; ends_at: string | null };

const iso = (local: string) => (local ? new Date(local).toISOString() : null);

/** Admin: post and remove announcements (#193). Everything is plain text. */
export default function Announcements() {
  const t = useT();
  const [items, setItems] = useState<Ann[]>([]);
  const [text, setText] = useState("");
  const [level, setLevel] = useState<"info" | "warn">("info");
  const [starts, setStarts] = useState("");
  const [ends, setEnds] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => api.get<Ann[]>("/api/admin/announcements").then(setItems).catch((e) => setError((e as Error).message)), []);
  useEffect(() => {
    void load();
  }, [load]);

  async function post(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.post("/api/admin/announcements", { text, level, starts_at: iso(starts), ends_at: iso(ends) });
      setText("");
      setStarts("");
      setEnds("");
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  async function remove(id: number) {
    await api.del(`/api/admin/announcements/${id}`).catch((err) => setError((err as Error).message));
    await load();
  }

  return (
    <section className="card space-y-3 p-4" aria-label={t("ann.title")}>
      <h2 className="flex items-center gap-2 font-medium">
        <Megaphone size={18} aria-hidden="true" /> {t("ann.title")}
      </h2>
      <p className="text-sm text-muted">{t("ann.intro")}</p>
      {items.length === 0 ? (
        <p className="text-sm text-muted">{t("ann.none")}</p>
      ) : (
        <ul className="divide-y divide-border">
          {items.map((a) => (
            <li key={a.id} className="flex items-center gap-3 py-2">
              <div className="min-w-0 flex-1">
                <div className="break-words">{a.text}</div>
                <div className="text-xs text-muted">
                  {t(a.level === "warn" ? "ann.level.warn" : "ann.level.info")} ·{" "}
                  {a.starts_at || a.ends_at
                    ? t("ann.window", { from: a.starts_at ? new Date(a.starts_at).toLocaleString(formatLocale()) : "…", to: a.ends_at ? new Date(a.ends_at).toLocaleString(formatLocale()) : "…" })
                    : t("ann.always")}
                </div>
              </div>
              <button type="button" className="btn-ghost min-h-9 min-w-9 p-2" aria-label={`${t("ann.delete")}: ${a.text}`} onClick={() => void remove(a.id)}>
                <Trash2 size={16} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={post} className="space-y-2">
        <textarea className="input min-h-16" maxLength={200} required aria-label={t("ann.text")} placeholder={t("ann.text")} value={text} onChange={(e) => setText(e.target.value)} />
        <select className="input" aria-label={t("ann.level")} value={level} onChange={(e) => setLevel(e.target.value as "info" | "warn")}>
          <option value="info">{t("ann.level.info")}</option>
          <option value="warn">{t("ann.level.warn")}</option>
        </select>
        <label className="block text-xs text-muted">
          {t("ann.starts")}
          <input type="datetime-local" className="input mt-1" value={starts} onChange={(e) => setStarts(e.target.value)} />
        </label>
        <label className="block text-xs text-muted">
          {t("ann.ends")}
          <input type="datetime-local" className="input mt-1" value={ends} onChange={(e) => setEnds(e.target.value)} />
        </label>
        {error && <p className="text-sm text-danger">{error}</p>}
        <button type="submit" className="btn-primary" disabled={!text.trim()}>
          {t("ann.post")}
        </button>
      </form>
    </section>
  );
}
