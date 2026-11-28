import { create } from "zustand";

export type ToastTone = "info" | "success" | "warn" | "error";
export type ToastOpts = { action?: { label: string; run: () => void }; ms?: number; tone?: ToastTone };
export type ToastItem = { id: number; text: string; action?: ToastOpts["action"]; ms: number; tone: ToastTone };

type ToastState = { queue: ToastItem[]; dismiss: (id: number) => void };

let seq = 0;
export const useToasts = create<ToastState>((set) => ({
  queue: [],
  dismiss: (id) => set((s) => ({ queue: s.queue.filter((t) => t.id !== id) })),
}));

/** Show a toast (one at a time, extras queue up). Returns its id. Mount <Toaster/> once in App. */
export function toast(text: string, opts: ToastOpts = {}): number {
  const id = ++seq;
  useToasts.setState((s) => ({ queue: [...s.queue, { id, text, action: opts.action, ms: opts.ms ?? 4000, tone: opts.tone ?? "info" }] }));
  return id;
}

/**
 * Hide something now and really do it after `ms` unless the user taps Undo.
 * `commit` runs when the toast leaves the queue (timeout) or the page is hidden; `restore` runs on Undo.
 */
export function undoable(text: string, commit: () => void | Promise<unknown>, restore: () => void, ms = 5000) {
  let done = false;
  const finish = () => {
    if (done) return;
    done = true;
    window.removeEventListener("pagehide", finish);
    unsub();
    void Promise.resolve(commit()).catch(() => {});
  };
  window.addEventListener("pagehide", finish);
  const id = toast(text, {
    ms,
    action: {
      label: "Undo",
      run: () => {
        if (done) return;
        done = true;
        window.removeEventListener("pagehide", finish);
        unsub();
        restore();
      },
    },
  });
  const unsub = useToasts.subscribe((s) => {
    if (!s.queue.some((t) => t.id === id)) finish();
  });
}
