import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

/**
 * Windowed list with fixed-height items: only the visible slice (plus overscan) is in the DOM. Items with
 * `header` set also show as a sticky header at the top while their section is scrolled through.
 */
export type VItem = { key: string; height: number; header?: string };

export function windowRange(offsets: number[], total: number, top: number, view: number, overscan: number) {
  // binary search for the first item whose bottom edge is past `top`
  let lo = 0;
  let hi = offsets.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if ((offsets[mid + 1] ?? total) <= top) lo = mid + 1;
    else hi = mid;
  }
  let end = lo;
  while (end < offsets.length && offsets[end]! < top + view) end++;
  return { first: lo, start: Math.max(0, lo - overscan), end: Math.min(offsets.length, end + overscan) };
}

export default function VirtualList({
  items,
  render,
  onEnd,
  overscan = 6,
  className = "",
  label,
}: {
  items: VItem[];
  render: (index: number) => ReactNode;
  onEnd?: () => void;
  overscan?: number;
  className?: string;
  label?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [top, setTop] = useState(0);
  const [view, setView] = useState(600);

  const offsets: number[] = [];
  let total = 0;
  for (const it of items) {
    offsets.push(total);
    total += it.height;
  }

  const measure = useCallback(() => {
    const el = box.current;
    if (!el) return;
    setTop(el.scrollTop);
    setView(el.clientHeight || 600);
    if (onEnd && el.scrollTop + el.clientHeight >= el.scrollHeight - 400) onEnd();
  }, [onEnd]);

  useEffect(() => {
    measure();
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [measure, items.length]);

  const { first, start, end } = windowRange(offsets, total, top, view, overscan);
  // the header of the section the top edge is in
  let sticky = "";
  for (let i = Math.min(items.length - 1, first); i >= 0; i--) {
    if (items[i]!.header) {
      sticky = items[i]!.header!;
      break;
    }
  }
  const slice = [];
  for (let i = start; i < end; i++) {
    const it = items[i]!;
    slice.push(
      <li key={it.key} className="absolute inset-x-0" style={{ top: offsets[i], height: it.height }}>
        {render(i)}
      </li>,
    );
  }
  return (
    <div className={`relative ${className}`}>
      {sticky && top > 0 && <div className="pointer-events-none absolute inset-x-0 top-0 z-10 bg-surface-2 px-4 py-1.5 text-xs font-semibold tracking-wide text-muted uppercase">{sticky}</div>}
      <div ref={box} onScroll={measure} aria-label={label} className="h-full overflow-y-auto overscroll-contain">
        <ul className="relative" style={{ height: total }}>
          {slice}
        </ul>
      </div>
    </div>
  );
}
