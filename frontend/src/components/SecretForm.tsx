import { Fingerprint } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useT } from "../lib/i18n";
import { canPasskeyUnlock, unlockWithPasskey, verifySecret } from "../lib/unlock";

/**
 * "Enter your PIN" with the account password as the fallback, and a passkey button when one is wired (lib/unlock.ts).
 * Used by the lock screen and by the kiosk / simple-mode gates. `hasPin` false: only the password can be used.
 */
export default function SecretForm({ hasPin, onVerified, autoFocus = true }: { hasPin: boolean; onVerified: () => void; autoFocus?: boolean }) {
  const t = useT();
  const [kind, setKind] = useState<"pin" | "password">(hasPin ? "pin" : "password");
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [wait, setWait] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (autoFocus) input.current?.focus();
  }, [autoFocus, kind]);

  useEffect(() => {
    if (wait <= 0) return;
    const id = window.setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(id);
  }, [wait]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!value || busy || wait > 0) return;
    setBusy(true);
    setError("");
    const v = await verifySecret(kind, value);
    setBusy(false);
    setValue("");
    if (v.ok) return onVerified();
    if (v.reason === "locked") setWait(v.retryAfter ?? 60);
    setError(v.reason === "wrong" ? t("modes.lock.wrong") : v.reason === "locked" ? "" : t("modes.lock.error"));
  }

  async function passkey() {
    if (busy) return;
    setBusy(true);
    const ok = await unlockWithPasskey();
    setBusy(false);
    if (ok) onVerified();
    else setError(t("modes.lock.error")); // falls back to the PIN / password below
  }

  const pin = kind === "pin";
  return (
    <form onSubmit={(e) => void submit(e)} className="w-full space-y-3 text-start">
      <label className="label" htmlFor="secret-input">
        {pin ? t("modes.lock.pin") : t("modes.lock.password")}
      </label>
      <input
        id="secret-input"
        className="input text-center text-2xl tracking-[0.4em]"
        type="password"
        inputMode={pin ? "numeric" : "text"}
        pattern={pin ? "[0-9]*" : undefined}
        maxLength={pin ? 8 : 256}
        autoComplete={pin ? "off" : "current-password"}
        ref={input}
        value={value}
        onChange={(e) => setValue(pin ? e.target.value.replace(/[^0-9]/g, "") : e.target.value)}
        disabled={busy || wait > 0}
      />
      <div role="status" aria-live="polite" className="min-h-5 text-center text-sm text-danger">
        {wait > 0 ? t("modes.lock.wait", { seconds: wait }) : error}
      </div>
      <button type="submit" className="btn-primary min-h-12 w-full" disabled={!value || busy || wait > 0}>
        {busy ? t("modes.lock.checking") : t("modes.lock.unlock")}
      </button>
      {canPasskeyUnlock() && (
        <button type="button" className="btn-ghost min-h-12 w-full" onClick={() => void passkey()} disabled={busy}>
          <Fingerprint size={18} /> {t("modes.lock.passkey")}
        </button>
      )}
      {hasPin && (
        <button
          type="button"
          className="w-full py-1 text-center text-sm text-muted underline"
          onClick={() => {
            setKind(pin ? "password" : "pin");
            setValue("");
            setError("");
          }}
        >
          {pin ? t("modes.lock.usePassword") : t("modes.lock.usePin")}
        </button>
      )}
    </form>
  );
}
