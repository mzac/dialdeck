import { Activity, Bell, BellOff, ChevronRight, KeyRound, LogOut, Monitor, Moon, Play, Sun, Users as UsersIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { canPickOutput, type DeviceKind, getDevice, setDevice } from "../lib/audioDevices";
import { disablePush, enablePush, pushEnabled, pushSupport } from "../lib/push";
import { phone, usePhone } from "../phone/engine";
import { getRegion, previewRingback, REGIONS, type Region, setRegion } from "../phone/tones";
import { useApp } from "../store";
import ChangePassword from "./ChangePassword";

export default function More() {
  const { user, theme, setTheme, setPage, logout } = useApp();
  const [pw, setPw] = useState(false);
  const [pwDone, setPwDone] = useState(false);

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4">
      <h1 className="text-xl font-semibold">More</h1>

      <section className="card divide-y divide-border">
        <div className="px-4 py-3">
          <div className="text-sm text-muted">Signed in as</div>
          <div className="font-medium">
            {user?.username} <span className="text-sm text-muted">· {user?.role}</span>
          </div>
        </div>
        <Row icon={KeyRound} label="Change password" onClick={() => setPw(!pw)} />
        {pw && (
          <div className="p-4">
            <ChangePassword
              onDone={() => {
                setPw(false);
                setPwDone(true);
              }}
            />
          </div>
        )}
        {pwDone && <p className="px-4 py-2 text-sm text-ok">Password changed.</p>}
        <Row icon={Activity} label="Connection status" onClick={() => setPage("status")} />
        {user?.role === "admin" && <Row icon={UsersIcon} label="Users" onClick={() => setPage("users")} />}
      </section>

      <Notifications />
      <RingSounds />
      <AudioDevices />

      <section className="card p-4">
        <div className="label">Theme</div>
        <div className="grid grid-cols-3 gap-2">
          {(
            [
              ["system", "Auto", Monitor],
              ["light", "Light", Sun],
              ["dark", "Dark", Moon],
            ] as const
          ).map(([id, label, Icon]) => (
            <button key={id} onClick={() => setTheme(id)} className={`btn min-h-11 text-sm ${theme === id ? "bg-accent text-accent-fg" : "bg-surface-2"}`}>
              <Icon size={16} /> {label}
            </button>
          ))}
        </div>
      </section>

      <button className="btn-ghost w-full text-danger" onClick={() => void logout()}>
        <LogOut size={18} /> Sign out
      </button>
      <p className="text-center text-xs text-muted">
        Tip: add DialDeck to your home screen for a full-screen phone. Keep the app open to receive calls.
      </p>
    </div>
  );
}

function Row({ icon: Icon, label, onClick }: { icon: typeof KeyRound; label: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex min-h-12 w-full items-center gap-3 px-4 text-left active:bg-surface-2">
      <Icon size={18} className="text-muted" />
      <span className="flex-1">{label}</span>
      <ChevronRight size={18} className="text-muted" />
    </button>
  );
}

function Notifications() {
  const support = pushSupport();
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    void pushEnabled().then(setOn);
  }, []);

  async function toggle() {
    setBusy(true);
    setMsg("");
    try {
      if (on) await disablePush();
      else await enablePush();
      setOn(await pushEnabled());
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card space-y-3 p-4">
      <div className="flex items-center gap-2">
        <Bell size={18} className="text-muted" />
        <span className="flex-1 font-medium">Incoming call notifications</span>
        {support === "ok" && (
          <button className={`btn min-h-9 px-3 text-sm ${on ? "bg-surface-2" : "bg-accent text-accent-fg"}`} disabled={busy} onClick={toggle}>
            {on ? "Turn off" : "Turn on"}
          </button>
        )}
      </div>
      <p className="text-xs text-muted">
        {support === "ok" && "Get notified about calls when DialDeck is in the background or closed. Tap the notification to answer."}
        {support === "ios-install" && "On iPhone/iPad, first add DialDeck to your Home Screen (Share → Add to Home Screen), open it from there, then turn this on."}
        {support === "insecure" && "Needs HTTPS with a trusted certificate."}
        {support === "unsupported" && "This browser doesn't support notifications."}
      </p>
      {on && (
        <button
          className="text-sm font-medium text-accent"
          onClick={() =>
            api
              .post<{ delivered: number }>("/api/push/test")
              .then((r) => setMsg(`Sent to ${r.delivered} device(s).`))
              .catch((e) => setMsg(e.message))
          }
        >
          Send a test notification
        </button>
      )}
      {msg && <p className="text-sm text-muted">{msg}</p>}
    </section>
  );
}

function RingSounds() {
  const [region, setR] = useState<Region>(getRegion());
  return (
    <section className="card space-y-2 p-4">
      <label className="label" htmlFor="region">
        Ring sounds
      </label>
      <div className="flex gap-2">
        <select
          id="region"
          className="input"
          value={region}
          onChange={(e) => {
            const r = e.target.value as Region;
            setRegion(r);
            setR(r);
            previewRingback(r);
          }}
        >
          {(Object.keys(REGIONS) as Region[]).map((r) => (
            <option key={r} value={r}>
              {REGIONS[r].label}
            </option>
          ))}
        </select>
        <button className="btn-ghost shrink-0" aria-label="Preview ring sound" onClick={() => previewRingback(region)}>
          <Play size={18} />
        </button>
      </div>
      <p className="text-xs text-muted">The ringing you hear while calling, and the ring for incoming calls. Saved on this device.</p>
    </section>
  );
}

function AudioDevices() {
  const dnd = usePhone((s) => s.dnd);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [choice, setChoice] = useState<Record<DeviceKind, string>>({ mic: getDevice("mic"), speaker: getDevice("speaker"), ringer: getDevice("ringer") });
  const [err, setErr] = useState("");
  const output = canPickOutput();

  const refresh = () => {
    navigator.mediaDevices
      ?.enumerateDevices()
      .then(setDevices)
      .catch(() => {});
  };
  useEffect(() => {
    refresh();
    navigator.mediaDevices?.addEventListener?.("devicechange", refresh);
    return () => navigator.mediaDevices?.removeEventListener?.("devicechange", refresh);
  }, []);

  const pick = (kind: DeviceKind, id: string) => {
    setDevice(kind, id);
    setChoice((c) => ({ ...c, [kind]: id }));
  };
  const mics = devices.filter((d) => d.kind === "audioinput");
  const outs = devices.filter((d) => d.kind === "audiooutput");
  const noLabels = devices.length > 0 && devices.every((d) => !d.label);

  async function allowMic() {
    setErr("");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      s.getTracks().forEach((t) => t.stop());
      refresh();
    } catch {
      setErr("Microphone access is blocked. Allow it in your browser settings.");
    }
  }

  const select = (kind: DeviceKind, label: string, list: MediaDeviceInfo[]) => (
    <div>
      <label className="label" htmlFor={`dev-${kind}`}>
        {label}
      </label>
      <select id={`dev-${kind}`} className="input" value={choice[kind]} onChange={(e) => pick(kind, e.target.value)}>
        <option value="">System default</option>
        {list.map((d, i) => (
          <option key={d.deviceId || i} value={d.deviceId}>
            {d.label || `Device ${i + 1}`}
          </option>
        ))}
      </select>
    </div>
  );

  return (
    <section className="card space-y-3 p-4">
      <div className="font-medium">Audio devices</div>
      {select("mic", "Microphone", mics)}
      {output && select("speaker", "Speaker (call audio)", outs)}
      {output && select("ringer", "Ringer (ringtone and ringback)", outs)}
      {!output && <p className="text-xs text-muted">This browser can't choose the speaker; it uses the system default.</p>}
      {noLabels && (
        <p className="text-xs text-muted">
          Device names show after you allow the microphone.{" "}
          <button className="font-medium text-accent" onClick={() => void allowMic()}>
            Allow microphone
          </button>
        </p>
      )}
      {err && <p className="text-sm text-danger">{err}</p>}
      <div className="flex items-center gap-2 border-t border-border pt-3">
        <BellOff size={18} className="text-muted" />
        <span className="flex-1">
          <span className="block font-medium">Do not disturb</span>
          <span className="block text-xs text-muted">Reject incoming calls (the caller hears busy). They show up as missed.</span>
        </span>
        <button
          role="switch"
          aria-checked={dnd}
          aria-label="Do not disturb"
          className={`btn min-h-9 px-3 text-sm ${dnd ? "bg-accent text-accent-fg" : "bg-surface-2"}`}
          onClick={() => phone.setDnd(!dnd)}
        >
          {dnd ? "On" : "Off"}
        </button>
      </div>
    </section>
  );
}
