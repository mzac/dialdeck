import { create } from "zustand";
import { useApp } from "../store";

export type ToastTone = "info" | "success" | "warn" | "error";
export type ToastOpts = { action?: { label: string; run: () => void }; ms?: number; tone?: ToastTone };
export type ToastItem = { id: number; text: string; action?: ToastOpts["action"]; ms: number; tone: ToastTone };

type ToastState = { queue: ToastItem[]; dismiss: (id: number) => void };

let seq = 0;
// Each toast owns its timer, so a queued undoable commits on time even when others are showing.
const timers = new Map<number, { h: number; left: number; at: number }>();
const clearTimer = (id: number) => {
  const t = timers.get(id);
  if (t) clearTimeout(t.h);
  timers.delete(id);
};
const arm = (id: number, ms: number) => {
  timers.set(id, { h: window.setTimeout(() => useToasts.getState().dismiss(id), ms), left: ms, at: Date.now() });
};

export const useToasts = create<ToastState>((set) => ({
  queue: [],
  dismiss: (id) => {
    clearTimer(id);
    set((s) => ({ queue: s.queue.filter((t) => t.id !== id) }));
  },
}));

/** Hold a toast on screen while it is hovered or focused (WCAG 2.2.1). */
export function pauseToast(id: number) {
  const t = timers.get(id);
  if (!t) return;
  clearTimeout(t.h);
  timers.set(id, { ...t, h: 0, left: Math.max(1000, t.left - (Date.now() - t.at)) });
}
export function resumeToast(id: number) {
  const t = timers.get(id);
  if (t && t.h === 0) arm(id, t.left);
}

/** Show a toast (all pending ones are listed). Returns its id. Mount <Toaster/> once in App. */
export function toast(text: string, opts: ToastOpts = {}): number {
  const id = ++seq;
  const ms = opts.ms ?? 4000;
  useToasts.setState((s) => ({ queue: [...s.queue, { id, text, action: opts.action, ms, tone: opts.tone ?? "info" }] }));
  arm(id, ms);
  return id;
}

type Pending = { uid: number | undefined; drop: () => void };
const pending = new Set<Pending>();
const currentUid = () => useApp.getState().user?.id;

/** When the signed-in user changes (logout, expiry, other account): drop pending undoables unrun and clear the toasts. */
let lastUid = currentUid();
useApp.subscribe((s) => {
  const uid = s.user?.id;
  if (uid === lastUid) return;
  lastUid = uid;
  for (const p of [...pending]) if (p.uid !== uid) p.drop();
  for (const t of useToasts.getState().queue) clearTimer(t.id);
  useToasts.setState({ queue: [] });
});

/**
 * Hide something now and really do it after `ms` unless the user taps Undo.
 * `commit` runs on timeout, or on pagehide (with `keepalive: true` so the request survives the unload); `restore` runs on Undo.
 * It never runs for a different signed-in user than the one who started it.
 */
export function undoable(text: string, commit: (ctx: { keepalive: boolean }) => void | Promise<unknown>, restore: () => void, ms = 5000) {
  let done = false;
  const uid = currentUid();
  const entry: Pending = { uid, drop: () => cleanup() };
  const cleanup = () => {
    done = true;
    pending.delete(entry);
    window.removeEventListener("pagehide", onHide);
    unsub();
  };
  const finish = (keepalive: boolean) => {
    if (done) return;
    cleanup();
    if (currentUid() !== uid) return;
    void Promise.resolve(commit({ keepalive })).catch(() => {});
  };
  const onHide = () => finish(true);
  pending.add(entry);
  window.addEventListener("pagehide", onHide);
  const id = toast(text, {
    ms,
    action: {
      label: "Undo",
      run: () => {
        if (done) return;
        cleanup();
        restore();
      },
    },
  });
  const unsub = useToasts.subscribe((s) => {
    if (!s.queue.some((t) => t.id === id)) finish(false);
  });
}
