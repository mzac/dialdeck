import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useT } from "../lib/i18n";

/** Motion CSS (sheet slide-up, page fade, ringing pulse -> timer morph). Everything is off under reduced motion. */
export const MOTION_CSS = `
@keyframes dd-sheet-up{from{transform:translateY(100%)}to{transform:none}}
@keyframes dd-fade{from{opacity:0}to{opacity:1}}
@keyframes dd-morph{from{opacity:0;transform:scale(.85)}to{opacity:1;transform:none}}
@keyframes dd-ring{0%{transform:scale(.8);opacity:.9}100%{transform:scale(2.2);opacity:0}}
.dd-sheet{animation:dd-sheet-up .22s ease-out}
.dd-backdrop{animation:dd-fade .18s ease-out}
.dd-page-in{animation:dd-fade .18s ease-out}
.dd-morph-in{animation:dd-morph .28s ease-out}
.dd-ring-dot{animation:dd-ring 1.3s ease-out infinite}
::view-transition-old(root),::view-transition-new(root){animation-duration:.16s}
@media (prefers-reduced-motion:reduce){
.dd-sheet,.dd-backdrop,.dd-page-in,.dd-morph-in,.dd-ring-dot{animation:none!important}
::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none!important}
}`;

export const prefersReducedMotion = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),summary,[tabindex]:not([tabindex="-1"])';
const DISMISS_PX = 90;

/**
 * The one bottom sheet (#149): portal + backdrop, `role="dialog"` + `aria-modal`, Esc and backdrop tap close it, Tab is
 * trapped inside, focus returns to the trigger on close, the bottom edge respects the safe area, and the handle bar can
 * be dragged down to dismiss. Pass `onSubmit` to render the panel as a `<form>`.
 */
export default function Sheet({
  label,
  onClose,
  children,
  onSubmit,
  className = "max-w-md",
  z = "z-40",
  returnFocus,
  initialFocus,
}: {
  label: string;
  onClose: () => void;
  children: ReactNode;
  onSubmit?: (e: FormEvent<HTMLFormElement>) => void;
  className?: string;
  z?: string;
  /** Where focus goes on close when the opener is gone (a sheet opened from another sheet's button). */
  returnFocus?: () => HTMLElement | null;
  /** Element to focus on open instead of the first focusable one (e.g. the confirm button of a confirmation). */
  initialFocus?: React.RefObject<HTMLElement | null>;
}) {
  const t = useT();
  const panel = useRef<HTMLDivElement & HTMLFormElement>(null);
  const [trigger] = useState<Element | null>(() => document.activeElement);
  const [drag, setDrag] = useState(0);
  const start = useRef<number | null>(null);
  const close = useRef(onClose);
  close.current = onClose;
  const returnFocusRef = useRef(returnFocus);
  returnFocusRef.current = returnFocus;

  useEffect(() => {
    const el = panel.current;
    if (initialFocus?.current) initialFocus.current.focus();
    else if (el && !el.contains(document.activeElement)) el.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    return () => {
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
      else returnFocusRef.current?.()?.focus();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- initial focus only, on open
  }, [trigger]);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      close.current();
    } else if (e.key === "Tab" && panel.current) {
      const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((n) => n.offsetParent !== null || n === document.activeElement);
      if (items.length === 0) return;
      const first = items[0]!;
      const last = items[items.length - 1]!;
      const cur = document.activeElement;
      if (e.shiftKey && (cur === first || !panel.current.contains(cur))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (cur === last || !panel.current.contains(cur))) {
        e.preventDefault();
        first.focus();
      }
    }
  };

  const Panel = (onSubmit ? "form" : "div") as "div";
  return createPortal(
    <div
      className={`dd-backdrop fixed inset-0 ${z} flex items-end justify-center bg-black/50 md:items-center`}
      onClick={(e) => {
        e.stopPropagation();
        if (e.target === e.currentTarget) onClose();
      }}
      onKeyDown={onKeyDown}
    >
      <style>{MOTION_CSS}</style>
      <Panel
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        onSubmit={onSubmit as unknown as React.FormEventHandler<HTMLDivElement>}
        style={drag ? { transform: `translateY(${drag}px)`, transition: "none" } : undefined}
        className={`dd-sheet pb-safe max-h-[92dvh] w-full space-y-3 overflow-y-auto rounded-t-2xl bg-surface p-4 shadow-xl md:rounded-2xl ${className}`}
      >
        <div
          aria-hidden="true"
          className="-mt-2 flex touch-none justify-center pb-1 md:hidden"
          onPointerDown={(e) => {
            start.current = e.clientY;
            e.currentTarget.setPointerCapture?.(e.pointerId);
          }}
          onPointerMove={(e) => start.current !== null && setDrag(Math.max(0, e.clientY - start.current))}
          onPointerUp={() => {
            const d = drag;
            start.current = null;
            setDrag(0);
            if (d > DISMISS_PX) close.current();
          }}
          onPointerCancel={() => {
            start.current = null;
            setDrag(0);
          }}
          title={t("motion.sheet.drag")}
        >
          <span className="h-1 w-10 rounded-full bg-border" />
        </div>
        {children}
      </Panel>
    </div>,
    document.body,
  );
}
