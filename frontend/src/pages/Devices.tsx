// Signed-in devices (Settings → Devices) and the "new sign-in" banner (mount <SignInBanner /> in Layout).
import { AlertTriangle, BellRing, Laptop, MonitorSmartphone, Pencil, ShieldAlert, Smartphone, X } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { SaveStatus, SettingsCard, SettingsCardSkeleton } from "../components/settings/ui";
import { openSettingsAt, SETTINGS_DEVICES } from "../lib/settingsAnchor";
import { t, useT } from "../lib/i18n";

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
  if (!iso) return t("settings.devices.never");
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 90) return t("admin.users.justNow");
  if (s < 3600) return t("admin.users.minAgo", { n: Math.round(s / 60) });
  if (s < 86400) return t("admin.users.hAgo", { n: Math.round(s / 3600) });
  return t("admin.users.dAgo", { n: Math.round(s / 86400) });
}

function PushBadge({ p }: { p: PushState }) {
  const t = useT();
  if (p.status === "ok")
    return <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-ok">{t("settings.devices.pushOk")}{p.last_ok_at ? ` · ${ago(p.last_ok_at)}` : ""}</span>;
  if (p.status === "failing")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-danger">
        <AlertTriangle size={12} aria-hidden="true" /> {t("settings.devices.pushFailing", { when: ago(p.failing_since) })}
      </span>
    );
  if (p.status === "expired")
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-danger">
        <AlertTriangle size={12} aria-hidden="true" /> {t("settings.devices.pushExpired")}
      </span>
    );
  return <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">{t("settings.devices.notSubscribed")}</span>;
}

export default function Devices({ footer }: { footer?: ReactNode }) {
  const t = useT();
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

  if (!list && !failed) return <SettingsCardSkeleton rows={2} title={t("settings.devices.title")} />;
  if (!list)
    return (
      <SettingsCard id="settings-devices" tabIndex={-1} ariaLabel={t("settings.devices.title")} title={t("settings.devices.title")} icon={MonitorSmartphone}>
        <SaveStatus msg={{ ok: false, text: t("settings.devices.loadFailed") }} />
        <button className="btn-ghost" onClick={load}>
          {t("settings.devices.retry")}
        </button>
        {footer && <div className="space-y-3 border-t border-border pt-3">{footer}</div>}
      </SettingsCard>
    );
  return (
    <SettingsCard id="settings-devices" tabIndex={-1} ariaLabel={t("settings.devices.title")} title={t("settings.devices.title")} icon={MonitorSmartphone}>
      {list.current === null && (
        <p className="text-xs text-muted">{t("settings.devices.oldSession")}</p>
      )}
      <ul className="divide-y divide-border">
        {list.devices.map((d) => (
          <li key={d.id} className="space-y-2 py-3" data-device={d.id}>
            <div className="flex items-center gap-2">
              {d.os === "Android" || d.os === "iOS" ? <Smartphone size={18} className="text-muted" aria-hidden="true" /> : <Laptop size={18} className="text-muted" aria-hidden="true" />}
              {editing === d.id ? (
                <form
                  className="flex min-w-0 flex-1 gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setEditing(null);
                    void run(() => api.patch(`/api/devices/${d.id}`, { label: name }), t("settings.devices.renamed"));
                  }}
                >
                  <input className="input" aria-label={t("settings.devices.name")} value={name} maxLength={64} autoFocus onChange={(e) => setName(e.target.value)} />
                  <button className="btn bg-accent px-3 text-accent-fg">{t("shell.common.save")}</button>
                </form>
              ) : (
                <>
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">
                      {d.name}
                      {d.current && <span className="ms-2 rounded-full bg-accent px-2 py-0.5 text-xs text-accent-fg">{t("settings.devices.thisDevice")}</span>}
                    </div>
                    <div className="text-xs text-muted">
                      {d.label ? `${d.summary} · ` : ""}
                      {t("settings.devices.lastSeen", { when: d.current ? t("settings.devices.now") : ago(d.last_seen_at) })}
                      {d.remembered && d.remembered_days ? ` · ${t("settings.devices.remembered", { n: d.remembered_days })}` : ""}
                    </div>
                  </div>
                  <button
                    className="btn-ghost min-h-9 px-2"
                    aria-label={t("settings.devices.rename", { name: d.name })}
                    onClick={() => {
                      setName(d.label || d.name);
                      setEditing(d.id);
                    }}
                  >
                    <Pencil size={16} aria-hidden="true" />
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
                      .then((r) => setMsg({ ok: r.delivered, text: r.delivered ? t("settings.devices.testSent", { name: d.name }) : t("settings.devices.testFailed", { status: r.status ?? t("settings.devices.noAnswer") }) }))
                      .catch((e) => setMsg({ ok: false, text: e.message }))
                      .finally(load)
                  }
                >
                  {d.current ? t("settings.devices.testThis") : t("settings.devices.test")}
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
                      void run(() => api.del(`/api/devices/${d.id}`), t("settings.devices.signedOut", { name: d.name }));
                    }}
                  >
                    {t("settings.devices.signOut", { name: d.name })}
                  </button>
                  <button className="btn-ghost" onClick={() => setConfirm(null)}>
                    {t("shell.common.cancel")}
                  </button>
                </div>
              ) : (
                <button className="btn-ghost w-full text-danger" onClick={() => setConfirm(d.id)}>
                  {t("settings.devices.signOut", { name: d.name })}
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
  const t = useT();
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
    const timer = setInterval(check, 60_000);
    const on = () => document.visibilityState !== "hidden" && check();
    window.addEventListener("focus", on);
    document.addEventListener("visibilitychange", on);
    return () => {
      clearInterval(timer);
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
    <div role="status" aria-label={t("settings.devices.newSignIn")} className="mx-auto flex max-w-2xl items-start gap-3 bg-surface-2 p-3 text-sm">
      <ShieldAlert size={18} className="mt-0.5 shrink-0 text-danger" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <div className="font-medium">
          {t("settings.devices.newSignInList", { names: items.map((i) => i.name).join(", "), when: ago(items[0].created_at) })}
        </div>
        <div className="text-muted">{t("settings.devices.notYou")}</div>
        <div className="mt-2 flex gap-3">
          <button
            className="inline-flex items-center gap-1 font-medium text-accent"
            onClick={() => {
              dismiss();
              openSettingsAt(SETTINGS_DEVICES);
            }}
          >
            <BellRing size={14} aria-hidden="true" /> {t("settings.devices.review")}
          </button>
        </div>
      </div>
      <button className="p-1 text-muted" aria-label={t("settings.devices.dismiss")} onClick={dismiss}>
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  );
}
