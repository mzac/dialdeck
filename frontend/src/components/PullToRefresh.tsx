import { Loader2 } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";
import { useT } from "../lib/i18n";

const THRESHOLD = 64;

/** The nearest scrolling ancestor of `el` (or null): pulling only starts when that is at its top. */
function scroller(el: HTMLElement | null): HTMLElement | null {
  for (let n = el; n; n = n.parentElement) {
    const oy = getComputedStyle(n).overflowY;
    if ((oy === "auto" || oy === "scroll") && n.scrollHeight > n.clientHeight) return n;
  }
  return null;
}

/** Touch-only pull-down to refresh (#148): it listens to touch events only, so mouse and keyboard are unaffected. */
export default function PullToRefresh({ onRefresh, children }: { onRefresh: () => Promise<unknown> | void; children: ReactNode }) {
  const t = useT();
  const [pull, setPull] = useState(0);
  const [busy, setBusy] = useState(false);
  const y0 = useRef<number | null>(null);
  const scrollEl = useRef<HTMLElement | null>(null);

  const end = () => {
    const armed = pull >= THRESHOLD && y0.current !== null;
    y0.current = null;
    setPull(0);
    if (!armed || busy) return;
    setBusy(true);
    void Promise.resolve(onRefresh()).finally(() => setBusy(false));
  };

  return (
    <div
      onTouchStart={(e) => {
        const target = e.target as HTMLElement;
        const s = scroller(target);
        scrollEl.current = s;
        y0.current = target.closest("[data-no-ptr]") ? null : !s || s.scrollTop <= 0 ? e.touches[0]!.clientY : null;
      }}
      onTouchMove={(e) => {
        if (y0.current === null) return;
        if (scrollEl.current && scrollEl.current.scrollTop > 0) {
          y0.current = null;
          return setPull(0);
        }
        const d = e.touches[0]!.clientY - y0.current;
        if (d <= 0) return setPull(0);
        setPull(Math.min(d * 0.5, THRESHOLD * 1.5));
      }}
      onTouchEnd={end}
      onTouchCancel={() => {
        y0.current = null;
        setPull(0);
      }}
    >
      <div
        role="status"
        aria-label={busy ? t("motion.refreshing") : undefined}
        className="flex items-center justify-center overflow-hidden text-muted"
        style={{ height: busy ? 32 : pull, transition: pull ? "none" : "height .2s" }}
      >
        {(busy || pull > 8) && <Loader2 size={18} className={busy ? "animate-spin" : ""} style={busy ? undefined : { transform: `rotate(${pull * 4}deg)` }} />}
      </div>
      {children}
    </div>
  );
}
