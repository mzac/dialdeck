import { Phone, PhoneOff } from "lucide-react";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

/** Full-screen on phones, a centred sheet on desktop. Shows on any page. */
export default function IncomingCall() {
  const call = usePhone((s) => s.call);
  const setPage = useApp((s) => s.setPage);
  const multi = useApp((s) => s.profiles.filter((p) => p.is_enabled).length > 1);
  if (!call || call.state !== "incoming") return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 md:items-center" role="dialog" aria-label="Incoming call">
      <div className="pt-safe pb-safe flex h-full w-full flex-col items-center justify-between bg-gradient-to-b from-slate-800 to-slate-950 px-6 py-16 text-white md:h-auto md:max-w-sm md:gap-10 md:rounded-3xl md:py-10">
        <div className="text-center">
          <div className="text-sm tracking-wide text-white/60 uppercase">Incoming call</div>
          <div className="mt-3 truncate text-4xl font-light">{call.remoteName || call.remote || "Unknown"}</div>
          {call.remoteName && <div className="mt-1 text-white/60">{call.remote}</div>}
          {call.line && multi && <div className="mt-3 inline-block rounded-full bg-white/15 px-3 py-1 text-sm">Calling your {call.line} line</div>}
        </div>
        <div className="flex w-full max-w-xs justify-between">
          <button aria-label="Decline" onClick={() => phone.hangup()} className="flex flex-col items-center gap-2">
            <span className="flex h-[4.75rem] w-[4.75rem] items-center justify-center rounded-full bg-red-500 shadow-lg active:scale-95">
              <PhoneOff size={30} />
            </span>
            <span className="text-sm">Decline</span>
          </button>
          <button
            aria-label="Answer"
            onClick={() => {
              setPage("phone");
              void phone.answer();
            }}
            className="flex flex-col items-center gap-2"
          >
            <span className="flex h-[4.75rem] w-[4.75rem] animate-pulse items-center justify-center rounded-full bg-green-500 shadow-lg active:scale-95">
              <Phone size={30} fill="currentColor" />
            </span>
            <span className="text-sm">Answer</span>
          </button>
        </div>
      </div>
    </div>
  );
}
