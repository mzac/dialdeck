import { LineDot } from "../lib/lineColor";
import { haptic } from "../lib/haptics";
import { BellRing, BellOff, Phone, PhoneOff, Video, Voicemail } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { displayName } from "../lib/contacts";
import { formatDuration, relativeDay } from "../lib/format";
import { useT } from "../lib/i18n";
import { type HistoryRow, pickLastCall, useRingStyle } from "../lib/ringStyle";
import { toast } from "../lib/toast";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import CallWaitingBanner from "./CallWaitingBanner";
import Ltr from "./Ltr";
import IncomingToast, { useToastMode } from "./IncomingToast";
import RingFlash from "./RingFlash";
import SlideToAnswer from "./SlideToAnswer";

const REMIND_MINUTES = [10, 30, 60];
const isDesktop = () => typeof matchMedia === "function" && matchMedia("(min-width: 1024px)").matches;

let historyCache: { at: number; rows: HistoryRow[] } | null = null;
async function recentHistory(): Promise<HistoryRow[]> {
  if (historyCache && Date.now() - historyCache.at < 30_000) return historyCache.rows;
  const rows = await api.get<HistoryRow[]>("/api/history?limit=100");
  historyCache = { at: Date.now(), rows };
  return rows;
}

/** Full-screen on phones, a centred sheet on desktop. Shows on any page. */
export default function IncomingCall() {
  return (
    <>
      <FullScreenIncoming />
      <IncomingToast />
      <RingFlash />
      <CallWaitingBanner />
    </>
  );
}

function FullScreenIncoming() {
  const t = useT();
  const call = usePhone((s) => s.call);
  const style = useRingStyle();
  const [last, setLast] = useState("");
  const [remindOpen, setRemindOpen] = useState(false);
  const setPage = useApp((s) => s.setPage);
  const multi = useApp((s) => s.profiles.filter((p) => p.is_enabled).length > 1);
  const open = call?.state === "incoming";
  const box = useRef<HTMLDivElement>(null);
  const answerBtn = useRef<HTMLButtonElement>(null);
  const callId = call?.id;
  const remote = call?.remote ?? "";
  const asToast = useToastMode(open ? callId : undefined);

  // #44: "Last call: yesterday, 4 min"
  useEffect(() => {
    setLast("");
    setRemindOpen(false);
    if (!open || !remote) return;
    let live = true;
    recentHistory()
      .then((rows) => {
        const r = pickLastCall(rows, remote);
        if (!live || !r) return;
        const when = relativeDay(r.started_at).toLowerCase();
        setLast(r.seconds > 0 ? t("incoming.lastCallDuration", { when, duration: formatDuration(r.seconds) }) : t("incoming.lastCall", { when }));
      })
      .catch(() => {});
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, callId, remote]);

  // Move focus to Answer when the call arrives, and give it back afterwards. (Esc to decline: lib/keyboard.ts.)
  useEffect(() => {
    if (!open) return;
    const before = document.activeElement as HTMLElement | null;
    (answerBtn.current ?? box.current?.querySelector<HTMLElement>("[role=slider]"))?.focus();
    return () => {
      if (before?.isConnected) before.focus?.();
    };
  }, [open]);

  if (!call || !open || asToast) return null;
  const name = displayName(call.remote, call.remoteName);
  const slide = style.slideToAnswer && !isDesktop();
  const answer = (video: boolean) => {
    haptic("success");
    setPage("phone");
    void phone.answer(call.id, { video });
  };
  // the server only accepts digits and + * # (anonymous / alphanumeric callers can't be reminded)
  const canRemind = /^[0-9+*#]{1,32}$/.test(call.remote);
  const remind = async (minutes: number) => {
    try {
      await api.post("/api/reminders", { number: call.remote, name: name && name !== call.remote ? name : "", minutes });
      toast(t("incoming.remindSet", { minutes }));
      phone.decline(call.id, 603);
    } catch {
      toast(t("incoming.remindFailed"), { tone: "error" });
    }
  };

  // Keep Tab inside the dialog.
  const trap = (e: React.KeyboardEvent) => {
    if (e.key !== "Tab") return;
    const items = [...(box.current?.querySelectorAll<HTMLElement>("button:not([disabled]), [role=slider]") ?? [])];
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
          {name && name !== call.remote && <Ltr as="div" className="mt-1 text-white/60">{call.remote}</Ltr>}
          {last && <div className="mt-2 text-sm text-white/60" data-testid="last-call">{last}</div>}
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
            <button aria-label={t("incoming.decline")} onClick={() => phone.decline(call.id, 603)} className="flex flex-col items-center gap-2">
              <span className="flex h-[4.75rem] w-[4.75rem] items-center justify-center rounded-full bg-red-500 shadow-lg active:scale-95">
                <PhoneOff size={30} />
              </span>
              <span className="text-sm">{t("incoming.decline")}</span>
            </button>
            {!slide && (
              <button
                ref={answerBtn}
                aria-label={call.videoOffered ? t("incoming.answerVideo") : t("incoming.answer")}
                onClick={() => answer(!!call.videoOffered)}
                className="flex flex-col items-center gap-2"
              >
                <span className="flex h-[4.75rem] w-[4.75rem] animate-pulse items-center justify-center rounded-full bg-green-500 shadow-lg active:scale-95">
                  <Phone size={30} fill="currentColor" />
                </span>
                <span className="text-sm">{call.videoOffered ? t("incoming.answerVideo") : t("incoming.answer")}</span>
              </button>
            )}
          </div>
          {slide && <SlideToAnswer onAnswer={() => answer(!!call.videoOffered)} />}
          {call.videoOffered && (
            <button
              aria-label={t("incoming.answerAudio")}
              onClick={() => answer(false)}
              className="flex items-center gap-2 rounded-full bg-white/10 px-4 py-2 text-sm text-white/90"
            >
              <Phone size={16} /> {t("incoming.answerAudio")}
            </button>
          )}
          <div className="flex flex-wrap justify-center gap-2">
            <button
              aria-label={t("incoming.voicemail")}
              title={t("incoming.voicemailHint")}
              onClick={() => phone.decline(call.id, 486)}
              className="flex items-center gap-2 rounded-full bg-white/10 px-4 py-2 text-sm text-white/90"
            >
              <Voicemail size={16} /> {t("incoming.voicemail")}
            </button>
            {canRemind && (
              <button
                aria-label={t("incoming.remind")}
                aria-expanded={remindOpen}
                onClick={() => setRemindOpen((v) => !v)}
                className="flex items-center gap-2 rounded-full bg-white/10 px-4 py-2 text-sm text-white/90"
              >
                <BellRing size={16} /> {t("incoming.remind")}
              </button>
            )}
          </div>
          {canRemind && remindOpen && (
            <div role="group" aria-label={t("incoming.remindMenu")} className="flex flex-wrap justify-center gap-2">
              {REMIND_MINUTES.map((m) => (
                <button
                  key={m}
                  aria-label={t("incoming.remindOption", { minutes: m })}
                  onClick={() => void remind(m)}
                  className="rounded-full bg-white/20 px-4 py-2 text-sm"
                >
                  {t("incoming.remindOption", { minutes: m })}
                </button>
              ))}
            </div>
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
