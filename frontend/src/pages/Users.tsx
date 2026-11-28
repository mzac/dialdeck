import { ChevronLeft, Plus } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { api, type User } from "../api";
import { useApp } from "../store";

export default function Users() {
  const { user: me, setPage } = useApp();
  const [users, setUsers] = useState<User[]>([]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");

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
            {u.id !== me?.id && (
              <div className="mt-3 flex flex-wrap gap-2">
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
                    const pw = prompt(`New temporary password for ${u.username} (8+ characters). They'll be asked to change it.`);
                    if (pw) void act(() => api.patch(`/api/users/${u.id}`, { password: pw }));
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
              </div>
            )}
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
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api.post("/api/users", { username, password, role });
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
        placeholder="Temporary password (8+)"
        type="password"
        autoComplete="new-password"
        minLength={8}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        required
      />
      <select className="input" value={role} onChange={(e) => setRole(e.target.value as "user" | "admin")}>
        <option value="user">User: can use their own SIP accounts</option>
        <option value="admin">Admin: can also manage users</option>
      </select>
      {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
      <button className="btn-primary w-full">Create user</button>
      <p className="text-xs text-muted">They'll choose their own password at first sign-in.</p>
    </form>
  );
}
