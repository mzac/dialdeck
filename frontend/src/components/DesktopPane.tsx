import { PhoneIncoming, PhoneMissed, PhoneOutgoing } from "lucide-react";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { api } from "../api";
import { useDialer } from "../lib/dialer";
import { displayName, matcher } from "../lib/contacts";
import { useT } from "../lib/i18n";
import { type Contact, useContacts } from "../lib/contactsStore";
import { useApp } from "../store";
import Avatar from "./Avatar";
import ContactDetail from "./ContactDetail";
import { initials } from "./FavoritesStrip";

type Row = { id: number; direction: "in" | "out"; remote_number: string; remote_name: string; started_at: number; disposition: string | null };

const time = (ts: number) => {
  const d = new Date(ts);
  return new Date().toDateString() === d.toDateString()
    ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
    : d.toLocaleDateString([], { month: "short", day: "numeric" });
};

const WIDE = "(min-width: 900px)";
function useWide(): boolean {
  return useSyncExternalStore(
    (cb) => {
      const mq = window.matchMedia(WIDE);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    () => window.matchMedia(WIDE).matches,
    () => false,
  );
}

type Picked = { id: number; source?: string };
const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });

/** Tablet pane (>= 900 px): searchable contact list. Picking one opens its detail in the next column. */
function ContactsPane({ selected, onSelect }: { selected: Picked | null; onSelect: (c: Contact, source?: string) => void }) {
  const isSel = (c: Contact, source?: string) => selected?.id === c.id && selected.source === source;
  const t = useT();
  const { contacts, load } = useContacts();
  const [q, setQ] = useState("");
  useEffect(() => {
    void load();
  }, [load]);
  const sources = useContacts((st) => st.sourceContacts);
  const list = useMemo(() => {
    const m = matcher(q);
    const mine = contacts.filter(m).map((c) => ({ c, source: undefined as string | undefined }));
    const other = sources.flatMap((s) => s.contacts.filter(m).map((c) => ({ c, source: s.id })));
    return [...mine, ...other].sort((a, b) => collator.compare(a.c.name, b.c.name)).slice(0, 200);
  }, [contacts, sources, q]);
  return (
    <section className="flex min-h-0 flex-col" aria-label={t("desktop.contacts")}>
      <h2 className="mb-2 text-sm font-medium text-muted">{t("desktop.contacts")}</h2>
      <input type="search" className="input mb-2" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("desktop.contacts.search")} aria-label={t("desktop.contacts.search")} />
      {list.length === 0 ? (
        <p className="text-sm text-muted">{t("desktop.contacts.empty")}</p>
      ) : (
        <ul className="card min-h-0 flex-1 divide-y divide-border overflow-y-auto">
          {list.map(({ c, source }) => (
            <li key={`${source ?? ""}:${c.id}`}>
              <button
                type="button"
                aria-current={isSel(c, source) || undefined}
                className={`row-h flex w-full items-center gap-3 px-3 py-2 text-start hover:bg-surface-2 ${isSel(c, source) ? "bg-surface-2" : ""}`}
                onClick={() => onSelect(c, source)}
              >
                <Avatar name={c.name} size={32} />
                <span className="min-w-0 flex-1 truncate text-sm font-medium">{c.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Right-hand pane of the desktop phone page: favorites and the latest calls. Click one to put its number in the dialer. */
export default function DesktopPane() {
  const favorites = useApp((s) => s.favorites);
  const setNumber = useDialer((s) => s.setNumber);
  const setPage = useApp((s) => s.setPage);
  const t = useT();
  const [rows, setRows] = useState<Row[]>([]);
  const wide = useWide();
  const [picked, setPicked] = useState<Picked | null>(null);
  const opened = useContacts((st) =>
    picked === null ? undefined : picked.source ? st.sourceContacts.find((s) => s.id === picked.source)?.contacts.find((c) => c.id === picked.id) : st.contacts.find((c) => c.id === picked.id),
  );

  useEffect(() => {
    let alive = true;
    const load = () =>
      document.visibilityState === "visible" &&
      api
        .get<Row[]>("/api/history?limit=15")
        .then((r) => alive && setRows(r))
        .catch(() => {});
    void load();
    const t = window.setInterval(load, 30000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  return (
    <aside
      className="hidden min-h-0 flex-1 space-y-6 overflow-y-auto py-4 md:block min-[900px]:grid min-[900px]:grid-cols-2 min-[900px]:overflow-hidden min-[900px]:gap-6 min-[900px]:space-y-0"
      aria-label={t("desktop.aria")}
    >
      {wide && <ContactsPane selected={picked} onSelect={(c, source) => setPicked({ id: c.id, source })} />}
      {wide && opened ? (
        <div className="min-h-0 overflow-y-auto">
          <ContactDetail key={`${picked?.source ?? ""}:${opened.id}`} contact={opened} onBack={() => setPicked(null)} />
        </div>
      ) : (
        <div className="min-h-0 space-y-6 overflow-y-auto">
      <section>
        <h2 className="mb-2 text-sm font-medium text-muted">{t("desktop.favorites")}</h2>
        {favorites.length === 0 ? (
          <p className="text-sm text-muted">{t("desktop.favorites.empty")}</p>
        ) : (
          <ul className="card divide-y divide-border overflow-hidden">
            {favorites.map((f) => (
              <li key={f.id}>
                <button type="button" className="flex w-full items-center gap-3 row-h px-3 py-2 text-start hover:bg-surface-2" onClick={() => setNumber(f.number)}>
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent/15 text-xs font-semibold text-accent">{initials(f.name)}</span>
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{f.name}</span>
                  <span className="shrink-0 text-xs text-muted">{f.number}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-medium text-muted">{t("desktop.recent")}</h2>
          <button type="button" className="text-xs text-muted hover:text-text" onClick={() => setPage("recents")}>
            {t("desktop.seeAll")}
          </button>
        </div>
        {rows.length === 0 ? (
          <p className="text-sm text-muted">{t("desktop.recent.empty")}</p>
        ) : (
          <ul className="card divide-y divide-border overflow-hidden">
            {rows.map((r) => {
              const missed = r.disposition === "missed";
              const Icon = missed ? PhoneMissed : r.direction === "in" ? PhoneIncoming : PhoneOutgoing;
              const who = displayName(r.remote_number, r.remote_name) || r.remote_number || t("desktop.unknown");
              return (
                <li key={r.id}>
                  <button
                    type="button"
                    disabled={!r.remote_number}
                    className="flex w-full items-center gap-3 row-h px-3 py-2 text-start hover:bg-surface-2"
                    onClick={() => setNumber(r.remote_number)}
                  >
                    <Icon size={16} className={`shrink-0 ${missed ? "text-danger" : "text-muted"}`} />
                    <span className={`min-w-0 flex-1 truncate text-sm ${missed ? "text-danger" : ""}`}>{who}</span>
                    <span className="shrink-0 text-xs text-muted">{time(r.started_at)}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>
        </div>
      )}
    </aside>
  );
}
