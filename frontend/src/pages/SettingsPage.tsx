import { Activity, LayoutDashboard, Ban, Bell, BookUser, BellOff, ChevronRight, Download, Hash, Info, KeyRound, LifeBuoy, LogOut, Play, ScrollText, ShieldCheck, Stethoscope, Settings as SettingsIcon, Users as UsersIcon, User as UserIcon } from "lucide-react";
import AppearanceSection from "../components/settings/AppearanceSection";
import TabsSection from "../components/settings/TabsSection";
import AppLockSection from "../components/settings/AppLockSection";
import ModeSection from "../components/settings/ModeSection";
import HeadsetSection from "../components/settings/HeadsetSection";
import AudioProcessingSection from "../components/settings/AudioProcessingSection";
import { type FormEvent, Fragment, lazy, Suspense, useEffect, useState } from "react";
import { api } from "../api";
import { haptic, hapticsEnabled, hapticsSupported, setHapticsEnabled } from "../lib/haptics";
import { canPickOutput, type DeviceKind, getDevice, micConstraints, setDevice } from "../lib/audioDevices";
import { reminderEnabled, setReminderEnabled } from "../lib/muteReminder";
import { disablePush, enablePush, pushEnabled, pushSupport } from "../lib/push";
import { phone, usePhone } from "../phone/engine";
import CameraPicker from "../components/CameraPicker";
import RingtonePicker from "../components/RingtonePicker";
import { chooseRingtone, saveRegion, useRingtones, serverDefault } from "../lib/ringtones";
import { getRegion, getRingVolume, previewRingback, REGIONS, type Region, setRingVolume } from "../phone/tones";
import { useApp } from "../store";
import TotpSetup from "../components/TotpSetup";
import ChangePassword from "./ChangePassword";
import Devices from "./Devices";
import PolicyNotice from "../components/PolicyNotice";
import { SignInAnotherDevice } from "./Provision";
import { apiUrl } from "../lib/base";
import HistorySection from "../components/settings/HistorySection";
import InCallSection from "../components/settings/InCallSection";
import LanguageSection from "../components/settings/LanguageSection";
import AddressBooksSection from "../components/settings/AddressBooksSection";
import RingingSection from "../components/settings/RingingSection";
import SpeedDialSection from "../components/settings/SpeedDialSection";
import IntercomSection from "../components/settings/IntercomSection";
import PagingSection from "../components/settings/PagingSection";
import DirectorySection from "../components/settings/DirectorySection";
import { getLanguage, useT } from "../lib/i18n";
import { consumeSettingsAnchor } from "../lib/settingsAnchor";
import { signOutNow } from "../lib/signOut";
import { prefersReducedMotion } from "../components/Sheet";
import UserAvatar from "../components/UserAvatar";

const Screening = lazy(() => import("./Screening"));
const About = lazy(() => import("./About"));
const Help = lazy(() => import("./Help"));

export default function SettingsPage() {
  const t = useT();
  const { user, setPage } = useApp();
  const [pw, setPw] = useState(false);
  const [pwDone, setPwDone] = useState(false);
  const [screening, setScreening] = useState(false);
  const [view, setView] = useState<"about" | "help" | null>(null);
  const [confirmOut, setConfirmOut] = useState(false);
  const inCall = !!usePhone((s) => s.call && s.call.state !== "ended");

  /** One tap when idle; while a call is active, ask first (signing out hangs up). */
  async function signOut() {
    if (inCall && !confirmOut) {
      setConfirmOut(true);
      window.scrollTo({ top: 0 });
      return;
    }
    await signOutNow(inCall);
  }

  // Deep link from the Account page (2FA / Devices): scroll to the section and focus it once Settings has rendered.
  useEffect(() => {
    const id = consumeSettingsAnchor();
    if (!id) return;
    // Some sections (Devices) render nothing until their data loads: retry for up to ~2 s.
    let tries = 0;
    let timer = 0;
    const seek = () => {
      const el = document.getElementById(id);
      if (el) {
        el.scrollIntoView({ block: "start", behavior: prefersReducedMotion() ? "auto" : "smooth" });
        el.focus({ preventScroll: true });
      } else if (++tries < 20) timer = window.setTimeout(seek, 100);
    };
    timer = window.setTimeout(seek, 60);
    return () => clearTimeout(timer);
  }, []);

  if (view) {
    const Sub = view === "about" ? About : Help;
    return (
      <Suspense fallback={<p className="p-4 text-sm text-muted">{t("about.components.loading")}</p>}>
        <Sub onBack={() => setView(null)} />
      </Suspense>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4">
      <h1 className="text-xl font-semibold">{t("settings.title")}</h1>

      <section className="card divide-y divide-border">
        <div className="row-h flex items-center gap-3 px-4 py-3">
          <UserAvatar size={40} />
          <div className="min-w-0 flex-1">
            <div className="text-sm text-muted">{t("settings.signedInAs")}</div>
            <div className="flex min-w-0 items-baseline gap-1 font-medium">
              <span className="truncate" title={user?.username}>{user?.username}</span>
              <span className="shrink-0 text-sm text-muted">· {user?.role}</span>
            </div>
          </div>
          <button className="btn-ghost min-h-11 shrink-0 px-3 text-danger" aria-label={t("settings.signOutAria")} onClick={() => void signOut()}>
            <LogOut size={18} /> <span className="max-[360px]:hidden">{t("settings.signOut")}</span>
          </button>
        </div>
        {confirmOut && inCall && (
          <div role="alertdialog" aria-label={t("settings.signOutCall")} className="space-y-2 bg-surface-2 px-4 py-3">
            <p className="text-sm">{t("settings.signOutCall")}</p>
            <div className="flex gap-2">
              <button className="btn-danger min-h-11 flex-1 text-sm" onClick={() => void signOut()}>
                {t("settings.signOutConfirm")}
              </button>
              <button className="btn-ghost min-h-11 flex-1 text-sm" onClick={() => setConfirmOut(false)}>
                {t("settings.signOutCancel")}
              </button>
            </div>
          </div>
        )}
        {/* Sorted by label at render time, in the UI language: new rows land in place automatically. */}
        {[
          {
            key: "screening", icon: Ban, label: "Call screening", onClick: () => setScreening(!screening),
            panel: screening && (
              <Suspense fallback={<p className="p-4 text-sm text-muted">Loading…</p>}>
                <Screening />
              </Suspense>
            ),
          },
          {
            key: "account", icon: UserIcon, label: t("account.title"), onClick: () => setPage("account"),
          },
          {
            key: "password", icon: KeyRound, label: "Change password", onClick: () => setPw(!pw),
            panel: (
              <>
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
              </>
            ),
          },
          { key: "features", icon: Hash, label: t("features.title"), onClick: () => setPage("features") },
          { key: "status", icon: Activity, label: "Connection status", onClick: () => setPage("status") },
          { key: "diag", icon: Stethoscope, label: "Diagnostics", onClick: () => setPage("diag") },
          { key: "about", icon: Info, label: t("about.title"), onClick: () => setView("about") },
          { key: "help", icon: LifeBuoy, label: t("help.title"), onClick: () => setView("help") },
          { key: "logs", admin: true, icon: ScrollText, label: "Logs", onClick: () => setPage("logs") },
          { key: "adminsettings", admin: true, icon: SettingsIcon, label: "Server settings (admin)", onClick: () => setPage("adminsettings") },
          { key: "users", admin: true, icon: UsersIcon, label: "Users", onClick: () => setPage("users") },
          { key: "adminboard", admin: true, icon: LayoutDashboard, label: t("board.title"), onClick: () => setPage("adminboard") },
          { key: "directory", admin: true, icon: BookUser, label: t("directory.admin.title"), onClick: () => setPage("directory") },
        ]
          .filter((r) => !r.admin || user?.role === "admin")
          .sort((a, b) => a.label.localeCompare(b.label, getLanguage(), { sensitivity: "base" }))
          .map((r) => (
            <Fragment key={r.key}>
              <Row icon={r.icon} label={r.label} onClick={r.onClick} />
              {r.panel}
            </Fragment>
          ))}
      </section>

      <PolicyNotice />
      <AccountSecurity />
      <Devices />
      <SignInAnotherDevice />
      {user?.role === "admin" && <Backup />}
      <Notifications />
      <LanguageSection />
      <section className="card">
        <AddressBooksSection />
      </section>
      <DirectorySection />
      <RingtoneSection />
      <RingSounds />
      <RingingSection />
      <SpeedDialSection />
      <IntercomSection />
      <HeadsetSection />
      <InCallSection />
      <HistorySection />
      <PagingSection />
      <AudioDevices />
      <AudioProcessingSection />

      <AppearanceSection />
      <TabsSection />
      <ModeSection />
      <AppLockSection />

      {hapticsSupported() && <HapticsToggle />}

      <button className="btn-ghost w-full text-danger" onClick={() => void signOut()}>
        <LogOut size={18} /> {t("settings.signOut")}
      </button>
      <p className="text-center text-xs text-muted">
        Tip: add DialDeck to your home screen for a full-screen phone. Keep the app open to receive calls.
      </p>
    </div>
  );
}

function Row({ icon: Icon, label, onClick }: { icon: typeof KeyRound; label: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="row-h flex w-full items-center gap-3 px-4 text-start active:bg-surface-2">
      <Icon size={18} className="text-muted" />
      <span className="flex-1">{label}</span>
      <ChevronRight size={18} className="text-muted rtl:-scale-x-100" />
    </button>
  );
}

function AccountSecurity() {
  const t = useT();
  const [oidc, setOidc] = useState<{ enabled: boolean; label: string } | null>(null);
  const [asking, setAsking] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    api
      .get<{ oidc?: { enabled: boolean; label: string } }>("/api/auth/hint")
      .then((r) => r.oidc?.enabled && setOidc(r.oidc))
      .catch(() => {});
  }, []);

  async function signOutOthers() {
    setAsking(false);
    try {
      await api.post("/api/auth/logout-others");
      void phone.refreshAllLines(); // the server rotated this account's web credentials
      setMsg({ ok: true, text: "Signed out of all your other devices." });
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    }
  }

  return (
    <>
      <section className="card space-y-3 p-4">
        <div className="flex items-center gap-2 font-medium">
          <ShieldCheck size={18} className="text-muted" /> Account security
        </div>
        {!asking ? (
          <button className="btn-ghost w-full" onClick={() => setAsking(true)}>
            Sign out other devices
          </button>
        ) : (
          <div className="space-y-2 rounded-lg bg-surface-2 p-3">
            <p className="text-sm">Sign out everywhere except this device? Other phones and browsers will need to sign in again.</p>
            <div className="flex gap-2">
              <button className="btn-primary min-h-9 px-3 text-sm" onClick={() => void signOutOthers()}>
                Sign out others
              </button>
              <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setAsking(false)}>
                Cancel
              </button>
            </div>
          </div>
        )}
        {oidc && (
          <a href={apiUrl("/api/auth/oidc/connect")} className="btn-ghost block w-full text-center">
            Connect single sign-on ({oidc.label})
          </a>
        )}
        {msg && <p className={`text-sm ${msg.ok ? "text-ok" : "text-danger"}`}>{msg.text}</p>}
      </section>
      <section id="settings-twofa" tabIndex={-1} aria-label={t("settings.twoFactor")} className="scroll-mt-4 space-y-2 outline-none">
        <h2 className="px-1 text-sm font-medium text-muted">{t("settings.twoFactor")}</h2>
        <TotpSetup />
      </section>
    </>
  );
}

function Backup() {
  const [mode, setMode] = useState<"form" | "cli">("form");
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ password: "", totp: "", passphrase: "", confirm: "" });
  const [needTotp, setNeedTotp] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const up = (k: keyof typeof f, v: string) => setF((s) => ({ ...s, [k]: v }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (f.passphrase !== f.confirm) return setMsg({ ok: false, text: "The passphrases don't match." });
    setBusy(true);
    try {
      const res = await fetch(apiUrl("/api/admin/backup"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: f.password, totp: f.totp || undefined, passphrase: f.passphrase }),
      });
      if (res.status === 404) {
        setMode("cli"); // HTTP backup is disabled on this server
        return;
      }
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        if (data.detail === "totp_required") {
          setNeedTotp(true);
          return setMsg({ ok: false, text: "Enter the code from your authenticator app." });
        }
        return setMsg({ ok: false, text: typeof data.detail === "string" ? data.detail : res.statusText });
      }
      const name = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "dialdeck-backup.tar.gz.enc";
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      setMsg({ ok: true, text: "Backup downloaded. Keep the passphrase safe: without it the archive can't be restored." });
      setF({ password: "", totp: "", passphrase: "", confirm: "" });
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card space-y-3 p-4">
      <div className="flex items-center gap-2">
        <Download size={18} className="text-muted" />
        <span className="flex-1 font-medium">Backup</span>
        {!open && (
          <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setOpen(true)}>
            Back up
          </button>
        )}
      </div>
      {!open && <p className="text-xs text-muted">Download an encrypted copy of your accounts, users and settings.</p>}
      {open && mode === "cli" && (
        <div className="space-y-2 text-sm">
          <p className="text-muted">Downloading backups from the browser is turned off on this server (the archive contains the master secret). Run this on the server instead:</p>
          <code className="block rounded-xl bg-surface-2 p-3 text-xs break-all select-all">docker exec dialdeck python -m backend.cli backup --passphrase …</code>
        </div>
      )}
      {open && mode === "form" && (
        <form onSubmit={submit} className="space-y-3">
          <div>
            <label className="label" htmlFor="bk-pw">
              Your password
            </label>
            <input id="bk-pw" className="input" type="password" autoComplete="current-password" value={f.password} onChange={(e) => up("password", e.target.value)} required />
          </div>
          {needTotp && (
            <div>
              <label className="label" htmlFor="bk-totp">
                Authenticator code
              </label>
              <input id="bk-totp" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} value={f.totp} onChange={(e) => up("totp", e.target.value)} required />
            </div>
          )}
          <div>
            <label className="label" htmlFor="bk-pass">
              Backup passphrase (12+ characters)
            </label>
            <input id="bk-pass" className="input" type="password" autoComplete="new-password" minLength={12} value={f.passphrase} onChange={(e) => up("passphrase", e.target.value)} required />
          </div>
          <div>
            <label className="label" htmlFor="bk-confirm">
              Confirm passphrase
            </label>
            <input id="bk-confirm" className="input" type="password" autoComplete="new-password" minLength={12} value={f.confirm} onChange={(e) => up("confirm", e.target.value)} required />
          </div>
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy}>
              {busy ? "Preparing…" : "Download backup"}
            </button>
            <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {msg && <p className={`text-sm ${msg.ok ? "text-ok" : "text-danger"}`}>{msg.text}</p>}
    </section>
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
            void saveRegion(r);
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
      <p className="text-xs text-muted">The ringing you hear while calling (regional tone). Synced to your account.</p>
    </section>
  );
}

function RingtoneSection() {
  const { choice } = useRingtones();
  const [vol, setVol] = useState(getRingVolume());
  const [err, setErr] = useState("");
  return (
    <section className="card space-y-3 p-4">
      <div className="font-medium">Ringtone</div>
      <RingtonePicker
        value={choice}
        onChange={(id) => {
          setErr("");
          chooseRingtone(id).catch((e) => setErr((e as Error).message));
        }}
        noneLabel="Default"
        defaultId={serverDefault()}
      />
      <div>
        <label className="label" htmlFor="ring-volume">
          Ring volume
        </label>
        <input
          id="ring-volume"
          type="range"
          min={10}
          max={100}
          step={5}
          className="w-full"
          aria-label="Ring volume"
          value={Math.round(vol * 100)}
          onChange={(e) => {
            const v = Number(e.target.value) / 100;
            setVol(v);
            setRingVolume(v);
          }}
        />
        <p className="text-xs text-muted">Separate from call volume. Saved on this device. The ring plays on the Ringer device below.</p>
      </div>
      {err && <p className="text-sm text-danger">{err}</p>}
    </section>
  );
}

/** Device test: a live level for the chosen microphone (only outside calls; in a call the meter is on the call screen). */
function MicTest() {
  const inCall = usePhone((s) => !!s.call);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [pct, setPct] = useState(0);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!stream) return;
    let ctx: AudioContext | null = null;
    let timer = 0;
    try {
      const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      ctx = new AC();
      const an = ctx.createAnalyser();
      an.fftSize = 512;
      ctx.createMediaStreamSource(stream).connect(an);
      const buf = new Float32Array(an.fftSize);
      timer = window.setInterval(() => {
        an.getFloatTimeDomainData(buf);
        let sum = 0;
        for (const v of buf) sum += v * v;
        setPct(Math.min(100, Math.round(Math.sqrt(Math.sqrt(sum / buf.length)) * 140)));
      }, 100);
    } catch {
      /* no WebAudio */
    }
    return () => {
      clearInterval(timer);
      stream.getTracks().forEach((t) => t.stop());
      void ctx?.close().catch(() => {});
      setPct(0);
    };
  }, [stream]);
  useEffect(() => () => setStream(null), []);
  if (inCall) return null;
  const start = async () => {
    setErr("");
    try {
      setStream(await navigator.mediaDevices.getUserMedia(micConstraints()));
    } catch {
      setErr("Couldn't open the microphone.");
    }
  };
  return (
    <div>
      <div className="flex items-center gap-3">
        <button className="btn min-h-9 bg-surface-2 px-3 text-sm" onClick={() => (stream ? setStream(null) : void start())}>
          {stream ? "Stop test" : "Test microphone"}
        </button>
        <div role="meter" aria-label="Test microphone level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2">
          <div className="h-full rounded-full bg-accent transition-[width] duration-100" style={{ width: `${pct}%` }} />
        </div>
      </div>
      {err && <p className="mt-1 text-sm text-danger">{err}</p>}
    </div>
  );
}

function MuteReminderToggle() {
  const [on, setOn] = useState(reminderEnabled());
  return (
    <label className="flex items-center justify-between gap-3">
      <span>
        <span className="block font-medium">Muted reminder</span>
        <span className="block text-xs text-muted">Offer to unmute when you speak while muted. Analysed on this device only.</span>
      </span>
      <input
        type="checkbox"
        aria-label="Muted reminder"
        checked={on}
        onChange={(e) => {
          setOn(e.target.checked);
          setReminderEnabled(e.target.checked);
        }}
      />
    </label>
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
      <MicTest />
      <MuteReminderToggle />
      <CameraPicker />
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

function HapticsToggle() {
  const [on, setOn] = useState(hapticsEnabled());
  return (
    <section className="card flex items-center justify-between gap-3 p-4">
      <label htmlFor="haptics-toggle" className="font-medium">
        Haptics
        <span className="block text-sm font-normal text-muted">Short vibrations on keypad taps, answer and hang-up.</span>
      </label>
      <input
        id="haptics-toggle"
        type="checkbox"
        role="switch"
        className="h-6 w-6 shrink-0 accent-[var(--color-accent)]"
        checked={on}
        onChange={(e) => {
          setHapticsEnabled(e.target.checked);
          setOn(e.target.checked);
          if (e.target.checked) haptic("tap");
        }}
      />
    </section>
  );
}
