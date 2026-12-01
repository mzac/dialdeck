import { useRef } from "react";
import { haptic } from "../lib/haptics";
import { keyBeep, unlockAudio } from "../phone/tones";
import { keyTonesOn } from "../lib/tabs";
import { useT } from "../lib/i18n";


const KEYS: [string, string][] = [
  ["1", ""], ["2", "ABC"], ["3", "DEF"],
  ["4", "GHI"], ["5", "JKL"], ["6", "MNO"],
  ["7", "PQRS"], ["8", "TUV"], ["9", "WXYZ"],
  ["*", ""], ["0", "+"], ["#", ""],
];

/**
 * Phone-style keypad. Long-press 0 for "+" (and any key listed in `longPress`, e.g. 1 for voicemail).
 * With `holdTone`, nothing is typed on touch-down: the key is delivered on release with how long it was held,
 * so the in-call keypad can send a long tone (#67). Sized to stay thumb-friendly on small phones.
 */
export default function Dialpad({
  onKey,
  dark = false,
  longPress,
  holdTone,
}: {
  onKey: (k: string) => void;
  dark?: boolean;
  longPress?: Partial<Record<string, () => void>>;
  holdTone?: (k: string, pressMs: number) => void;
}) {
  const t = useT();
  const spoken = (k: string, letters: string) =>
    k === "*" ? t("call.key.star") : k === "#" ? t("call.key.pound") : k === "0" ? t("call.key.zero") : letters ? t("call.key.letters", { key: k, letters }) : k;
  const timer = useRef<number | null>(null);
  const handled = useRef(true); // true once this press has produced its key
  const pressing = useRef(false); // a pointer press is in flight (between pointerdown and its up/cancel/leave)
  const pointerEndAt = useRef(0); // when the last pointer press ended: the click that follows must not repeat the key
  const pressedAt = useRef(0);
  const longFor = (k: string) => longPress?.[k] ?? (k === "0" && !holdTone ? () => onKey("+") : undefined);

  // Beep and register the key on touch-down, like a real phone. Keys with a long-press action (and every key in
  // hold-tone mode) wait for release, because how long they are held decides what they do.
  const down = (e: React.PointerEvent, k: string) => {
    e.preventDefault();
    pressing.current = true;
    if (keyTonesOn()) keyBeep(k);
    haptic("tap");
    pressedAt.current = Date.now();
    const lp = longFor(k);
    if (holdTone || lp) {
      handled.current = false;
      if (lp && !holdTone) {
        timer.current = window.setTimeout(() => {
          handled.current = true;
          haptic("tap");
          lp();
        }, 500);
      }
    } else {
      onKey(k);
    }
  };
  const up = (k: string) => {
    if (!pressing.current) return;
    pressing.current = false;
    pointerEndAt.current = Date.now();
    unlockAudio(); // iOS only starts audio from tap-release gestures
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (!handled.current) {
      if (holdTone) holdTone(k, Date.now() - pressedAt.current);
      else onKey(k);
    }
    handled.current = true;
  };
  // Touch browsers fire pointerleave right after pointerup and before click; up() ignores it once the press ended.
  const cancel = (k: string) => up(k);
  // Keyboard (Enter/Space) and assistive tech send a bare click with no pointer events.
  const click = (k: string) => {
    if (pressing.current || Date.now() - pointerEndAt.current < 1000) return;
    if (keyTonesOn()) keyBeep(k);
    haptic("tap");
    if (holdTone) holdTone(k, 0);
    else onKey(k);
  };

  return (
    <div dir="ltr" className="dialpad mx-auto grid w-full max-w-[19rem] grid-cols-3 gap-x-6 gap-y-3 select-none">
      {KEYS.map(([k, letters]) => (
        <button
          key={k}
          type="button"
          aria-label={spoken(k, letters)}
          onPointerDown={(e) => down(e, k)}
          onPointerUp={() => up(k)}
          onPointerCancel={() => cancel(k)}
          onPointerLeave={() => cancel(k)}
          onClick={() => click(k)}
          onContextMenu={(e) => e.preventDefault()}
          className={`dialpad-key mx-auto flex aspect-square w-full touch-manipulation flex-col items-center justify-center rounded-full transition active:scale-90 ${
            dark ? "bg-white/10 text-white active:bg-white/40" : "bg-surface-2 active:bg-accent/30"
          }`}
        >
          <span className="dialpad-digit leading-none font-light">{k}</span>
          <span className={`dialpad-letters mt-0.5 h-3 text-[0.6rem] font-semibold tracking-widest ${dark ? "text-white/60" : "text-muted"}`}>
            {letters}
          </span>
        </button>
      ))}
    </div>
  );
}
