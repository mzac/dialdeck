import { ChevronLeft } from "lucide-react";
import { useEffect } from "react";
import { usePhone } from "../phone/engine";
import { useApp } from "../store";

export default function StatusPage() {
  const { status, loadStatus, setPage, user, activeProfileId } = useApp();
  const { reg, regError } = usePhone();

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const dot = (ok: boolean, warn = false) => `inline-block h-2.5 w-2.5 rounded-full ${ok ? "bg-ok" : warn ? "bg-warn" : "bg-danger"}`;

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4">
      <div className="flex items-center gap-2">
        <button onClick={() => setPage("more")} className="-ml-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft />
        </button>
        <h1 className="text-xl font-semibold">Connection status</h1>
      </div>

      <section className="card divide-y divide-border">
        <div className="flex items-center justify-between px-4 py-3">
          <span>Phone server (Asterisk)</span>
          <span className="flex items-center gap-2 text-sm">
            <span className={dot(status?.asterisk === "up", status?.asterisk === "starting")} /> {status?.asterisk ?? "…"}
          </span>
        </div>
        <div className="px-4 py-3">
          <div className="flex items-center justify-between">
            <span>This browser → DialDeck</span>
            <span className="flex items-center gap-2 text-sm">
              <span className={dot(reg === "registered", reg === "connecting")} /> {reg}
            </span>
          </div>
          {regError && <p className="mt-1 text-xs text-danger">{regError}</p>}
          {reg === "failed" && (
            <p className="mt-1 text-xs text-muted">Usually HTTPS/WebSocket or an expired session. Try reloading the page.</p>
          )}
        </div>
        {status?.last_error && <p className="px-4 py-3 text-sm text-danger">Last config error: {status.last_error}</p>}
      </section>

      <h2 className="pt-2 text-sm font-medium text-muted">{user?.role === "admin" ? "All accounts" : "Your accounts"}: DialDeck → PBX</h2>
      <ul className="card divide-y divide-border">
        {status?.profiles.length === 0 && <li className="px-4 py-3 text-muted">No accounts.</li>}
        {status?.profiles.map((p) => (
          <li key={p.id} className="flex items-center gap-3 px-4 py-3">
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">
                {p.label} {p.id === activeProfileId && <span className="text-xs text-accent">· this phone</span>}
              </div>
              <div className="text-xs text-muted">
                {user?.role === "admin" && `${p.owner} · `}
                {p.browsers} browser{p.browsers === 1 ? "" : "s"} connected
              </div>
            </div>
            <span className="flex items-center gap-2 text-sm">
              <span className={dot(p.upstream === "Registered", p.upstream !== "Rejected")} />
              {p.upstream}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted">
        If the PBX side says <b>Rejected</b>, check the username and password. If it stays <b>Unregistered</b>, check the server address and
        that the PBX allows this host's IP.
      </p>
    </div>
  );
}
