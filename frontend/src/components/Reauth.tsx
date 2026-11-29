import { createPortal } from "react-dom";
import { type FormEvent, type ReactNode, useCallback, useState } from "react";

/** What the user-admin routes want on top of their normal body (see backend/api/auth.py `reauth`). */
export type Creds = { admin_password: string; admin_totp?: string };

type Pending = { title: string; run: (c: Creds) => Promise<unknown> };

/**
 * Password (and, once the server asks, two-step code) re-entry for admin actions that mint or take over access.
 * `ask(title, run)` opens the prompt; `run` gets the credentials, does the request and throws on failure. The prompt
 * stays open with the server's message until it succeeds or is cancelled.
 */
export function useReauth(): { ask: (title: string, run: (c: Creds) => Promise<unknown>) => void; node: ReactNode } {
  const [pending, setPending] = useState<Pending | null>(null);
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const close = useCallback(() => {
    setPending(null);
    setPw("");
    setCode("");
    setNeedTotp(false);
    setError("");
  }, []);
  const ask = useCallback((title: string, run: (c: Creds) => Promise<unknown>) => {
    setPw("");
    setCode("");
    setNeedTotp(false);
    setError("");
    setPending({ title, run });
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!pending) return;
    setBusy(true);
    setError("");
    try {
      await pending.run({ admin_password: pw, ...(needTotp ? { admin_totp: code } : {}) });
      close();
    } catch (err) {
      const msg = (err as Error).message;
      if (msg === "totp_required") setNeedTotp(true);
      else if (msg === "password_required") setError("Enter your password.");
      else setError(msg);
    } finally {
      setBusy(false);
    }
  }

  // A portal to <body>: callers render {node} inside their own <form>, and a form inside a form submits the outer one.
  const node = pending
    ? createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-4 sm:items-center" role="dialog" aria-modal="true" aria-label="Confirm with your password">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-3 p-4">
        <p className="text-sm font-medium">{pending.title}</p>
        <p className="text-sm text-muted">Confirm with your own password{needTotp ? " and two-step code" : ""}.</p>
        <input className="input" type="password" autoComplete="current-password" aria-label="Your password" value={pw} onChange={(e) => setPw(e.target.value)} />
        {needTotp && (
          <input className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} aria-label="Two-step code" value={code} onChange={(e) => setCode(e.target.value)} />
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
        <div className="flex gap-2">
          <button className="btn-primary" disabled={busy || !pw || (needTotp && !code)}>
            Confirm
          </button>
          <button type="button" className="btn-ghost" onClick={close}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  , document.body)
    : null;

  return { ask, node };
}
