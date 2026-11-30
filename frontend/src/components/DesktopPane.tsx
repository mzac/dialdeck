import { PhoneIncoming, PhoneMissed, PhoneOutgoing } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useDialer } from "../lib/dialer";
import { displayName } from "../lib/contacts";
import { useT } from "../lib/i18n";
import { useApp } from "../store";
import { initials } from "./FavoritesStrip";

type Row = { id: number; direction: "in" | "out"; remote_number: string; remote_name: string; started_at: number; disposition: string | null };

const time = (ts: number) => {
  const d = new Date(ts);
  return new Date().toDateString() === d.toDateString()
    ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
    : d.toLocaleDateString([], { month: "short", day: "numeric" });
};

/** Right-hand pane of the desktop phone page: favorites and the latest calls. Click one to put its number in the dialer. */
export default function DesktopPane() {
  const favorites = useApp((s) => s.favorites);
  const setNumber = useDialer((s) => s.setNumber);
  const setPage = useApp((s) => s.setPage);
  const t = useT();
  const [rows, setRows] = useState<Row[]>([]);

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
      className="hidden min-h-0 flex-1 space-y-6 overflow-y-auto py-4 md:block min-[900px]:grid min-[900px]:grid-cols-2 min-[900px]:content-start min-[900px]:gap-6 min-[900px]:space-y-0"
      aria-label={t("desktop.aria")}
    >
      <section>
        <h2 className="mb-2 text-sm font-medium text-muted">{t("desktop.favorites")}</h2>
        {favorites.length === 0 ? (
          <p className="text-sm text-muted">{t("desktop.favorites.empty")}</p>
        ) : (
          <ul className="card divide-y divide-border overflow-hidden">
            {favorites.map((f) => (
              <li key={f.id}>
                <button type="button" className="flex w-full items-center gap-3 row-h px-3 py-2 text-left hover:bg-surface-2" onClick={() => setNumber(f.number)}>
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
                    className="flex w-full items-center gap-3 row-h px-3 py-2 text-left hover:bg-surface-2"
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
    </aside>
  );
}
