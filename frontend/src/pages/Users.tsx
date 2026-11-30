import { ChevronLeft, Copy, Phone, Plus, QrCode, RefreshCw, ShieldAlert } from "lucide-react";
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
  if (!iso) return "never signed in";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 60) return `${Math.floor(s / 86400)} d ago`;
  return new Date(iso).toLocaleDateString();
}

function ResetPanel({ u, onDone, onCancel }: { u: UserRow; onDone: () => void; onCancel: () => void }) {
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
      setError("Couldn't copy automatically. Select the password and copy it.");
    }
  }
  function apply() {
    ask(`Set a new password for ${u.username}`, async (c) => {
      await api.patch(`/api/users/${u.id}`, { password: pw, must_change_password: force, ...c });
      onDone();
    });
  }
  return (
    <div className="mt-3 space-y-3 rounded-lg bg-surface-2 p-3">
      {node}
      <p className="text-sm font-medium">New password for {u.username}</p>
      <div className="flex gap-2">
        <input className="input flex-1 font-mono" value={pw} onChange={(e) => { setPw(e.target.value); setCopied(false); }} autoCapitalize="none" spellCheck={false} />
        <button type="button" className="btn-ghost px-3" aria-label="Generate another" onClick={() => { setPw(tempPassword()); setCopied(false); }}>
          <RefreshCw size={16} />
        </button>
        <button type="button" className="btn-ghost px-3" aria-label="Copy password" onClick={copy}>
          <Copy size={16} />
        </button>
      </div>
      {copied && <p className="text-xs text-ok">Copied. Pass it to {u.username} privately.</p>}
      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={force} onChange={(e) => setForce(e.target.checked)} />
        Require password change at next sign-in
      </label>
      {error && <p className="text-sm text-danger">{error}</p>}
      <div className="flex gap-2">
        <button className="btn-primary min-h-9 px-3 text-sm" disabled={!pw} onClick={apply}>
          Set password
        </button>
        <button className="btn-ghost min-h-9 px-3 text-sm" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function DeletePanel({ u, onDone, onCancel }: { u: UserRow; onDone: () => void; onCancel: () => void }) {
  const n = u.lines_total ?? 0;
  return (
    <div className="mt-3 space-y-3 rounded-lg border border-danger/40 bg-danger/10 p-3">
      <p className="text-sm">
        Delete <b>{u.username}</b>? This also removes {n > 0 ? `their ${n} SIP account${n === 1 ? "" : "s"}` : "their SIP accounts"}, favorites and notification
        subscriptions. It can't be undone.
      </p>
      <div className="flex gap-2">
        <button className="btn-ghost min-h-9 px-3 text-sm text-danger" onClick={onDone}>
          Delete {u.username}
        </button>
        <button className="btn-ghost min-h-9 px-3 text-sm" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

export default function Users() {
  const { user: me, setPage } = useApp();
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
      <div className="flex items-center gap-2">
        <button onClick={() => setPage("settings")} className="-ml-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft />
        </button>
        <h1 className="flex-1 text-xl font-semibold">Users</h1>
        <button className="btn-primary min-h-10 px-3 text-sm" onClick={() => setAdding(!adding)}>
          <Plus size={18} /> Add
        </button>
      </div>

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
              <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">{u.role}</span>
              {u.totp_enabled && <span className="rounded-full bg-ok/15 px-2 py-0.5 text-xs text-ok">2FA</span>}
              {!!u.passkey_count && <span className="rounded-full bg-ok/15 px-2 py-0.5 text-xs text-ok">{u.passkey_count === 1 ? "1 passkey" : `${u.passkey_count} passkeys`}</span>}
              {u.is_disabled && <span className="rounded-full bg-danger/15 px-2 py-0.5 text-xs text-danger">disabled</span>}
              {u.id === me?.id && <span className="text-xs text-muted">(you)</span>}
            </div>
            <div className="mt-1 text-xs text-muted">
              Last sign-in: {ago(u.last_login_at)}
              {!!u.lines_total && (
                <>
                  {" · "}
                  <StatusBadge
                    status={u.lines_registered === u.lines_total ? "registered" : "ringing"}
                    label={`${u.lines_registered}/${u.lines_total} line${u.lines_total === 1 ? "" : "s"} registered`}
                    className="align-middle"
                  />
                </>
              )}
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setManaging(u)}>
                <Phone size={14} /> SIP accounts
              </button>
              <button
                className="btn-ghost min-h-9 px-3 text-sm"
                onClick={() => setPanel(panel?.id === u.id && panel.kind === "policy" ? null : { id: u.id, kind: "policy" })}
              >
                <ShieldAlert size={14} /> Call restrictions
              </button>
              <button
                className="btn-ghost min-h-9 px-3 text-sm"
                onClick={() => setPanel(panel?.id === u.id && panel.kind === "mode" ? null : { id: u.id, kind: "mode" })}
              >
                Mode
              </button>
              <button
                className="btn-ghost min-h-9 px-3 text-sm"
                onClick={() => setPanel(panel?.id === u.id && panel.kind === "qr" ? null : { id: u.id, kind: "qr" })}
              >
                <QrCode size={14} /> Sign-in QR
              </button>
            {u.id !== me?.id && (
              <>
                <button
                  className="btn-ghost min-h-9 px-3 text-sm"
                  onClick={() =>
                    ask(`Make ${u.username} ${u.role === "admin" ? "a user" : "an admin"}`, async (c) => {
                      await api.patch(`/api/users/${u.id}`, { role: u.role === "admin" ? "user" : "admin", ...c });
                      await load();
                    })
                  }
                >
                  Make {u.role === "admin" ? "user" : "admin"}
                </button>
                <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => act(() => api.patch(`/api/users/${u.id}`, { is_disabled: !u.is_disabled }))}>
                  {u.is_disabled ? "Enable" : "Disable"}
                </button>
                <button
                  className="btn-ghost min-h-9 px-3 text-sm"
                  onClick={() => setPanel(panel?.id === u.id && panel.kind === "reset" ? null : { id: u.id, kind: "reset" })}
                >
                  Reset password
                </button>
                {u.totp_enabled && (
                  <button
                    className="btn-ghost min-h-9 px-3 text-sm"
                    onClick={() => setPanel(panel?.id === u.id && panel.kind === "totp" ? null : { id: u.id, kind: "totp" })}
                  >
                    Reset 2FA
                  </button>
                )}
                <button
                  className="btn-ghost min-h-9 px-3 text-sm text-danger"
                  onClick={() => setPanel(panel?.id === u.id && panel.kind === "delete" ? null : { id: u.id, kind: "delete" })}
                >
                  Delete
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
                  Turn off two-factor sign-in for <b>{u.username}</b>? They will be signed out everywhere and can sign in with just their password until they set it
                  up again.
                </p>
                <div className="flex gap-2">
                  <button
                    className="btn-ghost min-h-9 px-3 text-sm text-danger"
                    onClick={() => {
                      setPanel(null);
                      ask(`Reset two-step sign-in for ${u.username}`, async (c) => {
                        await api.post(`/api/users/${u.id}/totp/reset`, c);
                        await load();
                      });
                    }}
                  >
                    Reset 2FA for {u.username}
                  </button>
                  <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setPanel(null)}>
                    Cancel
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
      <InviteLinks users={users.map((x) => ({ id: x.id, username: x.username }))} />
      <LineSharing />
      <Templates />
      <Announcements />
    </div>
  );
}

function AddUser({ onDone }: { onDone: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"user" | "admin">("user");
  const [mustChange, setMustChange] = useState(false);
  const [error, setError] = useState("");
  const { ask, node } = useReauth();

  function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    ask(`Create ${role === "admin" ? "admin" : "user"} ${username}`, async (c) => {
      await api.post("/api/users", { username, password, role, must_change_password: mustChange, ...c });
      onDone();
    });
  }

  return (
    <form onSubmit={submit} className="card space-y-3 p-4">
      {node}
      <input className="input" placeholder="Username" autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} required />
      <input
        className="input"
        placeholder="Password"
        type="password"
        autoComplete="new-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        required
      />
      <select className="input" value={role} onChange={(e) => setRole(e.target.value as "user" | "admin")}>
        <option value="user">User: can use their own SIP accounts</option>
        <option value="admin">Admin: can also manage users</option>
      </select>
      {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
      <label className="flex items-center gap-3 text-sm">
        <input type="checkbox" className="h-5 w-5 accent-[var(--accent)]" checked={mustChange} onChange={(e) => setMustChange(e.target.checked)} />
        Require password change at first sign-in
      </label>
      <button className="btn-primary w-full">Create user</button>
      <p className="text-xs text-muted">Then use "SIP accounts" to set up their phone, or let them add their own.</p>
    </form>
  );
}

/** Admin view of one user's SIP accounts. Passwords are never shown, only "set". */
function UserSipAccounts({ user, onBack }: { user: User; onBack: () => void }) {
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
      <div className="flex items-center gap-2">
        <button onClick={onBack} className="-ml-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft />
        </button>
        <h1 className="min-w-0 flex-1 truncate text-xl font-semibold">{user.username}: SIP accounts</h1>
        <button className="btn-primary min-h-10 px-3 text-sm" onClick={() => setEditing("new")}>
          <Plus size={18} /> Add
        </button>
      </div>
      {profiles.length === 0 && <p className="card p-6 text-center text-muted">No SIP accounts yet. Add one and it's ready when {user.username} signs in.</p>}
      <ul className="space-y-3">
        {profiles.map((p) => (
          <li key={p.id} className="card flex items-center gap-3 p-4">
            <div className="min-w-0 flex-1">
              <div className="truncate font-semibold">
                {p.label} {p.is_default && <span className="text-xs font-normal text-muted">· default</span>}
                {!p.is_enabled && <span className="text-xs font-normal text-danger"> · disabled</span>}
              </div>
              {p.needs_password && <div className="text-xs font-medium text-danger">Re-enter password</div>}
              <div className="truncate text-sm text-muted">
                {p.username}@{p.domain || p.server_host}
              </div>
            </div>
            <button className={`min-h-9 px-3 text-sm ${p.needs_password ? "btn-primary" : "btn-ghost"}`} onClick={() => setEditing(p)}>
              Edit
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
