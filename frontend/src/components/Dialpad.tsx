import { keyBeep } from "../phone/tones";

const KEYS: [string, string][] = [
  ["1", ""], ["2", "ABC"], ["3", "DEF"],
  ["4", "GHI"], ["5", "JKL"], ["6", "MNO"],
  ["7", "PQRS"], ["8", "TUV"], ["9", "WXYZ"],
  ["*", ""], ["0", "+"], ["#", ""],
];

/** Phone-style keypad. Long-press 0 for "+". Sized to stay thumb-friendly on small phones. */
export default function Dialpad({ onKey, dark = false }: { onKey: (k: string) => void; dark?: boolean }) {
  let pressTimer: number | null = null;
  let longPressed = false;

  const down = (k: string) => {
    longPressed = false;
    if (k === "0") {
      pressTimer = window.setTimeout(() => {
        longPressed = true;
        onKey("+");
      }, 500);
    }
  };
  const up = (k: string) => {
    if (pressTimer) clearTimeout(pressTimer);
    pressTimer = null;
    if (!longPressed) {
      keyBeep(k);
      onKey(k);
    }
  };

  return (
    <div className="mx-auto grid w-full max-w-[19rem] grid-cols-3 gap-x-6 gap-y-3 select-none">
      {KEYS.map(([k, letters]) => (
        <button
          key={k}
          type="button"
          aria-label={k}
          onPointerDown={() => down(k)}
          onPointerUp={() => up(k)}
          onPointerLeave={() => pressTimer && clearTimeout(pressTimer)}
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
