import { ChevronLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { openRingCheck } from "../components/RingCheck";
import { usePhone } from "../phone/engine";
import { CHECK_SETTING, openSettings } from "../lib/settingsApi";
import { useApp } from "../store";

type Check = { id: string; level: "ok" | "info" | "warn" | "error"; title: string; detail: string; fix: string };

/** Admin-only setup checks: common misconfigurations with a suggested fix. */
function SetupChecks() {
  const user = useApp((s) => s.user);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    api.get<Check[]>("/api/system/checks").then(setChecks).catch(() => setChecks([]));
  }, []);
  if (!checks || checks.length === 0) return null;
  const bad = checks.filter((c) => c.level === "warn" || c.level === "error");
  const tone = (l: Check["level"]) => (l === "ok" ? "bg-ok" : l === "info" ? "bg-muted" : l === "warn" ? "bg-warn" : "bg-danger");
  const shown = open ? checks : bad;
  return (
    <section>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-medium text-muted">Setup checks {bad.length === 0 ? "· all good" : `· ${bad.length} to review`}</h2>
        <button className="text-xs text-accent" onClick={() => setOpen(!open)}>
          {open ? "Show only problems" : "Show all"}
        </button>
      </div>
      <ul className="card divide-y divide-border">
        {shown.length === 0 && <li className="px-4 py-3 text-sm text-muted">Nothing to fix.</li>}
        {shown.map((c) => (
          <li key={c.id} className="px-4 py-3">
            <div className="flex items-center gap-2 font-medium">
              <span className={`inline-block h-2.5 w-2.5 shrink-0 rounded-full ${tone(c.level)}`} /> {c.title}
            </div>
            {c.detail && <p className="mt-1 text-sm text-muted">{c.detail}</p>}
            {c.fix && c.level !== "ok" && <p className="mt-1 text-sm">Fix: {c.fix}</p>}
            {c.level !== "ok" && user?.role === "admin" && CHECK_SETTING[c.id] && (
              <button className="mt-2 text-sm text-accent" aria-label={`Open settings: ${c.title}`} onClick={() => openSettings(CHECK_SETTING[c.id])}>
                Open server settings
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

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
        <button onClick={() => setPage("settings")} className="-ml-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft />
        </button>
        <h1 className="text-xl font-semibold">Connection status</h1>
      </div>

      <button className="btn-ghost w-full justify-start text-sm text-accent" onClick={() => openRingCheck()}>
        Not ringing? Run the call checks (Diagnostics)
      </button>

      {user?.role === "admin" && (
        <button className="btn-ghost w-full justify-start text-sm text-accent" onClick={() => setPage("logs")}>
          Logs (admin): see what Asterisk is doing
        </button>
      )}

      {user?.role === "admin" && <SetupChecks />}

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
