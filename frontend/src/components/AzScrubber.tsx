import { useT } from "../lib/i18n";
import { useRef, useState } from "react";

/**
 * Side rail for jumping through an alphabetical list. Touch/pointer: press and drag along the rail. Keyboard: the rail
 * is one tab stop; Up/Down move between letters that exist (Home/End for the ends) and jump as they go.
 */
export default function AzScrubber({ letters, onJump }: { letters: string[]; onJump: (letter: string) => void }) {
  const t = useT();
  const [cur, setCur] = useState(letters[0] ?? "");
  const rail = useRef<HTMLDivElement>(null);
  const all = letters; // letters present, in list order

  const go = (l: string) => {
    if (!l) return;
    setCur(l);
    onJump(l);
  };
  const fromPoint = (y: number) => {
    const r = rail.current?.getBoundingClientRect();
    if (!r || all.length === 0) return;
    const i = Math.min(all.length - 1, Math.max(0, Math.floor(((y - r.top) / r.height) * all.length)));
    if (all[i] !== cur) go(all[i]);
  };

  return (
    <div
      ref={rail}
      data-no-ptr=""
      role="toolbar"
      aria-orientation="vertical"
      aria-label={t("directory.az.aria")}
      tabIndex={0}
      className="fixed top-1/2 right-0.5 z-20 flex max-h-[70dvh] -translate-y-1/2 touch-none flex-col items-center rounded-full bg-surface-2/80 px-1 py-1 text-[10px] leading-tight font-semibold text-accent backdrop-blur select-none focus-visible:ring-2 focus-visible:ring-accent"
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        fromPoint(e.clientY);
      }}
      onPointerMove={(e) => e.buttons > 0 && fromPoint(e.clientY)}
      onKeyDown={(e) => {
        const i = Math.max(0, all.indexOf(cur));
        const next = e.key === "ArrowDown" ? all[Math.min(all.length - 1, i + 1)] : e.key === "ArrowUp" ? all[Math.max(0, i - 1)] : e.key === "Home" ? all[0] : e.key === "End" ? all[all.length - 1] : "";
        if (next) {
          e.preventDefault();
          go(next);
        } else if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          go(cur);
        }
      }}
    >
      {all.map((l) => (
        <span key={l} aria-current={l === cur ? "true" : undefined} className={`px-1 ${l === cur ? "rounded bg-accent text-white" : ""}`}>
          {l}
        </span>
      ))}
    </div>
  );
}
