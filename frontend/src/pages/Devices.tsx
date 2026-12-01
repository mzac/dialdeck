// Signed-in devices (Settings → Devices) and the "new sign-in" banner (mount <SignInBanner /> in Layout).
import { AlertTriangle, BellRing, Laptop, MonitorSmartphone, Pencil, ShieldAlert, Smartphone, X } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { SaveStatus, SettingsCard, SettingsCardSkeleton } from "../components/settings/ui";
import { openSettingsAt, SETTINGS_DEVICES } from "../lib/settingsAnchor";

type PushState = {
  status: "ok" | "failing" | "expired" | "none";
  last_ok_at?: string | null;
  failing_since?: string | null;
  last_error?: string;
};
export type Device = {
  id: string;
  name: string;
  label: string;
  summary: string;
  os: string;
  created_at: string;
  last_seen_at: string;
  current: boolean;
  remembered?: boolean;
  remembered_days?: number | null;
  push: PushState;
};

export function ago(iso: string | null | undefined): string {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

function PushBadge({ p }: { p: PushState }) {
  if (p.status === "ok")
    return <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-ok">Push OK{p.last_ok_at ? ` · ${ago(p.last_ok_at)}` : ""}</span>;
  if (p.status === "failing")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-danger">
        <AlertTriangle size={12} /> Push failing since {ago(p.failing_since)}
      </span>
    );
  if (p.status === "expired")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-danger">
        <AlertTriangle size={12} /> Push expired. Turn notifications on again
      </span>
    );
  return <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">Not subscribed</span>;
}

export default function Devices({ footer }: { footer?: ReactNode }) {
  const [list, setList] = useState<{ current: string | null; devices: Device[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(() => {
    api
      .get<{ current: string | null; devices: Device[] }>("/api/devices")
      .then((r) => {
        setList(r);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, []);
  useEffect(load, [load]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      setMsg({ ok: true, text: ok });
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    }
    load();
  }

  if (!list && !failed) return <SettingsCardSkeleton rows={2} title="Devices" />;
  if (!list)
    return (
      <SettingsCard id="settings-devices" tabIndex={-1} ariaLabel="Devices" title="Devices" icon={MonitorSmartphone}>
        <SaveStatus msg={{ ok: false, text: "Could not load your devices." }} />
        <button className="btn-ghost" onClick={load}>
          Retry
        </button>
        {footer && <div className="space-y-3 border-t border-border pt-3">{footer}</div>}
      </SettingsCard>
    );
  return (
    <SettingsCard id="settings-devices" tabIndex={-1} ariaLabel="Devices" title="Devices" icon={MonitorSmartphone}>
      {list.current === null && (
        <p className="text-xs text-muted">This browser has an older session. Sign out and in again to see it in this list.</p>
      )}
      <ul className="divide-y divide-border">
        {list.devices.map((d) => (
          <li key={d.id} className="space-y-2 py-3" data-device={d.id}>
            <div className="flex items-center gap-2">
              {d.os === "Android" || d.os === "iOS" ? <Smartphone size={18} className="text-muted" /> : <Laptop size={18} className="text-muted" />}
              {editing === d.id ? (
                <form
                  className="flex min-w-0 flex-1 gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setEditing(null);
                    void run(() => api.patch(`/api/devices/${d.id}`, { label: name }), "Renamed.");
                  }}
                >
                  <input className="input" aria-label="Device name" value={name} maxLength={64} autoFocus onChange={(e) => setName(e.target.value)} />
                  <button className="btn bg-accent px-3 text-accent-fg">Save</button>
                </form>
              ) : (
                <>
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">
                      {d.name}
                      {d.current && <span className="ms-2 rounded-full bg-accent px-2 py-0.5 text-xs text-accent-fg">This device</span>}
                    </div>
                    <div className="text-xs text-muted">
                      {d.label ? `${d.summary} · ` : ""}Last seen {d.current ? "now" : ago(d.last_seen_at)}
                      {d.remembered && d.remembered_days ? ` · Remembered for ${d.remembered_days} ${d.remembered_days === 1 ? "day" : "days"}` : ""}
                    </div>
                  </div>
                  <button
                    className="btn-ghost min-h-9 px-2"
                    aria-label={`Rename ${d.name}`}
                    onClick={() => {
                      setName(d.label || d.name);
                      setEditing(d.id);
                    }}
                  >
                    <Pencil size={16} />
                  </button>
                </>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <PushBadge p={d.push} />
              {d.push.status !== "none" && d.push.status !== "expired" && (
                <button
                  className="text-xs font-medium text-accent"
                  onClick={() =>
                    void api
                      .post<{ delivered: boolean; status: number | null }>(`/api/devices/${d.id}/test`)
                      .then((r) => setMsg({ ok: r.delivered, text: r.delivered ? `Test sent to ${d.name}.` : `Test failed (${r.status ?? "no answer"}).` }))
                      .catch((e) => setMsg({ ok: false, text: e.message }))
                      .finally(load)
                  }
                >
                  {d.current ? "Send test to this device" : "Send test"}
                </button>
              )}
            </div>
            {!d.current &&
              (confirm === d.id ? (
                <div className="flex gap-2">
                  <button
                    className="btn flex-1 bg-danger text-white"
                    onClick={() => {
                      setConfirm(null);
                      void run(() => api.del(`/api/devices/${d.id}`), `Signed out ${d.name}.`);
                    }}
                  >
                    Sign out {d.name}
                  </button>
                  <button className="btn-ghost" onClick={() => setConfirm(null)}>
                    Cancel
                  </button>
                </div>
              ) : (
                <button className="btn-ghost w-full text-danger" onClick={() => setConfirm(d.id)}>
                  Sign out {d.name}
                </button>
              ))}
          </li>
        ))}
      </ul>
      <SaveStatus msg={msg} />
      {footer && <div className="space-y-3 border-t border-border pt-3">{footer}</div>}
    </SettingsCard>
  );
}

/** "New sign-in" banner: other devices that signed in since this one last dismissed it. Mount once, in Layout. */
export function SignInBanner() {
  const [items, setItems] = useState<{ id: string; name: string; created_at: string }[]>([]);

  // A check in flight when the banner is dismissed (focus fires on the click) must not bring it back with stale data:
  // checks wait for the pending ack, and a result is dropped if the user dismissed meanwhile.
  const gen = useRef(0);
  const acked = useRef<Promise<unknown>>(Promise.resolve());
  const check = useCallback(() => {
    const g = gen.current;
    void acked.current.then(() =>
      api
        .get<{ new: { id: string; name: string; created_at: string }[] }>("/api/devices/alerts/new")
        .then((r) => g === gen.current && setItems(r.new))
        .catch(() => {}),
    );
  }, []);
  useEffect(() => {
    check();
    const t = setInterval(check, 60_000);
    const on = () => document.visibilityState !== "hidden" && check();
    window.addEventListener("focus", on);
    document.addEventListener("visibilitychange", on);
    return () => {
      clearInterval(t);
      window.removeEventListener("focus", on);
      document.removeEventListener("visibilitychange", on);
    };
  }, [check]);

  if (items.length === 0) return null;
  const dismiss = () => {
    setItems([]);
    gen.current++;
    acked.current = api.post("/api/devices/alerts/ack").catch(() => {});
  };
  return (
    <div role="status" aria-label="New sign-in" className="mx-auto flex max-w-2xl items-start gap-3 bg-surface-2 p-3 text-sm">
      <ShieldAlert size={18} className="mt-0.5 shrink-0 text-danger" />
      <div className="min-w-0 flex-1">
        <div className="font-medium">
          New sign-in: {items.map((i) => i.name).join(", ")} · {ago(items[0].created_at)}
        </div>
        <div className="text-muted">If this wasn't you, sign that device out and change your password.</div>
        <div className="mt-2 flex gap-3">
          <button
            className="inline-flex items-center gap-1 font-medium text-accent"
            onClick={() => {
              dismiss();
              openSettingsAt(SETTINGS_DEVICES);
            }}
          >
            <BellRing size={14} /> Review devices
          </button>
        </div>
      </div>
      <button className="p-1 text-muted" aria-label="Dismiss new sign-in" onClick={dismiss}>
        <X size={16} />
      </button>
    </div>
  );
}
