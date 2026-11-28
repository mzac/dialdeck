import { pauseToast, resumeToast, useToasts } from "../lib/toast";

/** Renders pending toasts above the tab bar (each has its own timer; hover or focus pauses it). Mount once in App. */
export default function Toaster() {
  const queue = useToasts((s) => s.queue);
  const dismiss = useToasts((s) => s.dismiss);
  return (
    <div
      className="pointer-events-none fixed inset-x-0 bottom-0 z-50 flex flex-col items-center gap-2 px-4 pb-[calc(4.5rem+env(safe-area-inset-bottom))] md:pb-6"
      role="status"
      aria-live="polite"
    >
      {queue.map((t) => (
        <div
          key={t.id}
          onMouseEnter={() => pauseToast(t.id)}
          onMouseLeave={() => resumeToast(t.id)}
          onFocus={() => pauseToast(t.id)}
          onBlur={() => resumeToast(t.id)}
          className="pointer-events-auto flex max-w-md items-center gap-3 rounded-xl bg-text px-4 py-2.5 text-sm text-bg shadow-lg"
        >
          <span className="min-w-0 flex-1">{t.text}</span>
          {t.action && (
            <button
              aria-label={t.action.label}
              className="shrink-0 rounded-md px-2 py-1 font-semibold text-accent"
              onClick={() => {
                t.action!.run();
                dismiss(t.id);
              }}
            >
              {t.action.label}
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
