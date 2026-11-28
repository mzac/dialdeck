import { Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { FavoriteStar, initials } from "../components/FavoritesStrip";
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
  const { favorites, addFavorite, removeFavorite } = useApp();
  const reg = usePhone((s) => s.reg);
  const [name, setName] = useState("");
  const [number, setNumber] = useState("");
  const [error, setError] = useState("");

  return (
    <>
      {favorites.length === 0 && <p className="py-8 text-center text-muted">No favorites yet. Add one below, or tap ☆ on a recent call or a typed number.</p>}
      {favorites.length > 0 && (
        <ul className="card mb-4 divide-y divide-border overflow-hidden">
          {favorites.map((f) => (
            <li key={f.id} className="flex items-center gap-3 px-4 py-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-accent/15 text-sm font-semibold text-accent">{initials(f.name)}</span>
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{f.name}</div>
                <div className="truncate text-xs text-muted">{f.number}</div>
              </div>
              <button aria-label={`Call ${f.name}`} disabled={reg !== "registered"} onClick={() => void phone.dial(f.number)} className="p-2 text-ok disabled:opacity-40">
                <Phone size={20} />
              </button>
              <button aria-label={`Remove ${f.name}`} onClick={() => confirm(`Remove ${f.name} from favorites?`) && void removeFavorite(f.id)} className="p-2 text-muted">
                <Trash2 size={18} />
              </button>
            </li>
          ))}
        </ul>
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

function RecentList() {
  const recents = usePhone((s) => s.recents);
  const setPage = useApp((s) => s.setPage);

  return (
    <>
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Recents</h1>
        {recents.length > 0 && (
          <button className="text-sm text-muted" onClick={() => phone.clearRecents()}>
            Clear
          </button>
        )}
      </div>
      {recents.length === 0 ? (
        <p className="py-16 text-center text-muted">No calls yet.</p>
      ) : (
        <ul className="card divide-y divide-border overflow-hidden">
          {recents.map((r, i) => {
            const missed = r.direction === "in" && !r.answered;
            const Icon = missed ? PhoneMissed : r.direction === "in" ? PhoneIncoming : PhoneOutgoing;
            return (
              <li key={i} className="flex items-center pr-2">
                <button
                  className="flex min-w-0 flex-1 items-center gap-3 py-3 pl-4 text-left active:bg-surface-2"
                  onClick={() => {
                    sessionStorage.setItem("dialdeck.dial", r.remote);
                    setPage("phone");
                  }}
                >
                  <Icon size={18} className={missed ? "text-danger" : "text-muted"} />
                  <div className="min-w-0 flex-1">
                    <div className={`truncate font-medium ${missed ? "text-danger" : ""}`}>{r.remoteName || r.remote}</div>
                    <div className="text-xs text-muted">
                      {missed ? "Missed" : r.answered ? dur(r.seconds) : r.direction === "out" ? "Not answered" : "Declined"}
                    </div>
                  </div>
                  <span className="text-sm text-muted">{when(r.at)}</span>
                </button>
                <FavoriteStar number={r.remote} name={r.remoteName} />
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-4 text-center text-xs text-muted">Recents are kept on this device only.</p>
    </>
  );
}
