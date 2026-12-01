import { Activity, Ban, Bell, BellOff, BookUser, Download, Hash, Info, KeyRound, BellRing, LayoutDashboard, LifeBuoy, LogOut, Mic, Music, Palette, PhoneCall, Play, ShieldCheck, ScrollText, Settings as SettingsIcon, Stethoscope, Users as UsersIcon, User as UserIcon, Vibrate } from "lucide-react";
import AppearanceSection from "../components/settings/AppearanceSection";
import TabsSection from "../components/settings/TabsSection";
import AppLockSection from "../components/settings/AppLockSection";
import ModeSection from "../components/settings/ModeSection";
import HeadsetSection from "../components/settings/HeadsetSection";
import AudioProcessingSection from "../components/settings/AudioProcessingSection";
import { type FormEvent, lazy, type ReactNode, Suspense, useEffect, useState } from "react";
import { api } from "../api";
import { haptic, hapticsEnabled, hapticsSupported, setHapticsEnabled } from "../lib/haptics";
import { canPickOutput, type DeviceKind, getDevice, micConstraints, setDevice } from "../lib/audioDevices";
import { reminderEnabled, setReminderEnabled } from "../lib/muteReminder";
import { disablePush, enablePush, pushEnabled, pushSupport } from "../lib/push";
import { phone, usePhone } from "../phone/engine";
import CameraPicker from "../components/CameraPicker";
import RingtonePicker from "../components/RingtonePicker";
import { chooseRingtone, saveRegion, useRingtones, serverDefault } from "../lib/ringtones";
import { getRingVolume, setRingVolume } from "../phone/tones";
import { useApp } from "../store";
import TotpSetup from "../components/TotpSetup";
import ChangePassword from "./ChangePassword";
import Devices from "./Devices";
import PolicyNotice from "../components/PolicyNotice";
import { SignInAnotherDevice } from "./Provision";
import { getRegion, previewRingback, REGIONS, type Region } from "../phone/tones";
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
import { type MessageKey, useT } from "../lib/i18n";
import { consumeSettingsAnchor, SETTINGS_ANCHOR_EVENT } from "../lib/settingsAnchor";
import { signOutNow } from "../lib/signOut";
import { prefersReducedMotion } from "../components/Sheet";
import UserAvatar from "../components/UserAvatar";
import { AdminBadge, NavList, SaveStatus, SettingsCard, SettingsCardSkeleton, SubPageHeader, Toggle } from "../components/settings/ui";

const Screening = lazy(() => import("./Screening"));
const About = lazy(() => import("./About"));
const Help = lazy(() => import("./Help"));

type Group = "account" | "calls" | "ringing" | "contacts" | "appearance" | "help" | "admin";
const GROUP_KEY: Record<Group, MessageKey> = {
  account: "settings.group.account",
  calls: "settings.group.calls",
  ringing: "settings.group.ringing",
  contacts: "settings.group.contacts",
  appearance: "settings.group.appearance",
  help: "settings.group.help",
  admin: "settings.group.admin",
};
const GROUPS: Group[] = ["account", "calls", "ringing", "contacts", "appearance", "help", "admin"];

export default function SettingsPage() {
  const t = useT();
  const { user, setPage, openSub, settingsSub } = useApp();
  const [confirmOut, setConfirmOut] = useState(false);
  const inCall = !!usePhone((s) => s.call && s.call.state !== "ended");
  const isAdmin = user?.role === "admin";

  /** One tap when idle; while a call is active, ask first (signing out hangs up). */
  async function signOut() {
    if (inCall && !confirmOut) {
      setConfirmOut(true);
      window.scrollTo({ top: 0 });
      return;
    }
    await signOutNow(inCall);
  }

  // Deep link from the Account page / new-sign-in banner (2FA, Devices): scroll to the card and focus it once it exists.
  useEffect(() => {
    let timer = 0;
    const go = () => {
      clearTimeout(timer);
      const id = consumeSettingsAnchor();
      if (!id) return;
      // The Devices card renders a skeleton until its data loads: retry for up to ~2 s.
      let tries = 0;
      const seek = () => {
        const el = document.getElementById(id);
        if (el) {
          el.scrollIntoView({ block: "start", behavior: prefersReducedMotion() ? "auto" : "smooth" });
          el.focus({ preventScroll: true });
        } else if (++tries < 20) timer = window.setTimeout(seek, 100);
      };
      timer = window.setTimeout(seek, 60);
    };
    go();
    window.addEventListener(SETTINGS_ANCHOR_EVENT, go); // "Review" while this group is already open
    return () => {
      clearTimeout(timer);
      window.removeEventListener(SETTINGS_ANCHOR_EVENT, go);
    };
  }, [settingsSub]);

  const toMenu = () => setPage("settings");
  const toGroup = (g: Group) => () => openSub(g);
  const sub = settingsSub;

  if (sub === "about" || sub === "guide") {
    const Sub = sub === "about" ? About : Help;
    return (
      <Suspense fallback={<p className="p-4 text-sm text-muted">{t("settings.loading")}</p>}>
        <Sub onBack={toGroup("help")} />
      </Suspense>
    );
  }
  if (sub === "password") return <PasswordPage onBack={toGroup("account")} />;
  if (sub === "screening") {
    return (
      <Page>
        <SubPageHeader title={t("settings.row.screening")} onBack={toGroup("calls")} />
        <Suspense fallback={<SettingsCardSkeleton rows={3} />}>
          <Screening />
        </Suspense>
      </Page>
    );
  }
  if (sub && (GROUPS as string[]).includes(sub) && (sub !== "admin" || isAdmin)) {
    const g = sub as Group;
    return (
      <Page>
        <SubPageHeader title={t(GROUP_KEY[g])} onBack={toMenu} />
        <GroupBody group={g} />
      </Page>
    );
  }

  const summaries: Record<Group, string> = {
    account: t("settings.sum.account"),
    calls: t("settings.sum.calls"),
    ringing: t("settings.sum.ringing"),
    contacts: t("settings.sum.contacts"),
    appearance: t("settings.sum.appearance"),
    help: t("settings.sum.help"),
    admin: t("settings.sum.admin"),
  };
  const icons: Record<Group, typeof UserIcon> = { account: ShieldCheck, calls: PhoneCall, ringing: BellRing, contacts: BookUser, appearance: Palette, help: LifeBuoy, admin: SettingsIcon };
  return (
    <Page>
      <h1 className="text-xl font-semibold">{t("settings.title")}</h1>

      <section className="card divide-y divide-border">
        <div className="row-h flex items-center gap-3 px-4 py-3">
          <UserAvatar size={40} />
          <div className="min-w-0 flex-1">
            <div className="text-sm text-muted">{t("settings.signedInAs")}</div>
            <div className="flex min-w-0 items-center gap-2 font-medium">
              <span className="truncate" title={user?.username}>{user?.username}</span>
              {user && <span className="shrink-0 rounded-full bg-surface-2 px-2 py-0.5 text-xs font-normal text-muted">{t(isAdmin ? "settings.role.admin" : "settings.role.user")}</span>}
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
      </section>

      <PolicyNotice />

      <NavList
        ordered
        rows={GROUPS.map((g) => ({
          key: g,
          icon: icons[g],
          label: t(GROUP_KEY[g]),
          summary: summaries[g],
          badge: g === "admin" ? <AdminBadge /> : undefined,
          hidden: g === "admin" && !isAdmin,
          onClick: () => openSub(g),
        }))}
      />

      <button className="btn-ghost w-full text-danger" onClick={() => void signOut()}>
        <LogOut size={18} /> {t("settings.signOut")}
      </button>
      <p className="text-center text-xs text-muted">{t("settings.tip")}</p>
    </Page>
  );
}

function Page({ children }: { children: ReactNode }) {
  return <div className="mx-auto max-w-2xl space-y-4 p-4 pb-10">{children}</div>;
}

function PasswordPage({ onBack }: { onBack: () => void }) {
  const t = useT();
  const [done, setDone] = useState(false);
  return (
    <Page>
      <SubPageHeader title={t("settings.row.password")} onBack={onBack} />
      <SettingsCard title={t("settings.row.password")} icon={KeyRound}>
        {done ? <SaveStatus msg={{ ok: true, text: t("settings.passwordChanged") }} /> : <ChangePassword onDone={() => setDone(true)} />}
      </SettingsCard>
    </Page>
  );
}

/** The cards and rows of one Settings group. Rows open full pages; cards apply instantly. */
function GroupBody({ group }: { group: Group }) {
  const t = useT();
  const { setPage, openSub } = useApp();
  switch (group) {
    case "account":
      return (
        <>
          <NavList
            rows={[
              { key: "password", icon: KeyRound, label: t("settings.row.password"), onClick: () => openSub("password") },
              { key: "account", icon: UserIcon, label: t("account.title"), onClick: () => setPage("account") },
            ]}
          />
          <TotpSetup />
          <Devices
            footer={
              <>
                <SignInAnotherDevice />
                <AccountActions />
              </>
            }
          />
        </>
      );
    case "calls":
      return (
        <>
          <NavList
            rows={[
              { key: "screening", icon: Ban, label: t("settings.row.screening"), onClick: () => openSub("screening") },
              { key: "features", icon: Hash, label: t("features.title"), onClick: () => setPage("features") },
            ]}
          />
          <DoNotDisturb />
          <AudioDevices />
          <AudioProcessingSection />
          <HeadsetSection />
          <InCallSection />
          <SpeedDialSection />
          <HistorySection />
        </>
      );
    case "ringing":
      return (
        <>
          <Notifications />
          <RingtoneSection />
          <RingingSection />
          <IntercomSection />
          <PagingSection />
          {hapticsSupported() && <HapticsToggle />}
        </>
      );
    case "contacts":
      return (
        <>
          <AddressBooksSection />
          <DirectorySection />
        </>
      );
    case "appearance":
      return (
        <>
          <AppearanceSection />
          <TabsSection />
          <LanguageSection />
          <ModeSection />
          <AppLockSection />
        </>
      );
    case "help":
      return (
        <NavList
          rows={[
            { key: "about", icon: Info, label: t("about.title"), onClick: () => openSub("about") },
            { key: "status", icon: Activity, label: t("settings.row.status"), onClick: () => setPage("status") },
            { key: "diag", icon: Stethoscope, label: t("settings.row.diag"), onClick: () => setPage("diag") },
            { key: "help", icon: LifeBuoy, label: t("help.title"), onClick: () => openSub("guide") },
          ]}
        />
      );
    case "admin":
      return (
        <>
          <NavList
            rows={[
              { key: "directory", icon: BookUser, label: t("directory.admin.title"), onClick: () => setPage("directory") },
              { key: "adminboard", icon: LayoutDashboard, label: t("board.title"), onClick: () => setPage("adminboard") },
              { key: "logs", icon: ScrollText, label: t("settings.row.logs"), onClick: () => setPage("logs") },
              { key: "adminsettings", icon: SettingsIcon, label: t("settings.row.adminsettings"), onClick: () => setPage("adminsettings") },
              { key: "users", icon: UsersIcon, label: t("settings.row.users"), onClick: () => setPage("users") },
            ]}
          />
          <Backup />
        </>
      );
  }
}

function AccountActions() {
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
      setMsg({ ok: true, text: t("settings.others.done") });
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    }
  }

  return (
    <>
      {!asking ? (
        <button className="btn-ghost w-full" onClick={() => setAsking(true)}>
          {t("settings.others.button")}
        </button>
      ) : (
        <div className="space-y-2 rounded-lg bg-surface-2 p-3">
          <p className="text-sm">{t("settings.others.confirm")}</p>
          <div className="flex gap-2">
            <button className="btn-primary min-h-9 px-3 text-sm" onClick={() => void signOutOthers()}>
              {t("settings.others.yes")}
            </button>
            <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setAsking(false)}>
              {t("shell.common.cancel")}
            </button>
          </div>
        </div>
      )}
      {oidc && (
        <a href={apiUrl("/api/auth/oidc/connect")} className="btn-ghost block w-full text-center">
          {t("settings.sso.connect", { name: oidc.label })}
        </a>
      )}
      <SaveStatus msg={msg} />
    </>
  );
}

function Backup() {
  const t = useT();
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
    if (f.passphrase !== f.confirm) return setMsg({ ok: false, text: t("settings.backup.mismatch") });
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
          return setMsg({ ok: false, text: t("settings.backup.needTotp") });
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
      setMsg({ ok: true, text: t("settings.backup.done") });
      setF({ password: "", totp: "", passphrase: "", confirm: "" });
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <SettingsCard
      title={t("settings.backup.title")}
      icon={Download}
      help={!open ? t("settings.backup.help") : undefined}
      action={
        !open ? (
          <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setOpen(true)}>
            {t("settings.backup.start")}
          </button>
        ) : undefined
      }
    >
      {open && mode === "cli" && (
        <div className="space-y-2 text-sm">
          <p className="text-muted">{t("settings.backup.cli")}</p>
          <code dir="ltr" className="block rounded-xl bg-surface-2 p-3 text-start text-xs break-all select-all">docker exec dialdeck python -m backend.cli backup --passphrase …</code>
        </div>
      )}
      {open && mode === "form" && (
        <form onSubmit={submit} className="space-y-3">
          <div>
            <label className="label" htmlFor="bk-pw">
              {t("settings.backup.password")}
            </label>
            <input id="bk-pw" className="input" type="password" autoComplete="current-password" value={f.password} onChange={(e) => up("password", e.target.value)} required />
          </div>
          {needTotp && (
            <div>
              <label className="label" htmlFor="bk-totp">
                {t("settings.backup.totp")}
              </label>
              <input id="bk-totp" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} value={f.totp} onChange={(e) => up("totp", e.target.value)} required />
            </div>
          )}
          <div>
            <label className="label" htmlFor="bk-pass">
              {t("settings.backup.passphrase")}
            </label>
            <input id="bk-pass" className="input" type="password" autoComplete="new-password" minLength={12} value={f.passphrase} onChange={(e) => up("passphrase", e.target.value)} required />
          </div>
          <div>
            <label className="label" htmlFor="bk-confirm">
              {t("settings.backup.confirm")}
            </label>
            <input id="bk-confirm" className="input" type="password" autoComplete="new-password" minLength={12} value={f.confirm} onChange={(e) => up("confirm", e.target.value)} required />
          </div>
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy}>
              {busy ? t("settings.backup.preparing") : t("settings.backup.download")}
            </button>
            <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>
              {t("shell.common.cancel")}
            </button>
          </div>
        </form>
      )}
      <SaveStatus msg={msg} />
    </SettingsCard>
  );
}

function Notifications() {
  const t = useT();
  const support = pushSupport();
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    void pushEnabled().then(setOn);
  }, []);

  async function toggle() {
    setBusy(true);
    setMsg(null);
    try {
      if (on) await disablePush();
      else await enablePush();
      setOn(await pushEnabled());
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  const help =
    (support === "ok" && t("settings.notif.help.ok")) ||
    (support === "ios-install" && t("settings.notif.help.ios")) ||
    (support === "insecure" && t("settings.notif.help.insecure")) ||
    (support === "unsupported" && t("settings.notif.help.unsupported")) ||
    undefined;

  return (
    <SettingsCard title={t("settings.notif.title")} icon={Bell} help={help}>
      {support === "ok" && <Toggle label={t("settings.notif.title")} checked={on} disabled={busy} onChange={() => void toggle()} />}
      {on && (
        <button
          className="text-sm font-medium text-accent"
          onClick={() =>
            api
              .post<{ delivered: number }>("/api/push/test")
              .then((r) => setMsg({ ok: true, text: t("settings.notif.sent", { n: r.delivered }) }))
              .catch((e) => setMsg({ ok: false, text: e.message }))
          }
        >
          {t("settings.notif.test")}
        </button>
      )}
      <SaveStatus msg={msg} />
    </SettingsCard>
  );
}

function RingtoneSection() {
  const t = useT();
  const { choice } = useRingtones();
  const [vol, setVol] = useState(getRingVolume());
  const [region, setR] = useState<Region>(getRegion());
  const [err, setErr] = useState("");
  return (
    <SettingsCard title={t("settings.ringtone.title")} icon={Music}>
      <RingtonePicker
        value={choice}
        onChange={(id) => {
          setErr("");
          chooseRingtone(id).catch((e) => setErr((e as Error).message));
        }}
        noneLabel={t("settings.ringtone.default")}
        defaultId={serverDefault()}
      />
      <div>
        <label className="label" htmlFor="ring-volume">
          {t("settings.ringtone.volume")}
        </label>
        <input
          id="ring-volume"
          type="range"
          min={10}
          max={100}
          step={5}
          className="w-full"
          aria-label={t("settings.ringtone.volume")}
          value={Math.round(vol * 100)}
          onChange={(e) => {
            const v = Number(e.target.value) / 100;
            setVol(v);
            setRingVolume(v);
          }}
        />
        <p className="text-xs text-muted">{t("settings.ringtone.volumeHelp")}</p>
      </div>
      <div>
        <label className="label" htmlFor="region">
          {t("settings.ringback.label")}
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
          <button className="btn-ghost shrink-0" aria-label={t("settings.ringback.preview")} onClick={() => previewRingback(region)}>
            <Play size={18} />
          </button>
        </div>
        <p className="mt-1 text-xs text-muted">{t("settings.ringback.help")}</p>
      </div>
      <SaveStatus msg={err ? { ok: false, text: err } : null} />
    </SettingsCard>
  );
}

/** Device test: a live level for the chosen microphone (only outside calls; in a call the meter is on the call screen). */
function MicTest() {
  const t = useT();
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
      setErr(t("settings.mic.openFailed"));
    }
  };
  return (
    <div>
      <div className="flex items-center gap-3">
        <button className="btn min-h-9 bg-surface-2 px-3 text-sm" onClick={() => (stream ? setStream(null) : void start())}>
          {stream ? t("settings.mic.stop") : t("settings.mic.test")}
        </button>
        <div role="meter" aria-label={t("settings.mic.level")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2">
          <div className="h-full rounded-full bg-accent transition-[width] duration-100" style={{ width: `${pct}%` }} />
        </div>
      </div>
      <SaveStatus msg={err ? { ok: false, text: err } : null} />
    </div>
  );
}

function MuteReminderToggle() {
  const t = useT();
  const [on, setOn] = useState(reminderEnabled());
  return (
    <Toggle
      label={t("settings.muteReminder")}
      help={t("settings.muteReminder.help")}
      ariaLabel={t("settings.muteReminder")}
      checked={on}
      onChange={(v) => {
        setOn(v);
        setReminderEnabled(v);
      }}
    />
  );
}

function AudioDevices() {
  const t = useT();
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
      setErr(t("settings.mic.blocked"));
    }
  }

  const select = (kind: DeviceKind, label: string, list: MediaDeviceInfo[]) => (
    <div>
      <label className="label" htmlFor={`dev-${kind}`}>
        {label}
      </label>
      <select id={`dev-${kind}`} className="input" value={choice[kind]} onChange={(e) => pick(kind, e.target.value)}>
        <option value="">{t("settings.audio.systemDefault")}</option>
        {list.map((d, i) => (
          <option key={d.deviceId || i} value={d.deviceId}>
            {d.label || t("settings.audio.device", { n: i + 1 })}
          </option>
        ))}
      </select>
    </div>
  );

  return (
    <SettingsCard title={t("settings.audio.title")} icon={Mic}>
      {select("mic", t("settings.audio.mic"), mics)}
      {output && select("speaker", t("settings.audio.speaker"), outs)}
      {output && select("ringer", t("settings.audio.ringer"), outs)}
      {!output && <p className="text-xs text-muted">{t("settings.audio.noOutput")}</p>}
      {noLabels && (
        <p className="text-xs text-muted">
          {t("settings.audio.noLabels")}{" "}
          <button className="font-medium text-accent" onClick={() => void allowMic()}>
            {t("settings.audio.allowMic")}
          </button>
        </p>
      )}
      <SaveStatus msg={err ? { ok: false, text: err } : null} />
      <MicTest />
      <MuteReminderToggle />
      <CameraPicker />
    </SettingsCard>
  );
}

function DoNotDisturb() {
  const t = useT();
  const dnd = usePhone((s) => s.dnd);
  return (
    <SettingsCard title={t("settings.dnd.title")} icon={BellOff}>
      <Toggle label={t("settings.dnd.title")} help={t("settings.dnd.help")} ariaLabel={t("settings.dnd.title")} asSwitch checked={dnd} onChange={(v) => phone.setDnd(v)} />
    </SettingsCard>
  );
}

function HapticsToggle() {
  const t = useT();
  const [on, setOn] = useState(hapticsEnabled());
  return (
    <SettingsCard title={t("settings.haptics.title")} icon={Vibrate}>
      <Toggle
        id="haptics-toggle"
        label={t("settings.haptics.title")}
        help={t("settings.haptics.help")}
        asSwitch
        checked={on}
        onChange={(v) => {
          setHapticsEnabled(v);
          setOn(v);
          if (v) haptic("tap");
        }}
      />
    </SettingsCard>
  );
}
