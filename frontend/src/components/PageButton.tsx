import { Mic, Radio } from "lucide-react";
import { useEffect, useRef } from "react";
import { keyOf, pagePress, pageRelease, phaseOf, usePageSession, type PageButton as Btn, type PagePhase } from "../lib/paging";
import { useT } from "../lib/i18n";
import { usePhone } from "../phone/engine";
import MicLevel from "./MicLevel";

/** The press state of one button: connecting / talking / closing / idle. */
function usePhase(profileId: number, b: Btn): PagePhase {
  const key = keyOf(profileId, b);
  const s = usePageSession((st) => st.s);
  const call = usePhone((p) => (s?.callId ? p.calls.find((c) => c.id === s.callId) : undefined));
  return phaseOf(s, call, key);
}

/**
 * Walkie-talkie button: hold to talk, release to mute. Pointer capture keeps the press with the button when a finger
 * drifts; touch browsers fire pointerleave after pointerup, so only up/cancel/lost-capture end a press (`pressing`),
 * and the click that follows a pointer press (`pointerEndAt`) is swallowed. Space/Enter hold works for keyboards.
 */
export default function PageButton({ profileId, button, compact = false }: { profileId: number; button: Btn; compact?: boolean }) {
  const t = useT();
  const phase = usePhase(profileId, button);
  const pressing = useRef(false);
  const pointerEndAt = useRef(0);
  const reg = usePhone((s) => s.regByProfile[profileId]?.reg);
  const ready = reg === "registered";

  const down = () => {
    if (pressing.current) return;
    pressing.current = true;
    void pagePress(profileId, button);
  };
  const up = () => {
    if (!pressing.current) return;
    pressing.current = false;
    pageRelease();
  };
  useEffect(() => {
    const onBlur = () => up();
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("blur", onBlur);
      up(); // never leave the mic open behind an unmounted button
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const label = t("paging.holdToTalk", { label: button.label });
  const live = phase === "talking";
  const state =
    phase === "connecting" ? t("paging.connecting") : phase === "talking" ? t("paging.talking") : phase === "closing" ? t("paging.released") : t("paging.hold");
  const tone =
    phase === "talking"
      ? "bg-accent text-white ring-4 ring-accent/40"
      : phase === "connecting"
        ? "bg-accent/70 text-white animate-pulse"
        : phase === "closing"
          ? "bg-surface-3 text-muted"
          : "bg-surface-2";

  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={phase === "connecting" || phase === "talking"}
      disabled={!ready && phase === "idle"}
      data-phase={phase}
      onPointerDown={(e) => {
        if (e.button > 0) return;
        e.preventDefault();
        try {
          e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
          /* not capturable: up/cancel still end the press */
        }
        down();
      }}
      onPointerUp={() => {
        pointerEndAt.current = Date.now();
        up();
      }}
      onPointerCancel={() => {
        pointerEndAt.current = Date.now();
        up();
      }}
      onLostPointerCapture={up}
      onKeyDown={(e) => {
        if ((e.key === " " || e.key === "Enter") && !e.repeat) {
          e.preventDefault();
          down();
        }
      }}
      onKeyUp={(e) => {
        if (e.key === " " || e.key === "Enter") {
          e.preventDefault();
          up();
        }
      }}
      onBlur={up}
      onClick={(e) => e.preventDefault()} // a bare click (assistive tech) does nothing: holding is the gesture
      onContextMenu={(e) => e.preventDefault()}
      className={`touch-none select-none transition active:scale-[0.98] disabled:opacity-50 ${tone} ${
        compact
          ? "flex h-11 shrink-0 items-center gap-2 rounded-full px-4 text-sm font-medium"
          : "flex min-h-24 w-full flex-col items-center justify-center gap-1 rounded-3xl px-4 py-3"
      }`}
    >
      {compact ? (
        <>
          <Radio size={16} aria-hidden="true" />
          <span className="max-w-[8rem] truncate">{button.label}</span>
          {live && <MicLevel className="w-10" />}
        </>
      ) : (
        <>
          <span className="flex items-center gap-2 text-lg font-semibold">
            <Mic size={22} aria-hidden="true" />
            <span className="truncate">{button.label}</span>
          </span>
          <span className="text-sm opacity-80" aria-live="polite">
            {state}
          </span>
          <span className="h-1.5">{live && <MicLevel />}</span>
        </>
      )}
    </button>
  );
}
