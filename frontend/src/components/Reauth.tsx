import { createPortal } from "react-dom";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { apiUrl } from "../lib/base";
import { useT } from "../lib/i18n";
import { isCancelled, passkeyReauth, type PasskeyList, passkeysSupported } from "../lib/webauthn";
import { useApp } from "../store";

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
  const t = useT();
  const [hasPasskey, setHasPasskey] = useState(false);
  const ssoLinked = useApp((s) => !!s.user?.sso_linked);
  const [oidc, setOidc] = useState<{ enabled: boolean; label: string } | null>(null);
  // Accounts that sign in through the identity provider may have no local password to type: offer a fresh SSO sign-in.
  useEffect(() => {
    if (!pending || !ssoLinked || oidc) return;
    api
      .get<{ oidc?: { enabled: boolean; label: string } }>("/api/auth/hint")
      .then((r) => r.oidc?.enabled && setOidc(r.oidc))
      .catch(() => {});
  }, [pending, ssoLinked, oidc]);
  // A passkey (user-verified) is accepted in place of the password and the two-step code.
  useEffect(() => {
    if (!pending || !passkeysSupported()) return;
    api
      .get<PasskeyList>("/api/passkeys")
      .then((r) => setHasPasskey(r.available && r.items.length > 0))
      .catch(() => setHasPasskey(false));
  }, [pending]);
  const ssoHref = () => apiUrl(`/api/auth/oidc/reauth?next=${encodeURIComponent("/" + window.location.hash)}`);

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
      else if (msg === "password_required") setError(t("shell.reauth.enterPassword"));
      else setError(msg);
    } finally {
      setBusy(false);
    }
  }

  async function viaPasskey() {
    if (!pending) return;
    setBusy(true);
    setError("");
    try {
      await passkeyReauth();
      await pending.run({ admin_password: "" });
      close();
    } catch (err) {
      setError(isCancelled(err) ? "" : (err as Error).message || t("reauth.passkey.failed"));
    } finally {
      setBusy(false);
    }
  }

  // A portal to <body>: callers render {node} inside their own <form>, and a form inside a form submits the outer one.
  const node = pending
    ? createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-4 sm:items-center" role="dialog" aria-modal="true" aria-label={t("shell.reauth.title")}>
      <form onSubmit={submit} className="card w-full max-w-sm space-y-3 p-4">
        <p className="text-sm font-medium">{pending.title}</p>
        <p className="text-sm text-muted">{needTotp ? t("shell.reauth.ownTotp") : t("shell.reauth.own")}.</p>
        <input className="input" type="password" autoComplete="current-password" aria-label={t("shell.reauth.password")} value={pw} onChange={(e) => setPw(e.target.value)} />
        {needTotp && (
          <input className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} aria-label={t("shell.reauth.code")} value={code} onChange={(e) => setCode(e.target.value)} />
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
        {hasPasskey && (
          <button type="button" className="btn-ghost w-full" disabled={busy} onClick={() => void viaPasskey()}>
            {t("reauth.passkey")}
          </button>
        )}
        {oidc && (
          <div className="space-y-1 border-t border-border pt-3">
            <a href={ssoHref()} className="btn-ghost block w-full text-center">
              {t("shell.reauth.sso", { provider: oidc.label })}
            </a>
            <p className="text-xs text-muted">{t("shell.reauth.ssoNote")}</p>
          </div>
        )}
        <div className="flex gap-2">
          <button className="btn-primary" disabled={busy || !pw || (needTotp && !code)}>
            {t("shell.reauth.confirm")}
          </button>
          <button type="button" className="btn-ghost" onClick={close}>
            {t("shell.common.cancel")}
          </button>
        </div>
      </form>
    </div>
  , document.body)
    : null;

  return { ask, node };
}
