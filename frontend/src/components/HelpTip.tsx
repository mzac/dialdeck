import { CircleHelp } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { useT } from "../lib/i18n";

/** A small `?` button that opens a short explanation next to a technical field. Keep texts to a sentence or two. */
export default function HelpTip({ field, children }: { field: string; children: ReactNode }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent | TouchEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("touchstart", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("touchstart", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <span ref={box} className="relative inline-flex align-middle">
      <button
        type="button"
        aria-label={t("onboarding.help.label", { field })}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        className="inline-flex h-6 w-6 items-center justify-center rounded-full text-muted hover:text-accent"
        onClick={() => setOpen((o) => !o)}
      >
        <CircleHelp size={16} />
      </button>
      {open && (
        <span id={id} role="note" className="absolute start-0 top-full z-30 mt-1 w-64 max-w-[80vw] rounded-lg border border-border bg-surface p-3 text-xs font-normal normal-case text-fg shadow-lg">
          {children}
        </span>
      )}
    </span>
  );
}
