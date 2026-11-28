import { useEffect } from "react";
import { useToasts } from "../lib/toast";

/** Renders the head of the toast queue above the tab bar. Mount once in App. */
export default function Toaster() {
  const head = useToasts((s) => s.queue[0]);
  const dismiss = useToasts((s) => s.dismiss);
  useEffect(() => {
    if (!head) return;
    const t = window.setTimeout(() => dismiss(head.id), head.ms);
    return () => clearTimeout(t);
  }, [head, dismiss]);
  return (
    <div
      className="pointer-events-none fixed inset-x-0 bottom-0 z-50 flex justify-center px-4 pb-[calc(4.5rem+env(safe-area-inset-bottom))] md:pb-6"
      role="status"
      aria-live="polite"
    >
      {head && (
        <div key={head.id} className="pointer-events-auto flex max-w-md items-center gap-3 rounded-xl bg-text px-4 py-2.5 text-sm text-bg shadow-lg">
          <span className="min-w-0 flex-1">{head.text}</span>
          {head.action && (
            <button
              aria-label={head.action.label}
              className="shrink-0 rounded-md px-2 py-1 font-semibold text-accent"
              onClick={() => {
                head.action!.run();
                dismiss(head.id);
              }}
            >
              {head.action.label}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
