import { type FormEvent, useState } from "react";
import { api, type User } from "../api";
import Logo from "../components/Logo";
import { phone } from "../phone/engine";
import { useApp } from "../store";

export default function ChangePassword({ forced = false, onDone }: { forced?: boolean; onDone?: () => void }) {
  const { setUser, logout } = useApp();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (next !== confirm) return setError("The new passwords don't match");
    setBusy(true);
    setError("");
    try {
      setUser(await api.post<User>("/api/auth/change-password", { current_password: current, new_password: next }));
      void phone.refreshAllLines(); // the server rotated this account's web credentials
      onDone?.();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const form = (
    <form onSubmit={submit} className="space-y-4">
      <input type="text" autoComplete="username" hidden readOnly value={useApp.getState().user?.username ?? ""} />
      <div>
        <label className="label" htmlFor="cur">
          Current password
        </label>
        <input id="cur" className="input" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
      </div>
      <div>
        <label className="label" htmlFor="new">
          New password
        </label>
        <input id="new" className="input" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required />
      </div>
      <div>
        <label className="label" htmlFor="confirm">
          Confirm new password
        </label>
        <input id="confirm" className="input" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}
      <button className="btn-primary w-full" disabled={busy}>
        {busy ? "Saving…" : "Change password"}
      </button>
    </form>
  );

  if (!forced) return form;
  return (
    <div className="pt-safe pb-safe flex min-h-full items-center justify-center p-4">
      <div className="card w-full max-w-sm space-y-4 p-6">
        <div className="flex justify-center">
          <Logo big />
        </div>
        <p className="text-sm text-muted">Choose your own password before you continue.</p>
        {form}
        <button className="w-full text-sm text-muted" onClick={() => void logout()}>
          Sign out
        </button>
      </div>
    </div>
  );
}
