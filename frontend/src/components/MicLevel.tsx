import { useEffect, useRef } from "react";
import { useT } from "../lib/i18n";
import { acquireMic } from "../lib/micMonitor";

/** Tiny live input meter (role="meter"). Mount it only while the mic is in use; it releases the analyser on unmount. */
export default function MicLevel({ muted = false, className = "" }: { muted?: boolean; className?: string }) {
  const t = useT();
  const bar = useRef<HTMLSpanElement>(null);
  const root = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    return acquireMic((lvl) => {
      const pct = Math.min(100, Math.round(Math.sqrt(lvl) * 140)); // sqrt: quiet speech still moves it
      if (bar.current) bar.current.style.width = `${pct}%`;
      root.current?.setAttribute("aria-valuenow", String(pct));
    });
  }, []);
  return (
    <span
      ref={root}
      role="meter"
      aria-label={t("call.micLevel")}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={0}
      className={`block h-1.5 w-24 overflow-hidden rounded-full bg-white/15 ${muted ? "opacity-50" : ""} ${className}`}
    >
      <span ref={bar} className={`block h-full w-0 rounded-full transition-[width] duration-100 ${muted ? "bg-amber-300" : "bg-green-400"}`} />
    </span>
  );
}
