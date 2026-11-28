import { type Session, UserAgent } from "sip.js";
import { PhoneForwarded, X } from "lucide-react";
import { useState } from "react";
import { useApp } from "../store";
import { initials } from "./FavoritesStrip";

/**
 * Blind transfer: send SIP REFER on the browser leg. Asterisk looks the target up in this
 * profile's own outbound context, so it can only be reached through the same account.
 */
export async function transferSession(session: Session, target: string, domain: string): Promise<void> {
  const uri = UserAgent.makeURI(`sip:${encodeURIComponent(target)}@${domain}`);
  if (!uri) throw new Error("Invalid number");
  await new Promise<void>((resolve, reject) => {
    void session.refer(uri, {
      requestDelegate: { onReject: (r) => reject(new Error(`Transfer refused: ${r.message.statusCode} ${r.message.reasonPhrase}`)) },
      // Asterisk reports progress with NOTIFY (message/sipfrag). On success the transferor must hang up
      // its own leg (RFC 5589). SIP.js leaves that to us.
      onNotify: (n) => {
        n.accept();
        const m = /SIP\/2\.0 (\d{3})/.exec(n.request.body || "");
        const code = m ? Number(m[1]) : 0;
        if (code >= 200 && code < 300) {
          void session.bye().catch(() => {});
          resolve();
        } else if (code >= 300) {
          reject(new Error(`Transfer failed (${code})`));
        }
      },
    }).catch(reject);
  });
}

const clean = (v: string) => v.replace(/[\s().-]/g, "");

/** Bottom sheet: type a number or pick a favorite, then call `onTransfer(number)`. */
export default function TransferSheet({ onTransfer, onClose }: { onTransfer: (target: string) => Promise<void> | void; onClose: () => void }) {
  const favorites = useApp((s) => s.favorites);
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const go = async (raw: string) => {
    const target = clean(raw);
    if (!/^[0-9A-Za-z+*#]{1,64}$/.test(target)) return setError("Enter a number or extension");
    setBusy(true);
    setError("");
    try {
      await onTransfer(target);
      onClose();
    } catch (e) {
      setError((e as Error).message || "Transfer failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50" onClick={onClose} role="dialog" aria-modal="true" aria-label="Transfer call">
      <form
        className="w-full max-w-md space-y-3 rounded-t-2xl bg-surface p-4 pb-[max(1rem,env(safe-area-inset-bottom))]"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          void go(number);
        }}
      >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Transfer call</h2>
          <button type="button" aria-label="Close" className="p-2 text-muted" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        <input className="input" type="tel" inputMode="tel" autoFocus placeholder="Number or extension" value={number} onChange={(e) => setNumber(e.target.value)} />
        {favorites.length > 0 && (
          <ul className="max-h-48 divide-y divide-border overflow-y-auto rounded-xl bg-surface-2">
            {favorites.map((f) => (
              <li key={f.id}>
                <button type="button" disabled={busy} className="flex w-full items-center gap-3 px-3 py-2 text-left disabled:opacity-50" onClick={() => void go(f.number)}>
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent/15 text-xs font-semibold text-accent">{initials(f.name)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{f.name}</span>
                    <span className="block truncate text-xs text-muted">{f.number}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
        <button className="btn-primary w-full" disabled={busy || !number.trim()}>
          <PhoneForwarded size={18} /> Transfer
        </button>
      </form>
    </div>
  );
}
