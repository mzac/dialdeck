import { Lightbulb, X } from "lucide-react";
import { useState } from "react";
import { type MessageKey, useT } from "../lib/i18n";
import { uget, uset } from "../lib/storage";

const KEY = "tips.last"; // "<day number>:<tip index>"
const TIPS: MessageKey[] = ["onboarding.tips.1", "onboarding.tips.2", "onboarding.tips.3", "onboarding.tips.4", "onboarding.tips.5", "onboarding.tips.6"];
// Tip 1 mentions the keyboard: only on devices with a fine pointer (desktop-like).
const hasKeyboard = () => typeof window !== "undefined" && !!window.matchMedia?.("(pointer: fine)").matches;
const day = () => Math.floor(Date.now() / 86_400_000);

/** Which tip to show: none when one was shown or dismissed today, else the next in rotation. Exported for tests. */
export function nextTip(last: string | null, today: number): number | null {
  const [d, i] = (last ?? "").split(":").map(Number);
  if (d === today) return null;
  const next = Number.isFinite(i) ? (i + 1) % TIPS.length : 0;
  return next;
}

/** One-line rotating tip for the Phone empty state: at most one per day, dismissible. Renders nothing otherwise. */
export default function Tips() {
  const t = useT();
  const [idx, setIdx] = useState<number | null>(() => {
    let n = nextTip(uget(KEY), day());
    if (n === 0 && !hasKeyboard()) n = 1;
    if (n !== null) uset(KEY, `${day()}:${n}`);
    return n;
  });
  if (idx === null) return null;
  return (
    <div role="note" aria-label={t("onboarding.tips.label")} className="flex items-center gap-2 rounded-lg bg-surface-2 px-3 py-2 text-sm text-muted">
      <Lightbulb size={16} className="shrink-0 text-accent" aria-hidden="true" />
      <span className="min-w-0 flex-1">{t(TIPS[idx])}</span>
      <button type="button" aria-label={t("onboarding.tips.dismiss")} className="shrink-0 p-1" onClick={() => setIdx(null)}>
        <X size={16} />
      </button>
    </div>
  );
}
