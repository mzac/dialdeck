import { type Session, type URI, UserAgent } from "sip.js";
import { PhoneForwarded, PhoneOutgoing, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { t as tr, useT } from "../lib/i18n";
import { humanSipError } from "../lib/sipErrors";
import Ltr from "./Ltr";
import { useApp } from "../store";
import { initials } from "./FavoritesStrip";
import Sheet from "./Sheet";

const refuse = (code: number, reason: string) => humanSipError(code, reason).title;

/**
 * Send a SIP REFER on `session` and wait for the outcome (NOTIFY sipfrag). `to` is a URI (blind transfer) or another
 * Session (attended: SIP.js builds Refer-To with Replaces for that dialog). On success the transferor ends its own
 * legs (RFC 5589; SIP.js leaves that to us). Failure rejects with a plain-language message and ends nothing.
 */
export async function referSession(session: Session, to: URI | Session, alsoEnd: Session[] = []): Promise<void> {
  await new Promise<void>((resolve, reject) => {
    const timer = window.setTimeout(() => done(new Error(tr("call.transfer.failedWith", { reason: refuse(408, "") }))), 20000);
    const done = (err?: Error) => {
      clearTimeout(timer);
      if (err) reject(err);
      else resolve();
    };
    void session
      .refer(to as URI, {
        requestDelegate: { onReject: (r) => done(new Error(tr("call.transfer.failedWith", { reason: refuse(r.message.statusCode ?? 0, r.message.reasonPhrase ?? "") }))) },
        // Asterisk reports progress with NOTIFY (message/sipfrag).
        onNotify: (n) => {
          n.accept();
          const m = /SIP\/2\.0 (\d{3})/.exec(n.request.body || "");
          const code = m ? Number(m[1]) : 0;
          if (code >= 200 && code < 300) {
            for (const s of [session, ...alsoEnd]) void s.bye().catch(() => {});
            done();
          } else if (code >= 300) {
            done(new Error(tr("call.transfer.failedWith", { reason: refuse(code, "") })));
          }
        },
      })
      .catch((e) => done(e as Error));
  });
}

/**
 * Blind transfer: send SIP REFER on the browser leg. Asterisk looks the target up in this
 * profile's own outbound context, so it can only be reached through the same account.
 */
export async function transferSession(session: Session, target: string, domain: string): Promise<void> {
  const uri = UserAgent.makeURI(`sip:${encodeURIComponent(target)}@${domain}`);
  if (!uri) throw new Error(tr("call.transfer.invalid"));
  await referSession(session, uri);
}

const clean = (v: string) => v.replace(/[\s().-]/g, "");

export type TransferMode = "now" | "consult";

/** Bottom sheet: type a number or pick a favorite, then `Transfer now` (blind) or `Consult first` (attended). */
export default function TransferSheet({ onTransfer, onClose }: { onTransfer: (target: string, mode: TransferMode) => Promise<void> | void; onClose: () => void }) {
  const t = useT();
  const favorites = useApp((s) => s.favorites);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => inputRef.current?.focus(), []);
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const go = async (raw: string, mode: TransferMode) => {
    const target = clean(raw);
    if (!/^[0-9A-Za-z+*#]{1,64}$/.test(target)) return setError(t("call.transfer.enter"));
    setBusy(true);
    setError("");
    try {
      await onTransfer(target, mode);
      onClose();
    } catch (e) {
      setError((e as Error).message || t("call.list.transferFailed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      label={t("call.transfer.title")}
      z="z-50"
      onClose={onClose}
      onSubmit={(e) => {
        e.preventDefault();
        void go(number, "now");
      }}
    >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">{t("call.transfer.title")}</h2>
          <button type="button" aria-label={t("common.close")} className="p-2 text-muted" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        <input className="input" type="tel" inputMode="tel" ref={inputRef} placeholder={t("call.transfer.placeholder")} aria-label={t("call.transfer.placeholder")} value={number} onChange={(e) => setNumber(e.target.value)} />
        {favorites.length > 0 && (
          <ul className="max-h-48 divide-y divide-border overflow-y-auto rounded-xl bg-surface-2">
            {favorites.map((f) => (
              <li key={f.id}>
                <button type="button" disabled={busy} className="flex w-full items-center gap-3 px-3 py-2 text-start disabled:opacity-50" aria-label={t("call.transfer.pick", { name: f.name, number: f.number })} onClick={() => setNumber(f.number)}>
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent/15 text-xs font-semibold text-accent">{initials(f.name)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{f.name}</span>
                    <Ltr className="block truncate text-xs text-muted">{f.number}</Ltr>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
        <div className="grid grid-cols-2 gap-2">
          <button className="btn-primary" disabled={busy || !number.trim()}>
            <PhoneForwarded size={18} className="rtl:-scale-x-100" /> {t("call.transfer.now")}
          </button>
          <button type="button" className="btn bg-surface-2" disabled={busy || !number.trim()} onClick={() => void go(number, "consult")}>
            <PhoneOutgoing size={18} className="rtl:-scale-x-100" /> {t("call.transfer.consult")}
          </button>
        </div>
        <p className="text-xs text-muted">{t("call.transfer.consultHelp")}</p>
    </Sheet>
  );
}
