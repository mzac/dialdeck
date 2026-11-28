// "You're muted" reminder: pure detector + the on/off setting (Settings -> Audio).
const KEY = "dialdeck.muteReminder";
export const SPEECH_RMS = 0.02; // ~ -34 dBFS; the fake test tone is far above it
export const SPEECH_MS = 1500;
export const REARM_MS = 30000;

export function reminderEnabled(): boolean {
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}
export function setReminderEnabled(on: boolean) {
  try {
    if (on) localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, "off");
  } catch {
    /* ignore */
  }
}

/** Feed it levels while muted; returns true once, after speech has lasted SPEECH_MS, then stays quiet for REARM_MS. */
export class ReminderDetector {
  private since = 0;
  private quietUntil = 0;
  feed(level: number, muted: boolean, now = Date.now()): boolean {
    if (!muted || level < SPEECH_RMS) {
      this.since = 0;
      return false;
    }
    if (now < this.quietUntil) return false;
    this.since ||= now;
    if (now - this.since < SPEECH_MS) return false;
    this.since = 0;
    this.quietUntil = now + REARM_MS;
    return true;
  }
  rearmNow() {
    this.quietUntil = 0;
    this.since = 0;
  }
}
