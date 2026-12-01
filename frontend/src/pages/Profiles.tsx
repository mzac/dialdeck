import { LineColorPicker } from "../components/LineChip";
import DialRulesEditor from "../components/DialRulesEditor";
import StatusBadge, { type Status } from "../components/StatusBadge";
import TemplatePicker from "../components/TemplatePicker";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronLeft, Eye, EyeOff, Link2, Loader2, Plus, SlidersHorizontal, Star } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { absUrl } from "../lib/base";
import { api, type Codec, type Profile } from "../api";
import { humanSipError, humanTransportError } from "../lib/sipErrors";
import { findPreset, PRESETS } from "../lib/presets";
import { canVideo } from "../lib/videoDevices";
import { type MessageKey, tRich, useT } from "../lib/i18n";
import Ltr from "../components/Ltr";
import HelpTip from "../components/HelpTip";
import { startDemo } from "../phone/demo";
import { type LineAlertMode } from "../lib/alertInfo";
import { type PrivacyMode, setLineAlertMode, setLinePrivacyMode } from "../lib/intercom";
import { phone } from "../phone/engine";
import { useApp } from "../store";

const CODECS: { id: Codec; label: MessageKey }[] = [
  { id: "ulaw", label: "settings.profile.codec.ulaw" },
  { id: "alaw", label: "settings.profile.codec.alaw" },
  { id: "g722", label: "settings.profile.codec.g722" },
  { id: "opus", label: "settings.profile.codec.opus" },
];

/** The API also reports needs_password (saved password can't be decrypted); api.ts doesn't know it yet. */
export type ProfileEx = Profile & { needs_password?: boolean; /** an admin shared this line with you: read-only */ shared?: boolean };

type Registration = { upstream: string; detail?: string };
type Phase = "form" | "verifying" | "ok" | "rejected" | "unreachable" | "unknown";

function upstreamLabel(s: string | undefined, t: ReturnType<typeof useT>): { text: string; status: Status } {
  if (!s) return { text: t("settings.profile.st.unknown"), status: "offline" };
  if (s === "Registered") return { text: t("settings.profile.st.registered"), status: "registered" };
  if (s === "Rejected") return { text: t("settings.profile.st.rejected"), status: "failing" };
  if (s === "Not configured") return { text: t("settings.profile.st.disabled"), status: "offline" };
  return { text: s, status: "ringing" };
}

export default function Profiles() {
  const t = useT();
  const { profiles, status, activeProfileId, setActiveProfile, loadProfiles, loadStatus } = useApp();
  const [editing, setEditing] = useState<ProfileEx | "new" | null>(() => {
    if (!useApp.getState().openNewProfile) return null;
    useApp.setState({ openNewProfile: false });
    return "new";
  });

  if (editing) {
    return (
      <ProfileForm
        profile={editing === "new" ? null : editing}
        focusPassword={editing !== "new" && !!editing.needs_password}
        onClose={async () => {
          setEditing(null);
          await loadProfiles();
          window.setTimeout(loadStatus, 1500);
        }}
      />
    );
  }

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-xl font-semibold">{t("settings.profile.title")}</h1>
        <div className="flex items-center gap-2">
          <TemplatePicker onAdded={() => void loadProfiles().then(() => window.setTimeout(loadStatus, 1500))} />
          <button className="btn-primary min-h-10 px-3 text-sm" onClick={() => setEditing("new")}>
            <Plus size={18} aria-hidden="true" /> {t("settings.profile.add")}
          </button>
        </div>
      </div>
      {profiles.length === 0 && (
        <p className="card p-6 text-center text-muted">
          {t("settings.profile.empty")}
          <span className="mt-3 block text-sm">{t("onboarding.demo.hint")}</span>
          <button type="button" className="btn-ghost mt-2 min-h-10 px-3 text-sm" onClick={startDemo}>
            {t("onboarding.demo.try")}
          </button>
        </p>
      )}
      <ul className="space-y-3">
        {(profiles as ProfileEx[]).map((p) => {
          const st = p.needs_password
            ? { text: t("settings.profile.st.reenter"), status: "failing" as Status }
            : upstreamLabel(status?.profiles.find((s) => s.id === p.id)?.upstream, t);
          const active = p.id === activeProfileId;
          return (
            <li key={p.id} className={`card p-4 ${active ? "border-accent" : ""}`}>
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-semibold">{p.label}</span>
                    {p.is_default && <Star size={14} className="shrink-0 fill-warn text-warn" aria-label={t("settings.profile.default")} />}
                  </div>
                  {p.shared ? (
                    <div className="text-sm text-muted">{t("shares.badge")}</div>
                  ) : (
                    <div className="truncate text-sm text-muted">
                      {p.username}@{p.domain || p.server_host}
                    </div>
                  )}
                  <StatusBadge status={st.status} label={st.text} className="mt-2" />
                  {p.shared && <p className="mt-2 text-xs text-muted">{t("shares.hint")}</p>}
                  {p.needs_password && (
                    <p className="mt-2 text-xs text-danger">{t("settings.profile.needsPassword")}</p>
                  )}
                </div>
                <div className="flex shrink-0 flex-col gap-2">
                  {!p.shared && (
                    <button className="btn-ghost min-h-9 px-3 text-sm" aria-label={t("settings.profile.editNamed", { name: p.label })} onClick={() => setEditing(p)}>
                      {t("settings.profile.edit")}
                    </button>
                  )}
                  {p.is_enabled && !active && (
                    <button className="btn-ghost min-h-9 px-3 text-sm" aria-label={t("settings.profile.useNamed", { name: p.label })} onClick={() => setActiveProfile(p.id)}>
                      {t("settings.profile.use")}
                    </button>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
      <ClickToCall />
    </div>
  );
}

function ClickToCall() {
  const t = useT();
  const [done, setDone] = useState("");
  const canRegister = typeof navigator.registerProtocolHandler === "function";
  const link = absUrl("/?dial=NUMBER");
  function register() {
    try {
      navigator.registerProtocolHandler("tel", absUrl("/?dial=%s"));
      setDone(t("settings.profile.c2c.requested"));
    } catch (e) {
      setDone(t("settings.profile.c2c.refused", { error: (e as Error).message }));
    }
  }
  return (
    <section className="card mt-6 space-y-2 p-4 text-sm">
      <div className="flex items-center gap-2 font-semibold">
        <Link2 size={16} className="text-accent" aria-hidden="true" /> {t("settings.profile.c2c.title")}
      </div>
      <p className="text-muted">
        {tRich("settings.profile.c2c.body", { link: <Ltr as="code" className="break-all rounded bg-surface-2 px-1">{link}</Ltr> })}
      </p>
      {canRegister && (
        <button type="button" className="btn-ghost min-h-9 px-3 text-sm" onClick={register}>
          {t("settings.profile.c2c.register")}
        </button>
      )}
      {done && <p className="text-xs text-muted">{done}</p>}
    </section>
  );
}

type FormState = Omit<Profile, "id" | "owner_id" | "has_password" | "server_port"> & {
  password: string;
  server_port: number | null; // null = automatic: 5060, or the port DNS SRV gives for a domain
};

const EMPTY: FormState = {
  label: "",
  is_default: false,
  is_enabled: true,
  server_host: "",
  server_port: null,
  transport: "udp",
  username: "",
  auth_username: "",
  domain: "",
  display_name: "",
  codecs: ["ulaw", "alaw"],
  expiry: 3600,
  password: "",
};

export function ProfileForm({
  profile,
  onClose,
  base = "/api/profiles",
  focusPassword = false,
}: {
  profile: ProfileEx | null;
  onClose: () => void;
  focusPassword?: boolean;
  base?: string; // admins editing someone else's accounts use /api/users/{id}/profiles
}) {
  const t = useT();
  const [f, setF] = useState<FormState>(
    profile ? { ...profile, server_port: profile.server_port_explicit === false ? null : profile.server_port, password: "" } : EMPTY,
  );
  const [advanced, setAdvanced] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<Phase>("form");
  const [savedId, setSavedId] = useState<number | null>(profile?.id ?? null);
  const [hasPassword, setHasPassword] = useState(!!profile?.has_password && !profile?.needs_password);
  const [showPw, setShowPw] = useState(false);
  const [presetId, setPresetId] = useState("generic");
  const preset = findPreset(presetId);
  const pwRef = useRef<HTMLInputElement>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    if (focusPassword) pwRef.current?.focus();
    return () => {
      alive.current = false;
    };
  }, [focusPassword]);
  const up = <K extends keyof FormState>(k: K, v: FormState[K]) => setF((s) => ({ ...s, [k]: v }));

  /** Choosing a provider fills the technical fields. "Generic SIP" leaves everything as it is. */
  function pickPreset(id: string) {
    setPresetId(id);
    if (id === "generic") return;
    const p = findPreset(id);
    setF((s) => ({
      ...s,
      server_host: p.server_host ?? s.server_host,
      server_port: p.server_port === 5060 ? null : p.server_port,
      transport: p.transport,
      codecs: p.codecs,
    }));
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = { ...f, label: f.label || f.username };
      const res =
        savedId !== null
          ? await api.put<Profile & { apply_error: string }>(`${base}/${savedId}`, body)
          : await api.post<Profile & { apply_error: string }>(base, body);
      setSavedId(res.id);
      setHasPassword(true);
      // Every save gives the browser leg a fresh credential (server side): swap it into this device's live registration
      // (no teardown). Other devices notice at their next REGISTER refresh or INVITE and do the same.
      if (!/^\/api\/users\//.test(base) && f.is_enabled) void phone.refreshLine(res.id);
      setF((s) => ({ ...s, password: "" }));
      if (res.apply_error) setError(t("settings.profile.applyError", { error: res.apply_error }));
      else if (!f.is_enabled) onClose();
      else void verify(res.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  /** Poll the upstream registration for up to ~15 s after a save. */
  async function verify(id: number) {
    setPhase("verifying");
    let last: Registration = { upstream: "Unknown" };
    for (let i = 0; i < 15; i++) {
      await new Promise((r) => setTimeout(r, i === 0 ? 700 : 1000));
      if (!alive.current) return;
      try {
        last = await api.get<Registration>(`${base}/${id}/registration`);
      } catch {
        continue;
      }
      if (last.upstream === "Registered") {
        setPhase("ok");
        window.setTimeout(() => alive.current && onClose(), 1200);
        return;
      }
      if (last.upstream === "Rejected") {
        setPhase("rejected");
        return;
      }
      if (last.detail === "disabled" || last.upstream === "Not configured") {
        onClose(); // nothing to verify against (phone server off, or account disabled)
        return;
      }
    }
    setPhase(last.upstream === "Unknown" ? "unknown" : "unreachable");
  }

  async function remove() {
    if (!profile || !confirm(t("settings.profile.deleteConfirm", { name: profile.label }))) return;
    await api.del(`${base}/${profile.id}`);
    onClose();
  }

  if (phase !== "form") {
    const hostPort = f.server_port ? `${f.server_host}:${f.server_port}` : f.server_host;
    return (
      <div className="mx-auto max-w-2xl space-y-4 p-4 pb-10" role="status">
        <h1 className="text-xl font-semibold">{profile ? t("settings.profile.formEdit") : t("settings.profile.formAdd")}</h1>
        <div className="card space-y-3 p-6 text-center">
          {phase === "verifying" && (
            <>
              <Loader2 className="mx-auto animate-spin text-accent" size={32} />
              <p className="font-medium">{t("settings.profile.verifying")}</p>
              <p className="text-sm text-muted">
                {tRich("settings.profile.trying", { target: <Ltr>{f.username}@{hostPort}</Ltr> })}
              </p>
            </>
          )}
          {phase === "ok" && (
            <>
              <CheckCircle2 className="mx-auto text-ok" size={32} />
              <p className="font-medium text-ok">{t("settings.profile.connected")}</p>
            </>
          )}
          {(phase === "rejected" || phase === "unreachable" || phase === "unknown") && (
            <>
              <AlertTriangle className="mx-auto text-danger" size={32} />
              <p className="font-medium text-danger">
                {phase === "rejected" && humanSipError(401).title}
                {phase === "unreachable" && tRich("settings.profile.unreachable", { title: humanSipError(408).title, host: <Ltr>{hostPort}</Ltr> })}
                {phase === "unknown" && humanTransportError("ws").title}
              </p>
              <p className="text-sm text-muted">
                {phase === "rejected" && t("settings.profile.rejectedDetail", { detail: humanSipError(401).detail, fix: humanSipError(401).fix ?? "" })}
                {phase === "unreachable" && t("settings.profile.unreachableFix")}
                {phase === "unknown" && t("settings.profile.unknownFix")}
              </p>
              <div className="flex justify-center gap-3 pt-2">
                <button type="button" className="btn-primary" onClick={() => setPhase("form")}>
                  {t("settings.profile.editAgain")}
                </button>
                <button type="button" className="btn-ghost" onClick={onClose}>
                  {t("settings.profile.closeAnyway")}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    );
  }

  const ownerId = /^\/api\/users\/(\d+)\/profiles/.exec(base)?.[1];
  return (
    <>
    <form onSubmit={save} className={`mx-auto max-w-2xl space-y-4 p-4 ${profile ? "pb-4" : "pb-10"}`}>
      <div className="flex items-center gap-2">
        <button type="button" onClick={onClose} className="-ms-2 p-2 text-muted" aria-label={t("settings.back")}>
          <ChevronLeft className="rtl:-scale-x-100" aria-hidden="true" />
        </button>
        <h1 className="text-xl font-semibold">{profile ? t("settings.profile.formEdit") : t("settings.profile.formAdd")}</h1>
      </div>

      <section className="card space-y-4 p-4">
        <Field label={t("settings.profile.provider")}>
          <select className="input" aria-label={t("settings.profile.provider")} value={presetId} onChange={(e) => pickPreset(e.target.value)}>
            {PRESETS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
          {presetId !== "generic" && <p className="mt-1 text-xs text-muted">{preset.notes}</p>}
        </Field>
        <Field label={t("settings.profile.name")} hint={t("settings.profile.nameHint")}>
          <input className="input" value={f.label} onChange={(e) => up("label", e.target.value)} placeholder={f.username || t("settings.profile.namePh")} />
        </Field>
        <Field label={t("settings.profile.server")} hint={t("settings.profile.serverHint")}>
          <input
            className="input"
            required
            autoCapitalize="none"
            autoCorrect="off"
            inputMode="url"
            value={f.server_host}
            onChange={(e) => up("server_host", e.target.value.trim())}
            placeholder={preset.host_placeholder ?? "pbx.example.com"}
          />
        </Field>
        <Field label={t("settings.profile.username")} hint={presetId !== "generic" ? preset.auth_hint : undefined}>
          <input
            className="input"
            required
            autoCapitalize="none"
            autoCorrect="off"
            autoComplete="off"
            value={f.username}
            onChange={(e) => up("username", e.target.value.trim())}
            placeholder="1001"
          />
        </Field>
        <Field
          label={t("settings.profile.password")}
          hint={
            profile?.needs_password && !hasPassword
              ? t("settings.profile.passwordLost")
              : hasPassword
                ? t("settings.profile.passwordSaved")
                : undefined
          }
        >
          <div className="relative">
            <input
              ref={pwRef}
              className="input pe-12"
              type={showPw ? "text" : "password"}
              autoComplete="new-password"
              required={!hasPassword}
              value={f.password}
              onChange={(e) => up("password", e.target.value)}
              placeholder={hasPassword ? "••••••••" : ""}
            />
            <button
              type="button"
              className="absolute inset-y-0 end-0 flex w-11 items-center justify-center text-muted"
              aria-label={showPw ? t("settings.profile.hidePw") : t("settings.profile.showPw")}
              onClick={() => setShowPw(!showPw)}
            >
              {showPw ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>
        </Field>
        <Field label={t("settings.profile.display")} hint={t("settings.profile.displayHint")}>
          <input className="input" value={f.display_name} onChange={(e) => up("display_name", e.target.value)} placeholder="Alice Smith" />
        </Field>
      </section>

      <button
        type="button"
        aria-expanded={advanced}
        aria-controls="advanced-settings"
        onClick={() => setAdvanced(!advanced)}
        className={`card flex w-full items-center gap-3 px-4 py-3 text-start transition active:bg-surface-2 ${advanced ? "rounded-b-none border-b-0" : ""}`}
      >
        <SlidersHorizontal size={18} className="shrink-0 text-accent" aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="block font-medium">{t("settings.profile.advanced")}</span>
          <span className="block truncate text-xs text-muted">{t("settings.profile.advancedHint")}</span>
        </span>
        <span className="shrink-0 text-xs font-medium text-accent">{advanced ? t("settings.profile.hide") : t("settings.profile.show")}</span>
        <ChevronDown size={20} className={`shrink-0 text-muted transition-transform ${advanced ? "rotate-180" : ""}`} />
      </button>

      {advanced && (
        <section id="advanced-settings" className="card -mt-4 space-y-4 rounded-t-none border-t border-t-border p-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label={t("settings.profile.port")} hint={t("settings.profile.portHint")}>
              <input className="input" type="number" inputMode="numeric" min={1} max={65535} value={f.server_port ?? ""} placeholder={t("settings.profile.portAuto")} onChange={(e) => up("server_port", e.target.value === "" ? null : Number(e.target.value))} />
            </Field>
            <Field label={t("settings.profile.transport")} tip="onboarding.help.transport">
              <select className="input" value={f.transport} onChange={(e) => up("transport", e.target.value as "udp" | "tcp")}>
                <option value="udp">UDP</option>
                <option value="tcp">TCP</option>
              </select>
            </Field>
          </div>
          <p className="-mt-2 text-xs text-muted">{t("settings.profile.noTls")}</p>
          <Field label={t("settings.profile.authUser")} tip="onboarding.help.authUser" hint={t("settings.profile.authUserHint")}>
            <input className="input" autoCapitalize="none" value={f.auth_username} onChange={(e) => up("auth_username", e.target.value.trim())} />
          </Field>
          <Field label={t("settings.profile.domain")} tip="onboarding.help.domain" hint={t("settings.profile.domainHint")}>
            <input className="input" autoCapitalize="none" value={f.domain} onChange={(e) => up("domain", e.target.value.trim())} />
          </Field>
          <Field label={t("settings.profile.codecs")} tip="onboarding.help.codecs" hint={t("settings.profile.codecsHint")}>
            <div className="space-y-2 pt-1">
              {CODECS.map((c) => (
                <label key={c.id} className="flex items-center gap-3 text-sm">
                  <input
                    type="checkbox"
                    className="h-5 w-5 accent-[var(--accent)]"
                    checked={f.codecs.includes(c.id)}
                    onChange={(e) => up("codecs", e.target.checked ? [...f.codecs, c.id] : f.codecs.filter((x) => x !== c.id))}
                  />
                  {t(c.label)}
                </label>
              ))}
            </div>
          </Field>
          <Field label={t("settings.profile.expiry")} tip="onboarding.help.expiry">
            <input className="input" type="number" inputMode="numeric" min={60} max={86400} value={f.expiry} onChange={(e) => up("expiry", Number(e.target.value))} />
          </Field>
        </section>
      )}

      <section className="card divide-y divide-border">
        <Toggle label={t("settings.profile.isDefault")} checked={f.is_default} onChange={(v) => up("is_default", v)} />
        <Toggle label={t("settings.profile.enabled")} checked={f.is_enabled} onChange={(v) => up("is_enabled", v)} />
      </section>

      {profile && <VideoCallsToggle profileId={profile.id} userId={ownerId ? Number(ownerId) : undefined} />}
      {profile && <AlertPrivacySettings profileId={profile.id} userId={ownerId ? Number(ownerId) : undefined} />}

      {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}

      <div className="flex gap-3">
        <button className="btn-primary flex-1" disabled={busy}>
          {busy ? t("settings.profile.saving") : t("shell.common.save")}
        </button>
        {profile && (
          <button type="button" className="btn-ghost text-danger" onClick={remove}>
            {t("settings.profile.delete")}
          </button>
        )}
      </div>
    </form>
    {profile && (
      <section className="card mx-auto mb-10 max-w-2xl space-y-3 p-4 sm:mx-auto">
        <LineColorPicker profileId={profile.id} userId={ownerId ? Number(ownerId) : undefined} current={profile.color} />
        <DialRulesEditor profileId={profile.id} userId={ownerId ? Number(ownerId) : undefined} />
      </section>
    )}
    </>
  );
}

function Field({ label, hint, tip, children }: { label: string; hint?: string; tip?: MessageKey; children: React.ReactNode }) {
  const t = useT();
  return (
    <div>
      <span className="label">
        {label}
        {tip && <HelpTip field={label}>{t(tip)}</HelpTip>}
      </span>
      {children}
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

/** Per-account "Video calls" opt-in. Saves on its own (it lives in the account's phone settings, not the SIP row). */
function VideoCallsToggle({ profileId, userId }: { profileId: number; userId?: number }) {
  const t = useT();
  const base = userId !== undefined ? `/api/users/${userId}/profiles/${profileId}/settings` : `/api/profiles/${profileId}/settings`;
  const [on, setOn] = useState(false);
  const [loaded, setLoaded] = useState(false); // until then a click would be overwritten by the late GET
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api
      .get<{ video?: boolean }>(base)
      .then((s) => setOn(!!s.video))
      .catch(() => {})
      .finally(() => setLoaded(true));
  }, [base]);
  async function change(v: boolean) {
    setMsg("");
    const prev = on;
    setOn(v);
    try {
      const s = await api.put<{ video?: boolean; sync_error?: string }>(base, { video: v });
      setOn(!!s.video);
      if (s.sync_error) setMsg(t("settings.profile.syncError", { error: s.sync_error }));
      if (userId === undefined) void phone.refreshCapabilities(profileId);
    } catch (e) {
      setOn(prev);
      setMsg(String((e as Error).message ?? e));
    }
  }
  return (
    <section className="card">
      <label className="flex min-h-12 items-center justify-between gap-3 px-4 py-2">
        <span>
          {t("settings.profile.video")}
          <span className="block text-xs text-muted">
            {canVideo() ? t("settings.profile.videoHelp") : t("settings.profile.videoNoCam")}
          </span>
        </span>
        <input aria-label={t("settings.profile.video")} type="checkbox" className="h-5 w-5 shrink-0 accent-[var(--accent)]" checked={on} disabled={!loaded} onChange={(e) => void change(e.target.checked)} />
      </label>
      {msg && <p className="px-4 pb-3 text-sm text-danger">{msg}</p>}
    </section>
  );
}

/** Per-account distinctive ring / intercom mode and caller-ID privacy. Saves on its own, like the video toggle. */
function AlertPrivacySettings({ profileId, userId }: { profileId: number; userId?: number }) {
  const t = useT();
  const base = userId !== undefined ? `/api/users/${userId}/profiles/${profileId}/settings` : `/api/profiles/${profileId}/settings`;
  const [alert, setAlert] = useState<LineAlertMode>("off");
  const [priv, setPriv] = useState<PrivacyMode>("none");
  const [prefix, setPrefix] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api
      .get<{ alert_info?: LineAlertMode; cid_privacy?: PrivacyMode; cid_prefix?: string }>(base)
      .then((s) => {
        setAlert(s.alert_info ?? "off");
        setPriv(s.cid_privacy ?? "none");
        setPrefix(s.cid_prefix ?? "");
      })
      .catch(() => {});
  }, [base]);
  async function save(body: { alert_info?: LineAlertMode; cid_privacy?: PrivacyMode; cid_prefix?: string }) {
    setMsg("");
    try {
      const s = await api.put<{ alert_info: LineAlertMode; cid_privacy: PrivacyMode; cid_prefix: string; sync_error?: string }>(base, body);
      setAlert(s.alert_info);
      setPriv(s.cid_privacy);
      setPrefix(s.cid_prefix);
      if (userId === undefined) {
        setLineAlertMode(profileId, s.alert_info);
        setLinePrivacyMode(profileId, s.cid_privacy);
      }
      if (s.sync_error) setMsg(t("settings.profile.syncError", { error: s.sync_error }));
    } catch (e) {
      setMsg(t("intercom.line.saveFailed", { error: String((e as Error).message ?? e) }));
    }
  }
  return (
    <section className="card space-y-4 p-4">
      <div>
        <label className="label" htmlFor="line-alert">
          {t("intercom.line.alertLabel")}
        </label>
        <select id="line-alert" className="input" value={alert} onChange={(e) => void save({ alert_info: e.target.value as LineAlertMode })}>
          <option value="off">{t("intercom.line.off")}</option>
          <option value="ring">{t("intercom.line.ring")}</option>
          <option value="intercom">{t("intercom.line.intercom")}</option>
        </select>
        <p className="mt-1 text-xs text-muted">{t("intercom.line.alertHelp")}</p>
      </div>
      <div>
        <label className="label" htmlFor="line-privacy">
          {t("intercom.line.privacyLabel")}
        </label>
        <select id="line-privacy" className="input" value={priv} onChange={(e) => (e.target.value === "prefix" ? setPriv("prefix") : void save({ cid_privacy: e.target.value as PrivacyMode }))}>
          <option value="none">{t("intercom.line.privacyNone")}</option>
          <option value="header">{t("intercom.line.privacyHeader")}</option>
          <option value="prefix">{t("intercom.line.privacyPrefix")}</option>
        </select>
        {priv === "prefix" && (
          <div className="mt-2">
            <label className="label" htmlFor="line-prefix">
              {t("intercom.line.prefixLabel")}
            </label>
            <input
              id="line-prefix"
              dir="ltr"
              className="input"
              value={prefix}
              maxLength={6}
              placeholder="*67"
              inputMode="tel"
              onChange={(e) => setPrefix(e.target.value.replace(/[^0-9*#]/g, ""))}
              onBlur={() => prefix && void save({ cid_privacy: "prefix", cid_prefix: prefix })}
            />
          </div>
        )}
        {priv !== "none" && <p className="mt-1 text-xs text-muted">{t("intercom.line.privacyHelp")}</p>}
      </div>
      {msg && <p className="text-sm text-danger">{msg}</p>}
    </section>
  );
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex min-h-12 items-center justify-between px-4">
      <span>{label}</span>
      <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    </label>
  );
}
