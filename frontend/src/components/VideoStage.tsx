import { Camera, Maximize2, Minimize2, PictureInPicture2, SwitchCamera, Video, VideoOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { type Call, phone, usePhone } from "../phone/engine";
import { useT } from "../lib/i18n";
import { useCameras } from "../lib/videoDevices";

/** The in-call root the stage lives in (also the full-screen target, so the controls stay reachable). */
export const INCALL_ROOT_ID = "incall-root";

let remoteEl: HTMLVideoElement | null = null;

/** Show a MediaStream in a <video>. Muted + playsinline so iOS Safari autoplays it (call audio has its own element). */
function useStream(stream: MediaStream | null | undefined) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.muted = true;
    el.srcObject = stream ?? null;
    if (stream) void el.play().catch(() => {});
  }, [stream]);
  return ref;
}

type PipSession = MediaSession & { setActionHandler: (action: string, handler: (() => void) | null) => void };

/** Remote video full-bleed behind the call screen, plus a draggable self-view. Renders nothing on audio-only calls. */
export default function VideoStage({ call }: { call: Call }) {
  const t = useT();
  const showRemote = !!call.remoteStream && (call.vstate === "waiting" || call.vstate === "flowing" || call.vstate === "stalled");
  const remoteRef = useStream(showRemote ? call.remoteStream : null);

  useEffect(() => {
    remoteEl = showRemote ? remoteRef.current : null;
    // Chrome: leaving the tab during a video call switches to picture-in-picture by itself.
    const ms = navigator.mediaSession as PipSession | undefined;
    if (showRemote && ms) {
      try {
        ms.setActionHandler("enterpictureinpicture", () => void remoteRef.current?.requestPictureInPicture?.().catch(() => {}));
      } catch {
        /* action not supported here */
      }
    }
    return () => {
      remoteEl = null;
      if (showRemote && ms) {
        try {
          ms.setActionHandler("enterpictureinpicture", null);
        } catch {
          /* ignore */
        }
      }
    };
  }, [showRemote, remoteRef]);

  return (
    <>
      {showRemote && (
        <div className="absolute inset-0 z-0 bg-black">
          <video ref={remoteRef} aria-label={t("call.video.remote")} autoPlay playsInline muted className="h-full w-full object-cover" />
          {call.vstate !== "flowing" && (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-slate-950/80 text-white/80">
              <Camera size={40} />
              <span aria-live="polite">{call.vstate === "waiting" ? t("call.video.connecting") : t("call.video.theirOff")}</span>
            </div>
          )}
          {/* keeps the name and controls readable over bright video */}
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-black/50 via-transparent to-black/60" />
        </div>
      )}
      {call.localStream && <SelfView stream={call.localStream} label={t("call.video.self")} />}
    </>
  );
}

function SelfView({ stream, label }: { stream: MediaStream; label: string }) {
  const ref = useStream(stream);
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ dx: number; dy: number } | null>(null);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);

  const down = (e: React.PointerEvent) => {
    const el = box.current;
    if (!el) return;
    el.setPointerCapture(e.pointerId);
    drag.current = { dx: e.clientX - el.offsetLeft, dy: e.clientY - el.offsetTop };
  };
  const move = (e: React.PointerEvent) => {
    const el = box.current;
    const d = drag.current;
    const parent = el?.offsetParent as HTMLElement | null;
    if (!el || !d || !parent) return;
    const x = Math.min(Math.max(0, e.clientX - d.dx), parent.clientWidth - el.offsetWidth);
    const y = Math.min(Math.max(0, e.clientY - d.dy), parent.clientHeight - el.offsetHeight);
    setPos({ x, y });
  };
  const up = () => {
    drag.current = null;
  };

  return (
    <div
      ref={box}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      style={pos ? { left: pos.x, top: pos.y } : undefined}
      className={`absolute z-20 aspect-[3/4] w-24 touch-none overflow-hidden rounded-xl bg-black shadow-lg ring-1 ring-white/30 ${pos ? "" : "top-20 end-3"}`}
    >
      <video ref={ref} aria-label={label} autoPlay playsInline muted className="h-full w-full -scale-x-100 object-cover" />
    </div>
  );
}

function RoundBtn({ label, onClick, active, children }: { label: string; onClick: () => void; active?: boolean; children: React.ReactNode }) {
  return (
    <button
      aria-label={label}
      title={label}
      aria-pressed={active === undefined ? undefined : active}
      onClick={onClick}
      className={`flex h-12 w-12 items-center justify-center rounded-full transition active:scale-95 ${active ? "bg-white text-slate-900" : "bg-white/15 text-white"}`}
    >
      {children}
    </button>
  );
}

/** Camera on/off (or "Start video" on an audio call), flip, full screen, picture in picture. */
export function VideoControls({ call }: { call: Call }) {
  const t = useT();
  const optedIn = usePhone((s) => !!s.videoByProfile[call.profileId]);
  const available = optedIn && phone.videoAvailable(call.profileId);
  const cams = useCameras();
  const [full, setFull] = useState(false);
  const stage = call.vstate === "flowing" || call.vstate === "waiting" || call.vstate === "stalled";
  const pipOk = typeof document !== "undefined" && !!document.pictureInPictureEnabled;

  useEffect(() => {
    const on = () => setFull(!!document.fullscreenElement);
    document.addEventListener("fullscreenchange", on);
    return () => document.removeEventListener("fullscreenchange", on);
  }, []);

  const toggleFull = useCallback(() => {
    const root = document.getElementById(INCALL_ROOT_ID);
    if (!root) return;
    if (document.fullscreenElement) {
      void document.exitFullscreen();
    } else if (root.dataset.cssFull) {
      delete root.dataset.cssFull;
      root.style.cssText = "";
      setFull(false);
    } else if (root.requestFullscreen) {
      void root.requestFullscreen().catch(() => {});
    } else {
      // iPhone Safari has no Fullscreen API for elements: cover the whole viewport instead.
      root.dataset.cssFull = "1";
      root.style.cssText = "position:fixed;inset:0;z-index:70";
      setFull(true);
    }
  }, []);

  const togglePip = useCallback(() => {
    if (document.pictureInPictureElement) void document.exitPictureInPicture().catch(() => {});
    else void remoteEl?.requestPictureInPicture?.().catch(() => {});
  }, []);

  if (call.state !== "active" || !available) return null;
  const camLabel = call.camera ? t("call.video.camOff") : call.cameraUsed ? t("call.video.camOn") : t("call.video.start");
  return (
    <div className="mb-4 flex flex-wrap items-center justify-center gap-3">
      <RoundBtn label={camLabel} onClick={() => void phone.toggleCamera()}>
        {call.camera || !call.cameraUsed ? <Video size={22} /> : <VideoOff size={22} />}
      </RoundBtn>
      {call.camera && cams.length > 1 && (
        <RoundBtn label={t("call.video.flip")} onClick={() => void phone.flipCamera()}>
          <SwitchCamera size={22} />
        </RoundBtn>
      )}
      {stage && pipOk && (
        <RoundBtn label={t("call.video.pip")} onClick={togglePip}>
          <PictureInPicture2 size={22} />
        </RoundBtn>
      )}
      {stage && (
        <RoundBtn label={t("call.video.full")} onClick={toggleFull} active={full}>
          {full ? <Minimize2 size={22} /> : <Maximize2 size={22} />}
        </RoundBtn>
      )}
    </div>
  );
}
