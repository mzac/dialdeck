// Floating mini-call window (#70) via Document Picture-in-Picture (Chromium desktop). Feature-detected: renders nothing elsewhere.
import { Mic, MicOff, Pause, PhoneOff, PictureInPicture2, Play } from "lucide-react";
import { useEffect } from "react";
import { createPortal } from "react-dom";
import { create } from "zustand";
import { displayName } from "../lib/contacts";
import { useT } from "../lib/i18n";
import { phone, usePhone } from "../phone/engine";
import { useTimer } from "./InCall";

type DocPiP = { requestWindow: (o?: { width?: number; height?: number }) => Promise<Window> };
const api = () => (window as unknown as { documentPictureInPicture?: DocPiP }).documentPictureInPicture;
export const pipSupported = () => !!api();

const usePip = create<{ win: Window | null }>(() => ({ win: null }));

export async function popOutCall() {
  const cur = usePip.getState().win;
  if (cur) return cur.close();
  try {
    const win = await api()!.requestWindow({ width: 320, height: 180 });
    // copy the stylesheets so theme tokens and Tailwind classes work in the new window
    for (const s of Array.from(document.styleSheets)) {
      try {
        const css = Array.from(s.cssRules)
          .map((r) => r.cssText)
          .join("\n");
        const el = win.document.createElement("style");
        el.textContent = css;
        win.document.head.appendChild(el);
      } catch {
        if (s.href) {
          const l = win.document.createElement("link");
          l.rel = "stylesheet";
          l.href = s.href;
          win.document.head.appendChild(l);
        }
      }
    }
    for (const a of Array.from(document.documentElement.attributes)) win.document.documentElement.setAttribute(a.name, a.value);
    win.document.body.className = "bg-surface text-text";
    win.addEventListener("pagehide", () => usePip.setState({ win: null }));
    usePip.setState({ win });
  } catch {
    /* denied or unsupported */
  }
}

/** "Pop out call" button; hidden when Document PiP is missing. */
export function PopOutButton({ className = "" }: { className?: string }) {
  const t = useT();
  const open = usePip((s) => !!s.win);
  if (!pipSupported()) return null;
  return (
    <button
      type="button"
      aria-label={t("call.popOut")}
      aria-pressed={open}
      title={t("call.popOut")}
      onClick={() => void popOutCall()}
      className={`flex h-9 w-9 items-center justify-center rounded-full bg-surface-2 text-text ${className}`}
    >
      <PictureInPicture2 size={18} />
    </button>
  );
}

/** Mount once (Layout). Renders the call into the PiP window and closes it when the call ends. */
export default function MiniCallWindow() {
  const win = usePip((s) => s.win);
  const call = usePhone((s) => s.call);
  const live = !!call && call.state !== "ended";
  useEffect(() => {
    if (win && !live) win.close();
  }, [win, live]);
  if (!win || !call || !live) return null;
  return createPortal(<Mini />, win.document.body);
}

function Mini() {
  const t = useT();
  const call = usePhone((s) => s.call)!;
  const timer = useTimer(call.startedAt);
  const btn = "flex h-11 w-11 items-center justify-center rounded-full";
  return (
    <div className="flex h-screen flex-col items-center justify-center gap-3 p-3 text-center">
      <div className="max-w-full truncate text-base font-semibold">{displayName(call.remote, call.remoteName)}</div>
      <div className="text-sm text-muted tabular-nums">{call.held ? t("call.onHold") : call.state === "active" ? timer : t("call.calling")}</div>
      <div className="flex gap-3">
        <button type="button" aria-label={call.muted ? t("call.unmute") : t("call.mute")} onClick={() => phone.toggleMute()} className={`${btn} ${call.muted ? "bg-warn/20 text-warn" : "bg-surface-2"}`}>
          {call.muted ? <MicOff size={20} /> : <Mic size={20} />}
        </button>
        <button type="button" aria-label={call.held ? t("call.resume") : t("call.hold")} onClick={() => void phone.toggleHold()} className={`${btn} bg-surface-2`}>
          {call.held ? <Play size={20} /> : <Pause size={20} />}
        </button>
        <button type="button" aria-label={t("call.hangUp")} onClick={() => phone.hangup()} className={`${btn} bg-danger text-white`}>
          <PhoneOff size={20} />
        </button>
      </div>
    </div>
  );
}
