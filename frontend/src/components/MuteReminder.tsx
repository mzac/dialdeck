import { useEffect, useRef, useState } from "react";
import { Mic, X } from "lucide-react";
import MicLevel from "./MicLevel";
import { acquireMic } from "../lib/micMonitor";
import { ReminderDetector, reminderEnabled } from "../lib/muteReminder";
import { useT } from "../lib/i18n";
import { usePtt } from "../lib/pushToTalk";
import { type Call, phone } from "../phone/engine";

const canKeys = typeof window !== "undefined" && !!window.matchMedia?.("(hover: hover) and (pointer: fine)").matches;

/** "You're muted" banner: speech while muted for ~1.5 s offers Unmute. Analyses a local clone only; nothing is sent. */
export function MuteReminder({ call }: { call: Call }) {
  const t = useT();
  const [show, setShow] = useState(false);
  const det = useRef(new ReminderDetector());
  const watching = call.state === "active" && call.muted && !call.held;
  useEffect(() => {
    if (!watching || !reminderEnabled()) {
      setShow(false);
      return;
    }
    const d = det.current;
    d.rearmNow();
    let hide = 0;
    const release = acquireMic((lvl) => {
      if (d.feed(lvl, true)) {
        setShow(true);
        clearTimeout(hide);
        hide = window.setTimeout(() => setShow(false), 10000);
      }
    });
    return () => {
      clearTimeout(hide);
      release();
      setShow(false);
    };
  }, [watching]);
  if (!show) return null;
  return (
    <div role="status" aria-label={t("call.mute.reminder")} className="mx-auto mt-3 flex items-center gap-2 rounded-xl bg-amber-400/20 px-3 py-2 text-sm text-amber-100">
      <span>{t("call.mute.youreMuted")}</span>
      <button aria-label={t("call.unmute")} className="rounded-lg bg-amber-300 px-2.5 py-1 font-medium text-slate-900" onClick={() => phone.toggleMute()}>
        {t("call.unmute")}
      </button>
      <button aria-label={t("call.mute.dismiss")} className="p-1 text-amber-100/80" onClick={() => setShow(false)}>
        <X size={14} />
      </button>
    </div>
  );
}

/** Single mount point for InCall: mic meter, push-to-talk indicator and the muted reminder. */
export default function AudioUx({ call }: { call: Call }) {
  const t = useT();
  const talking = usePtt((s) => s.talking);
  if (call.state !== "active") return null;
  return (
    <div className="mt-3 flex flex-col items-center gap-1">
      {!call.held && <MicLevel muted={call.muted && !talking} />}
      {talking && (
        <div role="status" aria-label={t("call.mute.ptt")} className="flex items-center gap-1.5 rounded-full bg-green-500/25 px-3 py-1 text-xs text-green-200">
          <Mic size={12} /> {t("call.mute.talking")}
        </div>
      )}
      {!talking && call.muted && canKeys && <div className="text-xs text-white/50">{t("call.mute.holdSpace")}</div>}
      <MuteReminder call={call} />
    </div>
  );
}
