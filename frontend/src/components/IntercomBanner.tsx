import { Mic, MicOff, PhoneOff, Radio } from "lucide-react";
import { displayName } from "../lib/contacts";
import { haptic } from "../lib/haptics";
import { useT } from "../lib/i18n";
import { useIntercom } from "../lib/intercom";
import { phone, usePhone } from "../phone/engine";

/**
 * Shown while an auto-answered intercom call is up: who it is, whether our microphone is live, Talk (unmute) and End.
 * Mount once near the other call banners (App/Layout).
 */
export default function IntercomBanner() {
  const t = useT();
  const marks = useIntercom((s) => s.calls);
  const call = usePhone((s) => s.calls.find((c) => c.id in marks && (c.state === "active" || c.state === "incoming")));
  if (!call) return null;
  const name = displayName(call.remote, call.remoteName) || call.remote || "?";
  const active = call.state === "active";
  return (
    <div role="region" aria-label={t("intercom.banner.region")} aria-live="assertive" className="pt-safe fixed inset-x-0 top-0 z-50 mx-auto w-full max-w-md px-3 pt-3">
      <div className="rounded-2xl bg-slate-800 p-3 text-white shadow-2xl ring-1 ring-white/20">
        <div className="flex items-center gap-2 text-xs tracking-wide text-white/60 uppercase">
          <Radio size={14} aria-hidden="true" /> {t("intercom.banner.region")}
        </div>
        <div className="truncate text-lg">{t("intercom.banner.from", { name })}</div>
        <p className="text-sm text-white/70">{!active ? t("intercom.banner.connecting") : call.muted ? t("intercom.banner.muted") : t("intercom.banner.live")}</p>
        <div className="mt-3 grid grid-cols-2 gap-2 text-sm font-medium">
          <button
            type="button"
            disabled={!active}
            aria-pressed={!call.muted}
            onClick={() => {
              haptic("tap");
              if (usePhone.getState().call?.id !== call.id) return;
              phone.toggleMute();
            }}
            className={`flex items-center justify-center gap-1 rounded-xl px-2 py-2.5 ${call.muted ? "bg-green-500" : "bg-white/20"}`}
          >
            {call.muted ? <Mic size={15} /> : <MicOff size={15} />}
            {call.muted ? t("intercom.banner.talk") : t("intercom.banner.mute")}
          </button>
          <button type="button" onClick={() => phone.hangup(call.id)} className="flex items-center justify-center gap-1 rounded-xl bg-red-500 px-2 py-2.5">
            <PhoneOff size={15} /> {t("intercom.banner.end")}
          </button>
        </div>
      </div>
    </div>
  );
}
