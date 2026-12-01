import { Copy, Link2, Phone, Plus, QrCode, RefreshCw, ShieldAlert } from "lucide-react";
import { getLanguage, t, tRich, useT } from "../lib/i18n";
import { SettingsCard, SubPageHeader } from "../components/settings/ui";
import { type FormEvent, useEffect, useState } from "react";
import { api, type User } from "../api";
import LineSharing from "../components/admin/LineSharing";
import Announcements from "../components/admin/Announcements";
import Templates from "../components/admin/Templates";
import { useApp } from "../store";
import PolicyEditor from "../components/PolicyEditor";
import UserModeEditor from "../components/admin/UserModeEditor";
import { useReauth } from "../components/Reauth";
import { InviteLinks, SignInAnotherDevice } from "./Provision";
import { ProfileForm, type ProfileEx } from "./Profiles";
import StatusBadge from "../components/StatusBadge";

/** GET /api/users also returns these; api.ts doesn't declare them yet. */
type UserRow = User & { last_login_at?: string | null; lines_total?: number | null; lines_registered?: number | null; totp_enabled?: boolean; passkey_count?: number };

const WORDS = [
  "amber", "birch", "cedar", "delta", "ember", "fjord", "grove", "harbor", "iris", "jade", "kite", "lunar", "maple", "north",
  "olive", "pearl", "quartz", "river", "stone", "tulip", "umber", "violet", "willow", "yarrow", "zephyr", "coral", "dune", "frost",
];

function tempPassword(): string {
  const r = new Uint32Array(4);
  crypto.getRandomValues(r);
  return `${WORDS[r[0] % WORDS.length]}-${WORDS[r[1] % WORDS.length]}-${WORDS[r[2] % WORDS.length]}-${10 + (r[3] % 90)}`;
}

function ago(iso: string | null | undefined): string {
  if (!iso) return t("admin.users.never");
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return t("admin.users.justNow");
  if (s < 3600) return t("admin.users.minAgo", { n: Math.floor(s / 60) });
  if (s < 86400) return t("admin.users.hAgo", { n: Math.floor(s / 3600) });
  if (s < 86400 * 60) return t("admin.users.dAgo", { n: Math.floor(s / 86400) });
  return new Date(iso).toLocaleDateString(getLanguage());
}

function ResetPanel({ u, onDone, onCancel }: { u: UserRow; onDone: () => void; onCancel: () => void }) {
  const t = useT();
  const [pw, setPw] = useState(tempPassword);
  const [force, setForce] = useState(true);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const { ask, node } = useReauth();
  async function copy() {
    try {
      await navigator.clipboard.writeText(pw);
      setCopied(true);
    } catch {
      setError(t("admin.users.copyFailed"));
    }
  }
  function apply() {
    ask(t("admin.users.setPwAsk", { name: u.username }), async (c) => {
      await api.patch(`/api/users/${u.id}`, { password: pw, must_change_password: force, ...c });
      onDone();
    });
  }
  return (
    <div className="mt-3 space-y-3 rounded-lg bg-surface-2 p-3">
      {node}
      <p className="text-sm font-medium">{t("admin.users.newPwFor", { name: u.username })}</p>
      <div className="flex gap-2">
        <input dir="ltr" className="input flex-1 text-start font-mono" aria-label={t("admin.users.tempPw")} value={pw} onChange={(e) => { setPw(e.target.value); setCopied(false); }} autoCapitalize="none" spellCheck={false} />
        <button type="button" className="btn-ghost px-3" aria-label={t("admin.users.generate")} onClick={() => { setPw(tempPassword()); setCopied(false); }}>
          <RefreshCw size={16} aria-hidden="true" />
        </button>
        <button type="button" className="btn-ghost px-3" aria-label={t("admin.users.copyPw")} onClick={copy}>
          <Copy size={16} aria-hidden="true" />
        </button>
      </div>
      {copied && <p className="text-xs text-ok">{t("admin.users.copied", { name: u.username })}</p>}
      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={force} onChange={(e) => setForce(e.target.checked)} />
        {t("admin.users.forceNext")}
      </label>
      {error && <p className="text-sm text-danger">{error}</p>}
      <div className="flex gap-2">
        <button className="btn-primary min-h-9 px-3 text-sm" disabled={!pw} onClick={apply}>
          {t("admin.users.setPw")}
        </button>
        <button className="btn-ghost min-h-9 px-3 text-sm" onClick={onCancel}>
          {t("shell.common.cancel")}
        </button>
      </div>
    </div>
  );
}

function DeletePanel({ u, onDone, onCancel }: { u: UserRow; onDone: () => void; onCancel: () => void }) {
  const t = useT();
  const n = u.lines_total ?? 0;
  return (
    <div className="mt-3 space-y-3 rounded-lg border border-danger/40 bg-danger/10 p-3">
      <p className="text-sm">
        {tRich("admin.users.deleteBody", { name: <b>{u.username}</b>, accounts: n > 0 ? t("admin.users.deleteN", { n }) : t("admin.users.deleteAll") })}
      </p>
      <div className="flex gap-2">
        <button className="btn-ghost min-h-9 px-3 text-sm text-danger" onClick={onDone}>
          {t("admin.users.deleteName", { name: u.username })}
        </button>
        <button className="btn-ghost min-h-9 px-3 text-sm" onClick={onCancel}>
          {t("shell.common.cancel")}
        </button>
      </div>
    </div>
  );
}

export default function Users() {
  const { user: me } = useApp();
  const t = useT();
  const [users, setUsers] = useState<UserRow[]>([]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [managing, setManaging] = useState<User | null>(null);
  const [panel, setPanel] = useState<{ id: number; kind: "reset" | "delete" | "totp" | "policy" | "qr" | "mode" } | null>(null);
  const { ask, node: reauthNode } = useReauth();

  const load = () => api.get<UserRow[]>("/api/users").then(setUsers).catch((e) => setError(e.message));
  useEffect(() => {
    void load();
  }, []);

  async function act(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (managing) return <UserSipAccounts user={managing} onBack={() => setManaging(null)} />;

  return (
    <div className="mx-auto max-w-2xl space-y-3 p-4">
      {reauthNode}
      <SubPageHeader
        title={t("settings.row.users")}
        action={
          <button className="btn-primary min-h-10 px-3 text-sm" onClick={() => setAdding(!adding)}>
            <Plus size={18} aria-hidden="true" /> {t("settings.profile.add")}
          </button>
        }
      />

      {adding && (
        <AddUser
          onDone={() => {
            setAdding(false);
            void load();
          }}
        />
      )}
      {error && <p className="text-sm text-danger">{error}</p>}

      <ul className="space-y-3">
        {users.map((u) => (
          <li key={u.id} className="card p-4">
            <div className="flex items-center gap-2">
              <span className="font-semibold">{u.username}</span>
              <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">{u.role === "admin" ? t("settings.role.admin") : t("settings.role.user")}</span>
              {u.totp_enabled && <span className="rounded-full bg-ok/15 px-2 py-0.5 text-xs text-ok">{t("admin.users.badge2fa")}</span>}
              {!!u.passkey_count && <span className="rounded-full bg-ok/15 px-2 py-0.5 text-xs text-ok">{t("admin.users.passkeys", { n: u.passkey_count })}</span>}
              {u.is_disabled && <span className="rounded-full bg-danger/15 px-2 py-0.5 text-xs text-danger">{t("admin.users.disabled")}</span>}
              {u.id === me?.id && <span className="text-xs text-muted">{t("admin.users.you")}</span>}
            </div>
            <div className="mt-1 text-xs text-muted">
              {t("admin.users.lastSignIn", { when: ago(u.last_login_at) })}
              {!!u.lines_total && (
                <>
                  {" · "}
                  <StatusBadge
                    status={u.lines_registered === u.lines_total ? "registered" : "ringing"}
                    label={t("admin.users.linesRegistered", { registered: u.lines_registered ?? 0, total: u.lines_total })}
                    className="align-middle"
                  />
                </>
              )}
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <button className="btn-ghost min-h-9 px-3 text-sm" aria-label={t("admin.users.rowAria", { action: t("settings.profile.title"), name: u.username })} onClick={() => setManaging(u)}>
                <Phone size={14} aria-hidden="true" /> {t("settings.profile.title")}
              </button>
              <button
                className="btn-ghost min-h-9 px-3 text-sm"
                aria-label={t("admin.users.rowAria", { action: t("admin.users.restrictions"), name: u.username })}
                onClick={() => setPanel(panel?.id === u.id && panel.kind === "policy" ? null : { id: u.id, kind: "policy" })}
              >
                <ShieldAlert size={14} aria-hidden="true" /> {t("admin.users.restrictions")}
              </button>
              <button
                className="btn-ghost min-h-9 px-3 text-sm"
                aria-label={t("admin.users.rowAria", { action: t("admin.users.mode"), name: u.username })}
                onClick={() => setPanel(panel?.id === u.id && panel.kind === "mode" ? null : { id: u.id, kind: "mode" })}
              >
                {t("admin.users.mode")}
              </button>
              <button
                className="btn-ghost min-h-9 px-3 text-sm"
                aria-label={t("admin.users.rowAria", { action: t("admin.users.qr"), name: u.username })}
                onClick={() => setPanel(panel?.id === u.id && panel.kind === "qr" ? null : { id: u.id, kind: "qr" })}
              >
                <QrCode size={14} aria-hidden="true" /> {t("admin.users.qr")}
              </button>
            {u.id !== me?.id && (
              <>
                <button
                  className="btn-ghost min-h-9 px-3 text-sm"
                  aria-label={t("admin.users.rowAria", { action: u.role === "admin" ? t("admin.users.makeUser") : t("admin.users.makeAdmin"), name: u.username })}
                  onClick={() =>
                    ask(u.role === "admin" ? t("admin.users.makeUserAsk", { name: u.username }) : t("admin.users.makeAdminAsk", { name: u.username }), async (c) => {
                      await api.patch(`/api/users/${u.id}`, { role: u.role === "admin" ? "user" : "admin", ...c });
                      await load();
                    })
                  }
                >
                  {u.role === "admin" ? t("admin.users.makeUser") : t("admin.users.makeAdmin")}
                </button>
                <button className="btn-ghost min-h-9 px-3 text-sm" aria-label={t("admin.users.rowAria", { action: u.is_disabled ? t("admin.users.enable") : t("admin.users.disable"), name: u.username })} onClick={() => act(() => api.patch(`/api/users/${u.id}`, { is_disabled: !u.is_disabled }))}>
                  {u.is_disabled ? t("admin.users.enable") : t("admin.users.disable")}
                </button>
                <button
                  className="btn-ghost min-h-9 px-3 text-sm"
                  aria-label={t("admin.users.rowAria", { action: t("admin.users.resetPw"), name: u.username })}
                  onClick={() => setPanel(panel?.id === u.id && panel.kind === "reset" ? null : { id: u.id, kind: "reset" })}
                >
                  {t("admin.users.resetPw")}
                </button>
                {u.totp_enabled && (
                  <button
                    className="btn-ghost min-h-9 px-3 text-sm"
                    aria-label={t("admin.users.rowAria", { action: t("admin.users.reset2fa"), name: u.username })}
                    onClick={() => setPanel(panel?.id === u.id && panel.kind === "totp" ? null : { id: u.id, kind: "totp" })}
                  >
                    {t("admin.users.reset2fa")}
                  </button>
                )}
                <button
                  className="btn-ghost min-h-9 px-3 text-sm text-danger"
                  aria-label={t("admin.users.rowAria", { action: t("settings.profile.delete"), name: u.username })}
                  onClick={() => setPanel(panel?.id === u.id && panel.kind === "delete" ? null : { id: u.id, kind: "delete" })}
                >
                  {t("settings.profile.delete")}
                </button>
              </>
            )}
            </div>
            {panel?.id === u.id && panel.kind === "qr" && <SignInAnotherDevice userId={u.id} />}
            {panel?.id === u.id && panel.kind === "policy" && <PolicyEditor userId={u.id} username={u.username} />}
            {panel?.id === u.id && panel.kind === "mode" && <UserModeEditor userId={u.id} username={u.username} isAdmin={u.role === "admin"} />}
            {panel?.id === u.id && panel.kind === "reset" && (
              <ResetPanel
                u={u}
                onCancel={() => setPanel(null)}
                onDone={() => {
                  setPanel(null);
                  void load();
                }}
              />
            )}
            {panel?.id === u.id && panel.kind === "totp" && (
              <div className="mt-3 space-y-3 rounded-lg border border-danger/40 bg-danger/10 p-3">
                <p className="text-sm">
                  {tRich("admin.users.totpBody", { name: <b>{u.username}</b> })}
                </p>
                <div className="flex gap-2">
                  <button
                    className="btn-ghost min-h-9 px-3 text-sm text-danger"
                    onClick={() => {
                      setPanel(null);
                      ask(t("admin.users.totpAsk", { name: u.username }), async (c) => {
                        await api.post(`/api/users/${u.id}/totp/reset`, c);
                        await load();
                      });
                    }}
                  >
                    {t("admin.users.totpYes", { name: u.username })}
                  </button>
                  <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setPanel(null)}>
                    {t("shell.common.cancel")}
                  </button>
                </div>
              </div>
            )}
            {panel?.id === u.id && panel.kind === "delete" && (
              <DeletePanel
                u={u}
                onCancel={() => setPanel(null)}
                onDone={() => {
                  setPanel(null);
                  void act(() => api.del(`/api/users/${u.id}`));
                }}
              />
            )}
          </li>
        ))}
      </ul>
      <SettingsCard title={t("settings.invite.title")} icon={Link2}>
        <InviteLinks users={users.map((x) => ({ id: x.id, username: x.username }))} />
      </SettingsCard>
      <LineSharing />
      <Templates />
      <Announcements />
    </div>
  );
}

function AddUser({ onDone }: { onDone: () => void }) {
  const t = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"user" | "admin">("user");
  const [mustChange, setMustChange] = useState(false);
  const [error, setError] = useState("");
  const { ask, node } = useReauth();

  function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    ask(role === "admin" ? t("admin.users.createAdminAsk", { name: username }) : t("admin.users.createUserAsk", { name: username }), async (c) => {
      await api.post("/api/users", { username, password, role, must_change_password: mustChange, ...c });
      onDone();
    });
  }

  return (
    <form onSubmit={submit} className="card space-y-3 p-4">
      {node}
      <input className="input" placeholder={t("login.username")} aria-label={t("login.username")} autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} required />
      <input
        className="input"
        placeholder={t("login.password")}
        aria-label={t("login.password")}
        type="password"
        autoComplete="new-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        required
      />
      <select className="input" aria-label={t("admin.users.role")} value={role} onChange={(e) => setRole(e.target.value as "user" | "admin")}>
        <option value="user">{t("admin.users.roleUser")}</option>
        <option value="admin">{t("admin.users.roleAdmin")}</option>
      </select>
      {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={mustChange} onChange={(e) => setMustChange(e.target.checked)} />
        {t("admin.users.forceFirst")}
      </label>
      <button className="btn-primary w-full">{t("admin.users.create")}</button>
      <p className="text-xs text-muted">{t("admin.users.createHint")}</p>
    </form>
  );
}

/** Admin view of one user's SIP accounts. Passwords are never shown, only "set". */
function UserSipAccounts({ user, onBack }: { user: User; onBack: () => void }) {
  const t = useT();
  const base = `/api/users/${user.id}/profiles`;
  const [profiles, setProfiles] = useState<ProfileEx[]>([]);
  const [editing, setEditing] = useState<ProfileEx | "new" | null>(null);
  const { user: me, loadProfiles } = useApp();

  const load = () => api.get<ProfileEx[]>(base).then(setProfiles).catch(() => {});
  useEffect(() => {
    void load();
  }, [base]);

  if (editing) {
    return (
      <ProfileForm
        base={base}
        profile={editing === "new" ? null : editing}
        focusPassword={editing !== "new" && !!editing.needs_password}
        onClose={async () => {
          setEditing(null);
          await load();
          if (user.id === me?.id) await loadProfiles();
        }}
      />
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-3 p-4">
      <SubPageHeader
        title={t("admin.users.accountsOf", { name: user.username })}
        onBack={onBack}
        action={
          <button className="btn-primary min-h-10 px-3 text-sm" onClick={() => setEditing("new")}>
            <Plus size={18} aria-hidden="true" /> {t("settings.profile.add")}
          </button>
        }
      />
      {profiles.length === 0 && <p className="card p-6 text-center text-muted">{t("admin.users.noAccounts", { name: user.username })}</p>}
      <ul className="space-y-3">
        {profiles.map((p) => (
          <li key={p.id} className="card flex items-center gap-3 p-4">
            <div className="min-w-0 flex-1">
              <div className="truncate font-semibold">
                {p.label} {p.is_default && <span className="text-xs font-normal text-muted">{t("admin.users.default")}</span>}
                {!p.is_enabled && <span className="text-xs font-normal text-danger"> {t("admin.users.disabledDot")}</span>}
              </div>
              {p.needs_password && <div className="text-xs font-medium text-danger">{t("settings.profile.st.reenter")}</div>}
              <div className="truncate text-sm text-muted">
                {p.username}@{p.domain || p.server_host}
              </div>
            </div>
            <button className={`min-h-9 px-3 text-sm ${p.needs_password ? "btn-primary" : "btn-ghost"}`} aria-label={t("settings.profile.editNamed", { name: p.label })} onClick={() => setEditing(p)}>
              {t("settings.profile.edit")}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
