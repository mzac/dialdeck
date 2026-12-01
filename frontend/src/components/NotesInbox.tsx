import { StickyNote, Trash2 } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { formatLocale, useT } from "../lib/i18n";
import { toast } from "../lib/toast";
import Sheet from "./Sheet";

type Note = { id: number; from: string; text: string; created_at: string; read: boolean };
type Inbox = { notes: Note[]; unread: number };

const OPEN_EVENT = "dialdeck:open-messages";
let openRequested = false; // a "note" push click can arrive before this component has mounted

/** Open the Messages inbox (a "note" push notification was clicked). */
export function openMessages() {
  openRequested = true;
  window.dispatchEvent(new Event(OPEN_EVENT));
}

/** Call-me-back notes (#103): a button with an unread badge that opens the inbox. Notes render as plain text. */
export default function NotesInbox() {
  const t = useT();
  const [inbox, setInbox] = useState<Inbox>({ notes: [], unread: 0 });
  const [open, setOpen] = useState(false);
  const load = useCallback(() => api.get<Inbox>("/api/notes").then(setInbox).catch(() => {}), []);
  useEffect(() => {
    void load();
    const id = window.setInterval(load, 60_000);
    return () => window.clearInterval(id);
  }, [load]);
  useEffect(() => {
    const show = () => {
      if (!openRequested) return;
      openRequested = false;
      setOpen(true);
      void load();
    };
    show();
    window.addEventListener(OPEN_EVENT, show);
    return () => window.removeEventListener(OPEN_EVENT, show);
  }, [load]);

  async function readAll() {
    await api.post("/api/notes/read-all").catch(() => {});
    await load();
  }
  async function remove(id: number) {
    await api.del(`/api/notes/${id}`).catch(() => {});
    await load();
  }

  return (
    <>
      <button
        type="button"
        className="btn-ghost relative min-h-11 min-w-11 p-2"
        aria-label={inbox.unread ? `${t("notes.title")}: ${t("notes.badge", { n: inbox.unread })}` : t("notes.title")}
        onClick={() => {
          setOpen(true);
          void load();
        }}
      >
        <StickyNote size={20} aria-hidden="true" />
        {inbox.unread > 0 && (
          <span aria-hidden="true" className="absolute end-0.5 top-0.5 min-w-4 rounded-full bg-accent px-1 text-center text-[10px] font-semibold text-white">
            {inbox.unread}
          </span>
        )}
      </button>
      {open && (
        <Sheet label={t("notes.title")} onClose={() => setOpen(false)}>
          <div className="space-y-3 p-4">
            <div className="flex items-center gap-2">
              <h2 className="flex-1 text-lg font-semibold">{t("notes.title")}</h2>
              {inbox.unread > 0 && (
                <button type="button" className="btn-ghost min-h-9 px-3 text-sm" onClick={() => void readAll()}>
                  {t("notes.markRead")}
                </button>
              )}
            </div>
            {inbox.notes.length === 0 ? (
              <p className="text-sm text-muted">{t("notes.empty")}</p>
            ) : (
              <ul className="max-h-[60vh] divide-y divide-border overflow-y-auto">
                {inbox.notes.map((n) => (
                  <li key={n.id} className="flex items-start gap-2 py-2">
                    <div className="min-w-0 flex-1">
                      <div className={`text-xs ${n.read ? "text-muted" : "font-semibold"}`}>
                        {t("notes.from", { name: n.from })} · {new Date(n.created_at).toLocaleString(formatLocale())}
                      </div>
                      <p className="break-words">{n.text}</p>
                    </div>
                    <button type="button" className="btn-ghost min-h-9 min-w-9 p-2" aria-label={t("notes.delete")} onClick={() => void remove(n.id)}>
                      <Trash2 size={16} aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Sheet>
      )}
    </>
  );
}

/**
 * "Leave a note" sheet for the person you just failed to reach. `extension` is the directory extension of the callee;
 * mount it after an unanswered internal call.
 */
export function LeaveNote({ extension, name, onClose }: { extension: string; name: string; onClose: () => void }) {
  const t = useT();
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/api/notes", { extension, text });
      toast(t("notes.leave.sent"));
      onClose();
    } catch (err) {
      const m = (err as Error).message;
      setError(/day/i.test(m) ? t("notes.leave.limit") : /directory/i.test(m) ? t("notes.leave.gone") : m);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet label={t("notes.leave")} onClose={onClose} onSubmit={send}>
      <div className="space-y-3 p-4">
        <h2 className="text-lg font-semibold">{t("notes.leave.to", { name })}</h2>
        <textarea className="input min-h-24" maxLength={280} required aria-label={t("notes.leave.text")} placeholder={t("notes.leave.text")} value={text} onChange={(e) => setText(e.target.value)} />
        {error && <p className="text-sm text-danger">{error}</p>}
        <button type="submit" className="btn-primary w-full" disabled={busy || !text.trim()}>
          {t("notes.leave.send")}
        </button>
      </div>
    </Sheet>
  );
}
