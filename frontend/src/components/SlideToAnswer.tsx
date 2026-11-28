import { Phone } from "lucide-react";
import { useRef, useState } from "react";
import { isRtl, useLocale, useT } from "../lib/i18n";
import { type LooseT } from "../lib/ringStyle";

const THRESHOLD = 0.85; // fraction of the track that counts as "answered"
const STEP = 0.25;

/**
 * Drag the handle to the end to answer (#38). Keyboard: ArrowRight/ArrowLeft move it (flipped in RTL), Enter or Space
 * answers outright. The track mirrors in right-to-left languages.
 */
export default function SlideToAnswer({ onAnswer, label }: { onAnswer: () => void; label?: string }) {
  const t = useT() as unknown as LooseT;
  useLocale();
  const text = label ?? t("incoming.slide");
  const track = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; start: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [pos, setPos] = useState(0); // 0..1 toward the answering end
  const rtl = isRtl(document.documentElement.lang || "en") || document.documentElement.dir === "rtl";
  const sign = rtl ? -1 : 1;
  const HANDLE = 56;

  const room = () => Math.max(1, (track.current?.clientWidth ?? 280) - HANDLE);
  const finish = (p: number) => {
    if (p >= THRESHOLD) {
      setPos(1);
      onAnswer();
    } else setPos(0);
  };

  return (
    <div
      ref={track}
      role="slider"
      tabIndex={0}
      aria-label={text}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(pos * 100)}
      aria-valuetext={text}
      className="relative flex h-14 w-full touch-none items-center overflow-hidden rounded-full bg-white/15 select-none focus-visible:ring-2 focus-visible:ring-white/80 focus-visible:outline-none"
      onKeyDown={(e) => {
        const toward = rtl ? "ArrowLeft" : "ArrowRight";
        const away = rtl ? "ArrowRight" : "ArrowLeft";
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onAnswer();
        } else if (e.key === toward) {
          e.preventDefault();
          const p = Math.min(1, pos + STEP);
          setPos(p);
          if (p >= THRESHOLD) onAnswer();
        } else if (e.key === away) {
          e.preventDefault();
          setPos(Math.max(0, pos - STEP));
        }
      }}
      onPointerDown={(e) => {
        (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
        drag.current = { x: e.clientX, start: pos };
        setDragging(true);
      }}
      onPointerMove={(e) => {
        if (!drag.current) return;
        setPos(Math.min(1, Math.max(0, drag.current.start + ((e.clientX - drag.current.x) * sign) / room())));
      }}
      onPointerUp={() => {
        if (!drag.current) return;
        drag.current = null;
        setDragging(false);
        finish(pos);
      }}
      onPointerCancel={() => {
        drag.current = null;
        setDragging(false);
        setPos(0);
      }}
    >
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 flex items-center justify-center ps-14 text-sm text-white/80"
        style={{ opacity: 1 - pos }}
      >
        {text}
      </span>
      <span
        aria-hidden="true"
        className="pointer-events-none absolute flex h-14 w-14 items-center justify-center rounded-full bg-green-500 shadow-lg"
        style={{ insetInlineStart: 0, transform: `translateX(${pos * room() * sign}px)`, transition: dragging ? "none" : "transform 150ms" }}
      >
        <Phone size={26} fill="currentColor" />
      </span>
    </div>
  );
}
