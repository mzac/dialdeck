import { Phone, PhoneOff } from "lucide-react";
import { useEffect, useState } from "react";
import { displayName } from "../lib/contacts";
import { haptic } from "../lib/haptics";
import { useT } from "../lib/i18n";
import { type LooseT } from "../lib/ringStyle";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

const isDesktop = () => typeof matchMedia === "function" && matchMedia("(min-width: 1024px)").matches;
const isAway = () => document.visibilityState === "hidden" || !document.hasFocus();

let decided: { id: string; toast: boolean } | null = null;

/**
 * #45: on desktop widths, a call that arrives while this page isn't focused (another tab or window) gets a small
 * non-modal toast instead of the full-screen takeover. Decided once per call, so focusing the tab doesn't swap the UI
 * under the user's cursor.
 */
export function useToastMode(callId: string | undefined): boolean {
  const [, bump] = useState(0);
  useEffect(() => {
    const fn = () => bump((n) => n + 1);
    window.addEventListener("focus", fn);
    window.addEventListener("blur", fn);
    document.addEventListener("visibilitychange", fn);
    return () => {
      window.removeEventListener("focus", fn);
      window.removeEventListener("blur", fn);
      document.removeEventListener("visibilitychange", fn);
    };
  }, []);
  if (!callId) return false;
  if (decided?.id !== callId) decided = { id: callId, toast: isDesktop() && isAway() };
  return decided.toast;
}

export default function IncomingToast() {
  const t = useT() as unknown as LooseT;
  const call = usePhone((s) => s.call);
  const setPage = useApp((s) => s.setPage);
  const asToast = useToastMode(call?.state === "incoming" ? call.id : undefined);
  if (!call || call.state !== "incoming" || !asToast) return null;
  const name = displayName(call.remote, call.remoteName);
  return (
    <div
      role="region"
      aria-live="assertive"
      aria-label={t("incoming.toast")}
      className="fixed end-4 top-4 z-50 w-80 rounded-2xl bg-slate-800 p-3 text-white shadow-2xl ring-1 ring-white/20"
    >
      <div className="text-xs tracking-wide text-white/60 uppercase">{t("incoming.title")}</div>
      <div className="truncate text-lg">{name || call.remote || t("incoming.unknown")}</div>
      {name && name !== call.remote && <div className="truncate text-sm text-white/60">{call.remote}</div>}
      <div className="mt-3 grid grid-cols-2 gap-2 text-sm font-medium">
        <button
          aria-label={t("incoming.toastDecline")}
          onClick={() => phone.decline(call.id, 603)}
          className="flex items-center justify-center gap-1 rounded-xl bg-red-500 px-2 py-2"
        >
          <PhoneOff size={15} /> {t("incoming.toastDecline")}
        </button>
        <button
          aria-label={t("incoming.toastAnswer")}
          onClick={() => {
            haptic("success");
            setPage("phone");
            void phone.answer(call.id, { video: false });
          }}
          className="flex items-center justify-center gap-1 rounded-xl bg-green-500 px-2 py-2"
        >
          <Phone size={15} fill="currentColor" /> {t("incoming.toastAnswer")}
        </button>
      </div>
    </div>
  );
}
