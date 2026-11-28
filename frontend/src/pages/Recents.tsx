import { PhoneIncoming, PhoneMissed, PhoneOutgoing } from "lucide-react";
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
  const recents = usePhone((s) => s.recents);
  const setPage = useApp((s) => s.setPage);

  return (
    <div className="mx-auto max-w-2xl p-4">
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
              <li key={i}>
                <button
                  className="flex w-full items-center gap-3 px-4 py-3 text-left active:bg-surface-2"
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
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-4 text-center text-xs text-muted">Recents are kept on this device only.</p>
    </div>
  );
}
