import { RefreshCw } from "lucide-react";
import { SubPageHeader } from "../components/settings/ui";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import Avatar from "../components/Avatar";
import Sheet from "../components/Sheet";
import StatusBadge from "../components/StatusBadge";
import { formatLocale, useT } from "../lib/i18n";

type Row = {
  id: number;
  username: string;
  display_name: string;
  lines_total: number;
  lines_registered: number;
  hidden: boolean;
  devices_online: number | null;
  on_call: boolean | null;
  last_seen: string | null;
};
type Board = { users: Row[]; asterisk: boolean };
type Meta = { started_at: string; direction: "in" | "out"; disposition: string | null; duration: number; line: string };

/** Admin live board (#189): registration and on-call state per user. Page "adminboard". Refreshes every 10 s. */
export default function AdminBoard() {
  const t = useT();
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState("");
  const [meta, setMeta] = useState<{ user: Row; rows: Meta[] | null } | null>(null);

  const load = useCallback(() => api.get<Board>("/api/admin/board").then((b) => { setBoard(b); setError(""); }).catch((e) => setError((e as Error).message)), []);
  useEffect(() => {
    void load();
    const id = window.setInterval(() => document.visibilityState === "visible" && void load(), 10_000);
    return () => window.clearInterval(id);
  }, [load]);

  async function openMeta(user: Row) {
    setMeta({ user, rows: null });
    try {
      setMeta({ user, rows: await api.get<Meta[]>(`/api/admin/users/${user.id}/history-meta`) });
    } catch {
      setMeta({ user, rows: [] }); // 404: the user has not allowed it
    }
  }

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-3">
        <SubPageHeader
          title={t("board.title")}
          intro={t("board.intro")}
          action={
            <button type="button" className="btn-ghost min-h-11 min-w-11 p-2" aria-label={t("board.refresh")} onClick={() => void load()}>
              <RefreshCw size={18} aria-hidden="true" />
            </button>
          }
        />
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}
      {board && !board.asterisk && <p className="mb-2 text-sm text-warn">{t("board.noAsterisk")}</p>}
      {board && board.users.length === 0 && <p className="text-sm text-muted">{t("board.empty")}</p>}
      <ul className="space-y-2">
        {board?.users.map((u) => {
          const name = u.display_name || u.username;
          const reg = u.lines_total === 0 ? "offline" : u.lines_registered === u.lines_total ? "registered" : u.lines_registered > 0 ? "ringing" : "failing";
          return (
            <li key={u.id} className="card flex items-center gap-3 p-3">
              <Avatar name={name} />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{name}</div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <StatusBadge status={reg} label={u.lines_total === 0 ? t("board.noLines") : t("board.lines", { registered: u.lines_registered, total: u.lines_total })} />
                  {u.hidden ? (
                    <span className="text-xs text-muted">{t("board.hidden")}</span>
                  ) : (
                    <>
                      <StatusBadge status={u.on_call ? "busy" : "offline"} label={u.on_call ? t("board.onCall") : t("board.idle")} />
                      <span className="text-xs text-muted">{t("board.devices", { n: u.devices_online ?? 0 })}</span>
                    </>
                  )}
                </div>
                <div className="text-xs text-muted">{u.last_seen ? t("board.lastSeen", { when: new Date(u.last_seen).toLocaleString(formatLocale()) }) : u.hidden ? "" : t("board.never")}</div>
              </div>
              <button type="button" className="btn-ghost min-h-9 px-3 text-sm" onClick={() => void openMeta(u)}>
                {t("board.history")}
              </button>
            </li>
          );
        })}
      </ul>
      {meta && (
        <Sheet label={t("board.history")} onClose={() => setMeta(null)}>
          <div className="space-y-2 p-4">
            <h2 className="text-lg font-semibold">
              {t("board.history")}: {meta.user.display_name || meta.user.username}
            </h2>
            <p className="text-xs text-muted">{t("board.history.note")}</p>
            {meta.rows === null ? null : meta.rows.length === 0 ? (
              <p className="text-sm text-muted">{t("board.history.off")}</p>
            ) : (
              <ul className="max-h-[50vh] divide-y divide-border overflow-y-auto text-sm">
                {meta.rows.map((r, i) => (
                  <li key={i} className="py-1.5">
                    <div className="text-xs text-muted">{new Date(r.started_at).toLocaleString(formatLocale())}</div>
                    {t("board.history.row", { direction: t(r.direction === "in" ? "board.dir.in" : "board.dir.out"), line: r.line || "-", secs: r.duration, outcome: r.disposition ?? "" })}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Sheet>
      )}
    </div>
  );
}
