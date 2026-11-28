import { Phone, PhoneOff } from "lucide-react";
import { haptic } from "../lib/haptics";
import { displayName } from "../lib/contacts";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import { useT } from "../lib/i18n";
import { type LooseT } from "../lib/ringStyle";

/** A second call rang while you are on one: a banner, not a full-screen takeover. */
export default function CallWaitingBanner() {
  const waiting = usePhone((s) => s.calls.find((c) => c.state === "incoming" && c.id !== s.call?.id));
  const t = useT() as unknown as LooseT;
  const multi = useApp((s) => s.profiles.filter((p) => p.is_enabled).length > 1);
  if (!waiting) return null;
  const name = displayName(waiting.remote, waiting.remoteName) || waiting.remote || t("incoming.unknown");
  return (
    <div role="region" aria-label={t("incoming.waiting")} aria-live="assertive" className="pt-safe fixed inset-x-0 top-0 z-50 mx-auto w-full max-w-md px-3 pt-3">
      <div className="rounded-2xl bg-slate-800 p-3 text-white shadow-2xl ring-1 ring-white/20">
        <div className="text-xs tracking-wide text-white/60 uppercase">{t("incoming.waiting")}</div>
        <div className="truncate text-lg">{name}</div>
        <div className="truncate text-sm text-white/60">
          {waiting.remote !== name ? waiting.remote : ""}
          {multi && waiting.line ? `${waiting.remote !== name ? " · " : ""}${t("incoming.waitingTo", { line: waiting.line })}` : ""}
        </div>
        <div className="mt-3 grid grid-cols-3 gap-2 text-sm font-medium">
          <button onClick={() => {
              haptic("success");
              void phone.holdAndAnswer(waiting.id);
            }} className="flex items-center justify-center gap-1 rounded-xl bg-green-500 px-2 py-2.5">
            <Phone size={15} fill="currentColor" /> {t("incoming.holdAndAnswer")}
          </button>
          <button onClick={() => {
              haptic("success");
              void phone.endAndAnswer(waiting.id);
            }} className="flex items-center justify-center gap-1 rounded-xl bg-amber-500 px-2 py-2.5 text-slate-900">
            <Phone size={15} fill="currentColor" /> {t("incoming.endAndAnswer")}
          </button>
          <button onClick={() => phone.decline(waiting.id)} className="flex items-center justify-center gap-1 rounded-xl bg-red-500 px-2 py-2.5">
            <PhoneOff size={15} /> {t("incoming.decline")}
          </button>
        </div>
      </div>
    </div>
  );
}
