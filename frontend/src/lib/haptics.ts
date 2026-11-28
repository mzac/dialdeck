const KEY = "dialdeck.haptics";
const PATTERNS = { tap: 8, success: [12, 40, 12], warning: [30, 50, 30] } as const;

export function hapticsEnabled(): boolean {
  try {
    return localStorage.getItem(KEY) !== "0";
  } catch {
    return true;
  }
}

/** User toggle (stored per browser). */
export function setHapticsEnabled(on: boolean) {
  try {
    localStorage.setItem(KEY, on ? "1" : "0");
  } catch {
    /* ignore */
  }
}

/** True where vibration exists (Android Chrome); iOS Safari has none. Use to show a settings toggle. */
export const hapticsSupported = () => typeof navigator !== "undefined" && typeof navigator.vibrate === "function";

/** Short vibration feedback. No-op without navigator.vibrate, when disabled, or with reduced motion. */
export function haptic(kind: keyof typeof PATTERNS = "tap") {
  try {
    if (!hapticsSupported() || !hapticsEnabled()) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    navigator.vibrate(PATTERNS[kind] as number | number[]);
  } catch {
    /* ignore */
  }
}
