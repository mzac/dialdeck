import { ChevronDown, ChevronUp, Copy, MoreVertical, Pencil, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, type Favorite } from "../api";
import FavoriteSheet from "../components/FavoriteSheet";
import { FavoriteStar, initials } from "../components/FavoritesStrip";
import { displayName } from "../lib/contacts";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

function when(ts: number) {
  const d = new Date(ts);
  const today = new Date().toDateString() === d.toDateString();
  return today ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : d.toLocaleDateString([], { month: "short", day: "numeric" });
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
  const { favorites, addFavorite, removeFavorite, updateFavorite, moveFavorite } = useApp();
  const reg = usePhone((s) => s.reg);
  const [name, setName] = useState("");
  const [number, setNumber] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<Favorite | null>(null);
  const [confirming, setConfirming] = useState<number | null>(null);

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
                <button aria-label={`Call ${f.name}`} disabled={reg !== "registered"} onClick={() => void phone.dial(f.number)} className="p-2 text-ok disabled:opacity-40">
                  <Phone size={20} />
                </button>
                <button aria-label={`Edit ${f.name}`} onClick={() => setEditing(f)} className="p-2 text-muted">
                  <Pencil size={18} />
                </button>
                <button aria-label={`Remove ${f.name}`} onClick={() => setConfirming(confirming === f.id ? null : f.id)} className="p-2 text-muted">
                  <Trash2 size={18} />
                </button>
              </div>
              {confirming === f.id && (
                <div className="flex items-center gap-2 bg-surface-2 px-4 py-2 text-sm">
                  <span className="flex-1">Remove {f.name} from favorites?</span>
                  <button className="btn-ghost min-h-9 px-3" onClick={() => setConfirming(null)}>
                    Keep
                  </button>
                  <button
                    className="btn-danger min-h-9 px-3"
                    onClick={() => {
                      setConfirming(null);
                      void removeFavorite(f.id);
                    }}
                  >
                    Remove
                  </button>
                </div>
              )}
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
  disposition: "answered" | "missed" | "busy" | "failed" | "cancelled" | "answered_elsewhere" | null;
};

type Group = { calls: Call[]; first: Call };

/** Merge consecutive calls from the same number, direction and account into one row. */
function group(calls: Call[]): Group[] {
  const out: Group[] = [];
  for (const c of calls) {
    const last = out[out.length - 1];
    if (last && last.first.remote_number === c.remote_number && last.first.direction === c.direction && last.first.profile_id === c.profile_id) last.calls.push(c);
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
    case "cancelled":
      return { text: "Cancelled", bad: false };
    default:
      return { text: "In progress", bad: false };
  }
}

function RecentList() {
  const [calls, setCalls] = useState<Call[] | null>(null);
  const [menu, setMenu] = useState<number | null>(null);
  const [copied, setCopied] = useState<number | null>(null);
  const setPage = useApp((s) => s.setPage);
  const profiles = useApp((s) => s.profiles);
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

  const remove = async (ids: number[]) => {
    setMenu(null);
    setCalls((cs) => cs && cs.filter((c) => !ids.includes(c.id)));
    await Promise.all(ids.map((id) => api.del(`/api/history/${id}`).catch(() => {})));
    void load();
  };

  const groups = group(calls ?? []);

  return (
    <>
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Recents</h1>
        {groups.length > 0 && (
          <button
            className="text-sm text-muted"
            onClick={async () => {
              if (!confirm("Clear all recent calls? This can't be undone.")) return;
              setCalls([]);
              await api.del("/api/history").catch(() => {});
              void load();
            }}
          >
            Clear
          </button>
        )}
      </div>
      {groups.length === 0 ? (
        <p className="py-16 text-center text-muted">{calls === null ? "" : "No calls yet."}</p>
      ) : (
        <ul className="card divide-y divide-border overflow-hidden">
          {groups.map((g) => {
            const r = g.first;
            const st = status(r);
            const missed = r.disposition === "missed";
            const Icon = missed ? PhoneMissed : r.direction === "in" ? PhoneIncoming : PhoneOutgoing;
            const open = menu === r.id;
            return (
              <li key={r.id}>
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
                        {displayName(r.remote_number, r.remote_name) || r.remote_number || "Unknown"}
                        {g.calls.length > 1 && <span className="font-normal text-muted"> ({g.calls.length})</span>}
                      </div>
                      <div className="truncate text-xs text-muted">
                        <span className={st.bad ? "text-danger" : ""}>{st.text}</span>
                        {showAccount && <> · {r.profile_label}</>}
                      </div>
                    </div>
                    <span className="shrink-0 text-sm text-muted">{when(r.started_at)}</span>
                  </button>
                  <FavoriteStar number={r.remote_number} name={r.remote_name} />
                  <button aria-label={`Options for ${r.remote_name || r.remote_number || "this call"}`} aria-expanded={open} className="p-2 text-muted" onClick={() => setMenu(open ? null : r.id)}>
                    <MoreVertical size={18} />
                  </button>
                </div>
                {open && (
                  <div className="flex gap-2 bg-surface-2 px-4 py-2 text-sm">
                    <button
                      className="btn-ghost"
                      onClick={() => {
                        void navigator.clipboard?.writeText(r.remote_number).catch(() => {});
                        setCopied(r.id);
                        setTimeout(() => setCopied(null), 1500);
                      }}
                    >
                      <Copy size={16} /> {copied === r.id ? "Copied" : "Copy number"}
                    </button>
                    <button className="btn-ghost text-danger" onClick={() => void remove(g.calls.map((c) => c.id))}>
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
