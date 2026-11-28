import { ChevronLeft, Phone, Plus } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { api, type Profile, type User } from "../api";
import { useApp } from "../store";
import { ProfileForm } from "./Profiles";

export default function Users() {
  const { user: me, setPage } = useApp();
  const [users, setUsers] = useState<User[]>([]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const [managing, setManaging] = useState<User | null>(null);

  const load = () => api.get<User[]>("/api/users").then(setUsers).catch((e) => setError(e.message));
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
      <div className="flex items-center gap-2">
        <button onClick={() => setPage("more")} className="-ml-2 p-2 text-muted" aria-label="Back">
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
              {u.is_disabled && <span className="rounded-full bg-danger/15 px-2 py-0.5 text-xs text-danger">disabled</span>}
              {u.id === me?.id && <span className="text-xs text-muted">(you)</span>}
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setManaging(u)}>
                <Phone size={14} /> SIP accounts
              </button>
            {u.id !== me?.id && (
              <>
                <button
                  className="btn-ghost min-h-9 px-3 text-sm"
                  onClick={() => act(() => api.patch(`/api/users/${u.id}`, { role: u.role === "admin" ? "user" : "admin" }))}
                >
                  Make {u.role === "admin" ? "user" : "admin"}
                </button>
                <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => act(() => api.patch(`/api/users/${u.id}`, { is_disabled: !u.is_disabled }))}>
                  {u.is_disabled ? "Enable" : "Disable"}
                </button>
                <button
                  className="btn-ghost min-h-9 px-3 text-sm"
                  onClick={() => {
                    const pw = prompt(`New password for ${u.username}:`);
                    if (!pw) return;
                    const force = confirm(`Ask ${u.username} to choose their own password at next sign-in?`);
                    void act(() => api.patch(`/api/users/${u.id}`, { password: pw, must_change_password: force }));
                  }}
                >
                  Reset password
                </button>
                <button
                  className="btn-ghost min-h-9 px-3 text-sm text-danger"
                  onClick={() => confirm(`Delete ${u.username} and their SIP accounts?`) && act(() => api.del(`/api/users/${u.id}`))}
                >
                  Delete
                </button>
              </>
            )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function AddUser({ onDone }: { onDone: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"user" | "admin">("user");
  const [mustChange, setMustChange] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api.post("/api/users", { username, password, role, must_change_password: mustChange });
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form onSubmit={submit} className="card space-y-3 p-4">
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
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [editing, setEditing] = useState<Profile | "new" | null>(null);
  const { user: me, loadProfiles } = useApp();

  const load = () => api.get<Profile[]>(base).then(setProfiles).catch(() => {});
  useEffect(() => {
    void load();
  }, [base]);

  if (editing) {
    return (
      <ProfileForm
        base={base}
        profile={editing === "new" ? null : editing}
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
              <div className="truncate text-sm text-muted">
                {p.username}@{p.domain || p.server_host}
              </div>
            </div>
            <button className="btn-ghost min-h-9 px-3 text-sm" onClick={() => setEditing(p)}>
              Edit
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
