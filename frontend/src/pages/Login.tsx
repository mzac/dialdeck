import { type FormEvent, useEffect, useState } from "react";
import { api, type User } from "../api";
import Logo from "../components/Logo";
import { useApp } from "../store";

export default function Login() {
  const setUser = useApp((s) => s.setUser);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState<{ username: string; password: string } | null>(null);

  useEffect(() => {
    api
      .get<{ default_login: { username: string; password: string } | null }>("/api/auth/hint")
      .then((r) => setHint(r.default_login))
      .catch(() => {});
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setUser(await api.post<User>("/api/auth/login", { username, password }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="pt-safe pb-safe flex min-h-full items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-6">
        <div className="flex justify-center pb-2">
          <Logo big />
        </div>
        {hint && (
          <div className="rounded-xl border border-accent/40 bg-accent/10 p-3 text-sm">
            First run: sign in as <b>{hint.username}</b> / <b>{hint.password}</b>, then choose a new password.
            <button
              type="button"
              className="mt-2 block font-medium text-accent"
              onClick={() => {
                setUsername(hint.username);
                setPassword(hint.password);
              }}
            >
              Fill in for me
            </button>
          </div>
        )}
        <div>
          <label className="label" htmlFor="username">
            Username
          </label>
          <input
            id="username"
            className="input"
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="password">
            Password
          </label>
          <input
            id="password"
            className="input"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>
        {error && <p className="text-sm text-danger">{error}</p>}
        <button className="btn-primary w-full" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
