import { LineDot } from "../lib/lineColor";
import { haptic } from "../lib/haptics";
import { BellOff, Phone, PhoneOff, Video } from "lucide-react";
import { useEffect, useRef } from "react";
import { displayName } from "../lib/contacts";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import CallWaitingBanner from "./CallWaitingBanner";
import { useT } from "../lib/i18n";

/** Full-screen on phones, a centred sheet on desktop. Shows on any page. */
export default function IncomingCall() {
  return (
    <>
      <FullScreenIncoming />
      <CallWaitingBanner />
    </>
  );
}

function FullScreenIncoming() {
  const t = useT();
  const call = usePhone((s) => s.call);
  const setPage = useApp((s) => s.setPage);
  const multi = useApp((s) => s.profiles.filter((p) => p.is_enabled).length > 1);
  const open = call?.state === "incoming";
  const box = useRef<HTMLDivElement>(null);
  const answerBtn = useRef<HTMLButtonElement>(null);

  // Move focus to Answer when the call arrives, and give it back afterwards. (Esc to decline: lib/keyboard.ts.)
  useEffect(() => {
    if (!open) return;
    const before = document.activeElement as HTMLElement | null;
    answerBtn.current?.focus();
    return () => {
      if (before?.isConnected) before.focus?.();
    };
  }, [open]);

  if (!call || !open) return null;
  const name = displayName(call.remote, call.remoteName);

  // Keep Tab inside the dialog.
  const trap = (e: React.KeyboardEvent) => {
    if (e.key !== "Tab") return;
    const items = [...(box.current?.querySelectorAll<HTMLElement>("button:not([disabled])") ?? [])];
    if (!items.length) return;
    const first = items[0]!;
    const last = items[items.length - 1]!;
    if (!box.current?.contains(document.activeElement)) {
      e.preventDefault();
      first.focus();
    } else if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 md:items-center"
      role="dialog"
      aria-modal="true"
      aria-label={t("incoming.title")}
      onKeyDown={trap}
    >
      <div
        ref={box}
        className="pt-safe pb-safe flex h-full w-full flex-col items-center justify-between bg-gradient-to-b from-slate-800 to-slate-950 px-6 py-16 text-white md:h-auto md:max-w-sm md:gap-10 md:rounded-3xl md:py-10"
      >
        <div className="text-center">
          <div className="text-sm tracking-wide text-white/60 uppercase">{t("incoming.title")}</div>
          <div className="mt-3 truncate text-4xl font-light">{name || call.remote || t("incoming.unknown")}</div>
          {name && name !== call.remote && <div className="mt-1 text-white/60">{call.remote}</div>}
          {call.videoOffered && (
            <div className="mt-3 inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-sm">
              <Video size={14} /> {t("incoming.videoCall")}
            </div>
          )}
          {call.line && multi && (
            <div className="mt-3 inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-sm" data-testid="line-banner">
              <LineDot id={call.profileId} className="ring-2 ring-white/70" />
              {t("incoming.forLine", { line: call.line })}
            </div>
          )}
        </div>
        <div className="flex w-full max-w-xs flex-col items-center gap-8">
          <div className="flex w-full justify-between">
            <button aria-label={t("incoming.decline")} onClick={() => phone.hangup(call.id)} className="flex flex-col items-center gap-2">
              <span className="flex h-[4.75rem] w-[4.75rem] items-center justify-center rounded-full bg-red-500 shadow-lg active:scale-95">
                <PhoneOff size={30} />
              </span>
              <span className="text-sm">{t("incoming.decline")}</span>
            </button>
            <button
              ref={answerBtn}
              aria-label={call.videoOffered ? t("incoming.answerVideo") : t("incoming.answer")}
              onClick={() => {
                haptic("success");
                setPage("phone");
                void phone.answer(call.id, { video: !!call.videoOffered });
              }}
              className="flex flex-col items-center gap-2"
            >
              <span className="flex h-[4.75rem] w-[4.75rem] animate-pulse items-center justify-center rounded-full bg-green-500 shadow-lg active:scale-95">
                <Phone size={30} fill="currentColor" />
              </span>
              <span className="text-sm">{call.videoOffered ? t("incoming.answerVideo") : t("incoming.answer")}</span>
            </button>
          </div>
          {call.videoOffered && (
            <button
              aria-label={t("incoming.answerAudio")}
              onClick={() => {
                haptic("success");
                setPage("phone");
                void phone.answer(call.id, { video: false });
              }}
              className="flex items-center gap-2 rounded-full bg-white/10 px-4 py-2 text-sm text-white/90"
            >
              <Phone size={16} /> {t("incoming.answerAudio")}
            </button>
          )}
          {!call.silenced && (
            <button
              aria-label={t("incoming.silence")}
              title={t("incoming.silenceHint")}
              onClick={() => phone.silence()}
              className="flex items-center gap-2 rounded-full bg-white/10 px-4 py-2 text-sm text-white/80"
            >
              <BellOff size={16} /> {t("incoming.silence")}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
