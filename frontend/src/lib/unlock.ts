/**
 * How the app lock (and the kiosk / simple-mode gates) check "it is really you": the PIN, the account password, or a
 * passkey. The first two go to `POST /api/me/applock/verify` (rate limited, see backend/api/applock.py).
 *
 * PASSKEY HOOK (for the integrator, M1): `unlockWithPasskey()` returns false until something registers an
 * implementation with `setPasskeyUnlock`. Wire M1's assertion once, at startup, e.g. in lib/webauthn.ts or App.tsx:
 *
 *     import { setPasskeyUnlock } from "./lib/unlock";
 *     setPasskeyUnlock(async () => (await passkeyAssert({ purpose: "unlock" })).ok);
 *
 * where `passkeyAssert` runs `/api/webauthn/login/begin?purpose=unlock`, `navigator.credentials.get`, then finishes the
 * assertion for the signed-in user and returns `{ ok }` (no new session). The lock screen shows the passkey button only
 * when one is registered, and falls back to the PIN / password whenever it returns false or throws.
 */
import { apiUrl } from "./base";
import { api } from "../api";
import { emitAuthLost } from "./events";
import { passkeyReauth, type PasskeyList } from "./webauthn";

let passkeyImpl: (() => Promise<boolean>) | null = null;

export function setPasskeyUnlock(fn: (() => Promise<boolean>) | null): void {
  passkeyImpl = fn;
}
/** (Re)check whether this user has a passkey and wire the lock screen's passkey button accordingly. Call at sign-in and
 *  after a passkey is registered or deleted. */
export async function refreshPasskeyUnlock(): Promise<void> {
  try {
    const l = await api.get<PasskeyList>("/api/passkeys");
    setPasskeyUnlock(l.available && l.items.length ? () => passkeyReauth("unlock").then(() => true, () => false) : null);
  } catch {
    setPasskeyUnlock(null);
  }
}
export const canPasskeyUnlock = (): boolean => passkeyImpl !== null;

/** Ask for a passkey. False when none is wired, the user cancels, or it fails: the caller falls back to PIN/password. */
export async function unlockWithPasskey(): Promise<boolean> {
  if (!passkeyImpl) return false;
  try {
    return (await passkeyImpl()) === true;
  } catch {
    return false;
  }
}

export type Verdict = { ok: true } | { ok: false; reason: "wrong" | "locked" | "error"; retryAfter?: number };

/** Check a PIN or the account password. A 10th wrong try revokes the session (the app signs out). */
export async function verifySecret(kind: "pin" | "password", value: string): Promise<Verdict> {
  try {
    const res = await fetch(apiUrl("/api/me/applock/verify"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(kind === "pin" ? { pin: value } : { password: value }),
    });
    if (res.ok) return { ok: true };
    const data = (await res.json().catch(() => ({}))) as { detail?: unknown; retry_after?: number };
    if (res.status === 401) {
      emitAuthLost(); // session_revoked: too many wrong tries
      return { ok: false, reason: "error" };
    }
    if (res.status === 429) return { ok: false, reason: "locked", retryAfter: Number(data.retry_after) || 60 };
    if (res.status === 403) return { ok: false, reason: "wrong" };
    return { ok: false, reason: "error" };
  } catch {
    return { ok: false, reason: "error" };
  }
}
