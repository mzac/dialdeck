import { ArrowLeftRight, Pause } from "lucide-react";
import { useEffect, useState } from "react";
import { displayName } from "../lib/contacts";
import { type Call, phone } from "../phone/engine";

const fmt = (ms: number) => {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** Two calls: a compact row per call and a Swap button that switches which one is live. */
export default function CallList({ calls, focusId, multiLine }: { calls: Call[]; focusId: string | null; multiLine: boolean }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const canSwap = calls.length === 2 && calls.every((c) => c.state === "active");
  return (
    <div className="mx-auto mt-3 w-full max-w-xs rounded-2xl bg-white/10 p-2 text-left text-sm" aria-label="Calls">
      <ul className="divide-y divide-white/10">
        {calls.map((c) => {
          const name = displayName(c.remote, c.remoteName) || c.remote;
          const state = c.state === "active" ? (c.held ? "On hold" : c.startedAt ? fmt(now - c.startedAt) : "") : c.state === "ringing" ? "Ringing…" : "Calling…";
          return (
            <li key={c.id} className="flex items-center gap-2 px-2 py-1.5" aria-current={c.id === focusId ? "true" : undefined}>
              {c.held ? <Pause size={14} className="shrink-0 text-white/60" /> : <span className="h-2 w-2 shrink-0 rounded-full bg-green-400" />}
              <span className="min-w-0 flex-1 truncate">{name}</span>
              <span className="shrink-0 text-xs text-white/60 tabular-nums">
                {state}
                {multiLine && c.line ? ` · ${c.line}` : ""}
              </span>
            </li>
          );
        })}
      </ul>
      <button
        aria-label="Swap calls"
        disabled={!canSwap}
        onClick={() => void phone.swap()}
        className="mt-1 flex w-full items-center justify-center gap-2 rounded-xl bg-white/15 py-2 text-sm font-medium disabled:opacity-40"
      >
        <ArrowLeftRight size={16} /> Swap
      </button>
    </div>
  );
}
