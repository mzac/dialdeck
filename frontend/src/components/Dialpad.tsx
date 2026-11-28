import { useRef } from "react";
import { haptic } from "../lib/haptics";
import { keyBeep, unlockAudio } from "../phone/tones";

const SPOKEN: Record<string, string> = { "*": "star", "#": "pound", "0": "0 plus" };
const spoken = (k: string, letters: string) => SPOKEN[k] ?? (letters ? `${k} ${letters}` : k);

const KEYS: [string, string][] = [
  ["1", ""], ["2", "ABC"], ["3", "DEF"],
  ["4", "GHI"], ["5", "JKL"], ["6", "MNO"],
  ["7", "PQRS"], ["8", "TUV"], ["9", "WXYZ"],
  ["*", ""], ["0", "+"], ["#", ""],
];

/** Phone-style keypad. Long-press 0 for "+". Sized to stay thumb-friendly on small phones. */
export default function Dialpad({ onKey, dark = false }: { onKey: (k: string) => void; dark?: boolean }) {
  const timer = useRef<number | null>(null);
  const handled = useRef(true); // true once this press has produced its key
  const pointer = useRef(false); // a pointer press is in flight: its click must not repeat the key

  // Beep and register the key on touch-down, like a real phone. Only "0" waits for
  // release, because a long press on it means "+".
  const down = (e: React.PointerEvent, k: string) => {
    e.preventDefault();
    pointer.current = true;
    keyBeep(k);
    haptic("tap");
    if (k === "0") {
      handled.current = false;
      timer.current = window.setTimeout(() => {
        handled.current = true;
        haptic("tap");
        onKey("+");
      }, 500);
    } else {
      onKey(k);
    }
  };
  const up = (k: string) => {
    unlockAudio(); // iOS only starts audio from tap-release gestures
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (k === "0" && !handled.current) onKey("0");
    handled.current = true;
  };
  const cancel = (k: string) => {
    pointer.current = false;
    up(k);
  };
  // Keyboard (Enter/Space) and assistive tech send a bare click with no pointer events.
  const click = (k: string) => {
    if (pointer.current) {
      pointer.current = false;
      return;
    }
    keyBeep(k);
    haptic("tap");
    onKey(k);
  };

  return (
    <div dir="ltr" className="mx-auto grid w-full max-w-[19rem] grid-cols-3 gap-x-6 gap-y-3 select-none">
      {KEYS.map(([k, letters]) => (
        <button
          key={k}
          type="button"
          aria-label={spoken(k, letters)}
          onPointerDown={(e) => down(e, k)}
          onPointerUp={() => up(k)}
          onPointerCancel={() => cancel(k)}
          onClick={() => click(k)}
          onContextMenu={(e) => e.preventDefault()}
          className={`mx-auto flex aspect-square w-full max-w-[4.75rem] touch-manipulation flex-col items-center justify-center rounded-full transition active:scale-95 ${
            dark ? "bg-white/10 text-white active:bg-white/25" : "bg-surface-2 active:bg-surface-3"
          }`}
        >
          <span className="text-[1.75rem] leading-none font-light">{k}</span>
          <span className={`mt-0.5 h-3 text-[0.6rem] font-semibold tracking-widest ${dark ? "text-white/60" : "text-muted"}`}>
            {letters}
          </span>
        </button>
      ))}
    </div>
  );
}
