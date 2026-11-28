import { LineDot } from "../lib/lineColor";
import { CheckCheck, ChevronDown, ChevronUp, Copy, MoreVertical, Pencil, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Plus, BarChart3, Info, ShieldOff, Trash2, UserPlus } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Favorite } from "../api";
import FavoriteSheet from "../components/FavoriteSheet";
import { FavoriteStar, initials, useUndoableFavoriteRemove } from "../components/FavoritesStrip";
import SwipeRow from "../components/SwipeRow";
import { displayName, matchContact } from "../lib/contacts";
import { openRingCheck } from "../components/RingCheck";
import { blockNumber } from "../lib/screening";
import { openAddContact } from "../lib/contactsStore";
import { toast, undoable } from "../lib/toast";
import { phone, usePhone } from "../phone/engine";
import { stripPostDial } from "../phone/dtmf";
import { useApp } from "../store";
import StatsCard from "../components/StatsCard";
import { useT } from "../lib/i18n";

function when(ts: number) {
  const d = new Date(ts);
  return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** Section header: Today, Yesterday, weekday within the last week, then a locale date. */
export function dayLabel(ts: number, now = new Date()): string {
  const days = Math.round((startOfDay(now) - startOfDay(new Date(ts))) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return new Intl.DateTimeFormat(undefined, { weekday: "long" }).format(ts);
  return new Intl.DateTimeFormat(undefined, { weekday: "short", year: "numeric", month: "short", day: "numeric" }).format(ts);
}

function dur(s: number) {
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

export default function Recents() {
  const [tab, setTab] = useState<"recents" | "favorites">("recents");
  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-4 grid grid-cols-2 rounded-xl bg-surface-2 p-1 text-sm font-medium">
        {(["recents", "favorites"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)} className={`rounded-lg py-2 capitalize ${tab === t ? "bg-surface shadow-sm" : "text-muted"}`}>
            {t}
          </button>
        ))}
      </div>
      {tab === "recents" ? <RecentList /> : <Favorites />}
    </div>
  );
}

function Favorites() {
  const { addFavorite, updateFavorite, moveFavorite } = useApp();
  const all = useApp((s) => s.favorites);
  const { hidden, remove } = useUndoableFavoriteRemove();
  const favorites = all.filter((f) => !hidden.includes(f.id));
  const reg = usePhone((s) => s.reg);
  const [name, setName] = useState("");
  const [number, setNumber] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Favorite | null>(null);

  return (
    <>
      {favorites.length === 0 && <p className="py-8 text-center text-muted">No favorites yet. Add one below, or tap ☆ on a recent call or a typed number.</p>}
      {favorites.length > 0 && (
        <ul className="card mb-4 divide-y divide-border overflow-hidden">
          {favorites.map((f, i) => (
            <li key={f.id}>
              <div className="flex items-center gap-2 px-3 py-2">
                <div className="flex flex-col">
                  <button aria-label={`Move ${f.name} up`} disabled={i === 0} onClick={() => void moveFavorite(f.id, -1)} className="p-0.5 text-muted disabled:opacity-30">
                    <ChevronUp size={16} />
                  </button>
                  <button aria-label={`Move ${f.name} down`} disabled={i === favorites.length - 1} onClick={() => void moveFavorite(f.id, 1)} className="p-0.5 text-muted disabled:opacity-30">
                    <ChevronDown size={16} />
                  </button>
                </div>
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-accent/15 text-sm font-semibold text-accent">{initials(f.name)}</span>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{f.name}</div>
                  <div className="truncate text-xs text-muted">{f.number}</div>
                </div>
                <button aria-label={`Call ${f.name}`} disabled={reg !== "registered"} onClick={() => void phone.dialConfirm(f.number)} className="p-2 text-ok disabled:opacity-40">
                  <Phone size={20} />
                </button>
                <button aria-label={`Edit ${f.name}`} onClick={() => setEditing(f)} className="p-2 text-muted">
                  <Pencil size={18} />
                </button>
                <button aria-label={`Remove ${f.name}`} onClick={() => remove(f)} className="p-2 text-muted">
                  <Trash2 size={18} />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <FavoriteSheet
          title="Edit favorite"
          initialName={editing.name}
          initialNumber={editing.number}
          numberEditable
          onSave={(n, num) => updateFavorite(editing.id, n, num)}
          onClose={() => setEditing(null)}
        />
      )}
      <form
        className="card space-y-3 p-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setError("");
          try {
            await addFavorite(name, number);
            toast("Favorite added", { tone: "success" });
            setName("");
            setNumber("");
          } catch (err) {
            setError((err as Error).message);
          }
        }}
      >
        <div className="text-sm font-medium text-muted">Add favorite</div>
        <input className="input" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} required />
        <input className="input" placeholder="Number or extension" type="tel" inputMode="tel" value={number} onChange={(e) => setNumber(e.target.value)} required />
        {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
        <button className="btn-primary w-full">
          <Plus size={18} /> Add
        </button>
      </form>
    </>
  );
}

type Call = {
  id: number;
  profile_id: number | null;
  profile_label: string;
  direction: "in" | "out";
  remote_number: string;
  remote_name: string;
  started_at: number;
  seconds: number;
  disposition: "answered" | "missed" | "busy" | "failed" | "cancelled" | "answered_elsewhere" | "blocked" | "screened" | "quiet" | null;
};

type Group = { calls: Call[]; first: Call };

/** Merge consecutive calls from the same number, direction and account into one row. */
function group(calls: Call[]): Group[] {
  const out: Group[] = [];
  for (const c of calls) {
    const last = out[out.length - 1];
    if (last && last.first.remote_number === c.remote_number && last.first.direction === c.direction && last.first.profile_id === c.profile_id && startOfDay(new Date(last.first.started_at)) === startOfDay(new Date(c.started_at))) last.calls.push(c);
    else out.push({ calls: [c], first: c });
  }
  return out;
}

function status(c: Call): { text: string; bad: boolean } {
  switch (c.disposition) {
    case "answered":
      return { text: dur(c.seconds), bad: false };
    case "missed":
      return { text: "Missed", bad: true };
    case "answered_elsewhere":
      return { text: "Answered on another device", bad: false };
    case "busy":
      return { text: "Busy", bad: false };
    case "failed":
      return { text: "Failed", bad: false };
    case "blocked":
      return { text: "Blocked", bad: false };
    case "screened":
      return { text: "Screened (anonymous)", bad: false };
    case "quiet":
      return { text: "Quiet hours", bad: false };
    case "cancelled":
      return { text: "Cancelled", bad: false };
    default:
      return { text: "In progress", bad: false };
  }
}


type Filter = "all" | "missed" | "in" | "out" | `line:${number}`;

function Chip({ label, on, onClick }: { label: string; on: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={`Filter ${label}`}
      aria-pressed={on}
      onClick={onClick}
      className={`shrink-0 rounded-full px-3 py-1.5 text-sm font-medium ${on ? "bg-accent text-accent-fg" : "bg-surface-2 text-muted"}`}
    >
      {label}
    </button>
  );
}

function RecentList() {
  const [calls, setCalls] = useState<Call[] | null>(null);
  const [menu, setMenu] = useState<number | null>(null);
  const [hidden, setHidden] = useState<number[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const seenAtMount = useRef(useApp.getState().recentsSeenAt);
  const [seenAll, setSeenAll] = useState(false);
  const t = useT();
  const [showStats, setShowStats] = useState(false);
  const setPage = useApp((s) => s.setPage);
  const openCallDetail = useApp((s) => s.openCallDetail);
  const profiles = useApp((s) => s.profiles);
  const reg = usePhone((s) => s.reg);
  const showAccount = profiles.length > 1;

  const load = useCallback(async () => {
    try {
      setCalls(await api.get<Call[]>("/api/history?limit=100"));
    } catch {
      /* keep what we have */
    }
  }, []);

  useEffect(() => {
    void load();
    const t = setInterval(() => document.visibilityState === "visible" && void load(), 15000);
    const onVis = () => document.visibilityState === "visible" && void load();
    document.addEventListener("visibilitychange", onVis);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [load]);

  /** Hide rows now; the server delete happens after the 5 s Undo window. */
  const remove = (ids: number[], text: string, all = false) => {
    setMenu(null);
    const before = Math.max(0, ...(calls ?? []).filter((c) => !hidden.includes(c.id)).map((c) => c.started_at));
    setHidden((h) => [...h, ...ids]);
    const unhide = () => setHidden((h) => h.filter((i) => !ids.includes(i)));
    undoable(
      text,
      async (ctx) => {
        // "Clear all" only removes what was on screen: rows that arrived since stay.
        if (all) await api.del(`/api/history?before=${before}`, ctx).catch(() => {});
        else await Promise.all(ids.map((id) => api.del(`/api/history/${id}`, ctx).catch(() => {})));
        await load();
        unhide();
      },
      unhide,
    );
  };

  const visible = (calls ?? []).filter((c) => !hidden.includes(c.id));
  const filtered = visible.filter((c) => {
    if (filter === "all") return true;
    if (filter === "missed") return c.disposition === "missed";
    if (c.disposition === "blocked" || c.disposition === "screened" || c.disposition === "quiet") return false; // All only
    if (filter === "in" || filter === "out") return c.direction === filter;
    return c.profile_id === Number(filter.slice(5));
  });
  const groups = group(filtered);
  const unseen = (c: Call) => !seenAll && c.disposition === "missed" && c.direction === "in" && c.started_at > seenAtMount.current;
  const anyUnseen = visible.some(unseen);

  const callBack = (r: Call) => {
    const ok = r.profile_id != null && profiles.some((p) => p.id === r.profile_id);
    if (ok) useApp.getState().setActiveProfile(r.profile_id!);
    if (reg === "registered" && r.remote_number) void phone.dialConfirm(stripPostDial(r.remote_number), ok ? r.profile_id! : undefined);
    else toast("Not registered: can't place the call yet", { tone: "warn" });
  };

  let lastDay = "";
  return (
    <>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Recents</h1>
        <div className="flex items-center gap-3">
          <button className="flex items-center gap-1 text-sm text-muted" aria-expanded={showStats} onClick={() => setShowStats((v) => !v)}>
            <BarChart3 size={16} /> {t("history.recents.stats")}
          </button>
          {anyUnseen && (
            <button
              className="flex items-center gap-1 text-sm text-muted"
              onClick={() => {
                useApp.getState().markRecentsSeen();
                setSeenAll(true);
                toast("All calls marked as seen", { tone: "success" });
              }}
            >
              <CheckCheck size={16} /> Mark all as seen
            </button>
          )}
          {visible.length > 0 && (
            <button className="text-sm text-muted" onClick={() => remove(visible.map((c) => c.id), "Cleared all recent calls", true)}>
              Clear
            </button>
          )}
        </div>
      </div>
      {showStats && (
        <div className="card mb-3 p-3">
          <StatsCard weeks={8} />
        </div>
      )}
      {calls && calls.length > 0 && (
        <div className="-mx-4 mb-3 flex gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none]" role="group" aria-label="Filter calls">
          <Chip label="All" on={filter === "all"} onClick={() => setFilter("all")} />
          <Chip label="Missed" on={filter === "missed"} onClick={() => setFilter("missed")} />
          <Chip label="Incoming" on={filter === "in"} onClick={() => setFilter("in")} />
          <Chip label="Outgoing" on={filter === "out"} onClick={() => setFilter("out")} />
          {showAccount && profiles.map((p) => <Chip key={p.id} label={p.label} on={filter === `line:${p.id}`} onClick={() => setFilter(`line:${p.id}`)} />)}
        </div>
      )}
      {groups.length === 0 ? (
        <div className="py-16 text-center text-muted">
          <p>{calls === null ? "" : visible.length > 0 ? "No calls match this filter." : "No calls yet."}</p>
          {calls !== null && visible.length === 0 && (
            <button className="mt-3 text-sm text-accent underline" onClick={() => openRingCheck()}>
              Expecting a call that never rang? Check why
            </button>
          )}
        </div>
      ) : (
        <ul className="card divide-y divide-border overflow-hidden">
          {groups.map((g) => {
            const r = g.first;
            const st = status(r);
            const missed = r.disposition === "missed";
            const Icon = missed ? PhoneMissed : r.direction === "in" ? PhoneIncoming : PhoneOutgoing;
            const open = menu === r.id;
            const name = displayName(r.remote_number, r.remote_name) || r.remote_number || "Unknown";
            const day = dayLabel(r.started_at);
            const header = day !== lastDay;
            lastDay = day;
            const ids = g.calls.map((c) => c.id);
            return (
              <li key={r.id}>
                {header && <div className="bg-surface-2 px-4 py-1.5 text-xs font-semibold tracking-wide text-muted uppercase">{day}</div>}
                <SwipeRow onDelete={() => remove(ids, `Deleted call with ${name}`)} onCall={() => callBack(r)}>
                  <div className="flex items-center pr-1">
                    <button
                      className="flex min-w-0 flex-1 items-center gap-3 py-3 pl-4 text-left active:bg-surface-2"
                      onClick={() => {
                        if (r.profile_id != null && profiles.some((p) => p.id === r.profile_id)) useApp.getState().setActiveProfile(r.profile_id);
                        sessionStorage.setItem("dialdeck.dial", r.remote_number);
                        setPage("phone");
                      }}
                    >
                      <Icon size={18} className={missed ? "shrink-0 text-danger" : "shrink-0 text-muted"} />
                      <div className="min-w-0 flex-1">
                        <div className={`truncate font-medium ${missed ? "text-danger" : ""}`}>
                          {name}
                          {g.calls.length > 1 && <span className="font-normal text-muted"> ({g.calls.length})</span>}
                          {unseen(r) && <span aria-label="New" className="ml-2 inline-block h-2 w-2 rounded-full bg-accent align-middle" />}
                        </div>
                        <div className="truncate text-xs text-muted">
                          <span className={st.bad ? "text-danger" : ""}>{st.text}</span>
                          {showAccount && (
                            <>
                              {" · "}
                              <LineDot id={r.profile_id} className="mr-1 align-middle" />
                              {r.profile_label}
                            </>
                          )}
                        </div>
                      </div>
                      <span className="shrink-0 text-sm text-muted">{when(r.started_at)}</span>
                    </button>
                    <FavoriteStar number={r.remote_number} name={r.remote_name} />
                    <button aria-label={`More actions for ${name}`} aria-expanded={open} className="p-2 text-muted" onClick={() => setMenu(open ? null : r.id)}>
                      <MoreVertical size={18} />
                    </button>
                  </div>
                </SwipeRow>
                {open && (
                  <div className="flex flex-wrap gap-2 bg-surface-2 px-4 py-2 text-sm">
                    <button className="btn-ghost" disabled={reg !== "registered" || !r.remote_number} onClick={() => callBack(r)}>
                      <Phone size={16} /> Call
                    </button>
                    <button
                      className="btn-ghost"
                      onClick={() => {
                        void navigator.clipboard?.writeText(r.remote_number).catch(() => {});
                        toast("Copied", { tone: "success" });
                        setMenu(null);
                      }}
                    >
                      <Copy size={16} /> Copy number
                    </button>
                    {r.remote_number && (
                      <button
                        className="btn-ghost"
                        onClick={() => {
                          setMenu(null);
                          openCallDetail(r.remote_number, name);
                        }}
                      >
                        <Info size={16} /> {t("history.recents.details")}
                      </button>
                    )}
                    {r.remote_number && !matchContact(r.remote_number) && (
                      <button
                        className="btn-ghost"
                        onClick={() => {
                          setMenu(null);
                          openAddContact({ number: r.remote_number, name: r.remote_name || "" });
                        }}
                      >
                        <UserPlus size={16} /> Add to contacts
                      </button>
                    )}
                    {r.remote_number && (
                      <button
                        className="btn-ghost"
                        onClick={() => {
                          setMenu(null);
                          void blockNumber(r.remote_number, r.remote_name || "");
                        }}
                      >
                        <ShieldOff size={16} /> Block number
                      </button>
                    )}
                    {missed && (
                      <button
                        className="btn-ghost"
                        onClick={() => {
                          setMenu(null);
                          openRingCheck(r.remote_number);
                        }}
                      >
                        <PhoneMissed size={16} /> Why didn't it ring?
                      </button>
                    )}
                    <button className="btn-ghost text-danger" onClick={() => remove(ids, `Deleted call with ${name}`)}>
                      <Trash2 size={16} /> Delete{g.calls.length > 1 ? ` (${g.calls.length})` : ""}
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}
