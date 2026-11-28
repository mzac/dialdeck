import { Phone, Trash2 } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";

const THRESHOLD = 80;
const MAX = 140;

/**
 * Swipe left = delete, swipe right = call (80px threshold). Pointer events only (touch/pen; mouse users
 * have the row menu). Vertical scrolling stays with the browser. Keyboard/AT users use the kebab menu.
 */
export default function SwipeRow({ children, onDelete, onCall }: { children: ReactNode; onDelete: () => void; onCall?: () => void }) {
  const [dx, setDx] = useState(0);
  const [settling, setSettling] = useState(false);
  const g = useRef({ x: 0, y: 0, active: false, locked: false, swiped: false, id: -1, dx: 0 });
  const reduce = typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  const end = (commit: boolean) => {
    const s = g.current;
    const was = s.active && s.locked;
    s.active = false;
    s.locked = false;
    if (commit && was) {
      if (s.dx <= -THRESHOLD) onDelete();
      else if (s.dx >= THRESHOLD && onCall) onCall();
    }
    s.dx = 0;
    setSettling(true);
    setDx(0);
  };

  return (
    <div className="relative overflow-hidden">
      <div aria-hidden className={`absolute inset-0 flex items-center px-5 text-white ${dx > 0 ? "justify-start bg-ok" : dx < 0 ? "justify-end bg-danger" : ""}`}>
        {dx > 0 && (
          <span className="flex items-center gap-2">
            <Phone size={20} /> Call
          </span>
        )}
        {dx < 0 && (
          <span className="flex items-center gap-2">
            Delete <Trash2 size={20} />
          </span>
        )}
      </div>
      <div
        className="relative touch-pan-y bg-surface"
        style={{ transform: dx ? `translateX(${dx}px)` : undefined, transition: settling && !reduce ? "transform 150ms ease-out" : undefined }}
        onPointerDown={(e) => {
          if (e.pointerType === "mouse") return;
          g.current = { x: e.clientX, y: e.clientY, active: true, locked: false, swiped: false, id: e.pointerId, dx: 0 };
          setSettling(false);
        }}
        onPointerMove={(e) => {
          const s = g.current;
          if (!s.active || e.pointerId !== s.id) return;
          const mx = e.clientX - s.x;
          if (!s.locked) {
            if (Math.abs(e.clientY - s.y) > 10 && Math.abs(e.clientY - s.y) > Math.abs(mx)) {
              s.active = false; // vertical scroll
              return;
            }
            if (Math.abs(mx) < 10) return;
            s.locked = true;
            s.swiped = true;
            try {
              (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
            } catch {
              /* ignore */
            }
          }
          s.dx = Math.max(-MAX, Math.min(onCall ? MAX : 0, mx));
          setDx(s.dx);
        }}
        onPointerUp={() => end(true)}
        onPointerCancel={() => end(false)}
        onClickCapture={(e) => {
          if (g.current.swiped) {
            g.current.swiped = false;
            e.stopPropagation(); // a swipe must not also count as a tap
            e.preventDefault();
          }
        }}
      >
        {children}
      </div>
    </div>
  );
}
