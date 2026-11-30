import { Check, Phone } from "lucide-react";
import { useT } from "../lib/i18n";

export type FollowUp = { id: number; remote_number: string; remote_name: string };

/** "To call back": calls marked Follow up. Hidden when empty. */
export default function FollowUps({ items, nameOf, canCall, onCall, onDone }: { items: FollowUp[]; nameOf: (c: FollowUp) => string; canCall: boolean; onCall: (c: FollowUp) => void; onDone: (c: FollowUp) => void }) {
  const t = useT();
  if (items.length === 0) return null;
  return (
    <section aria-label={t("history.recents.followUpsLabel")} className="card mb-3 overflow-hidden">
      <div className="bg-surface-2 px-4 py-1.5 text-xs font-semibold tracking-wide text-muted uppercase">{t("history.recents.followUps")}</div>
      <ul className="max-h-44 divide-y divide-border overflow-y-auto">
        {items.map((c) => {
          const who = nameOf(c);
          return (
            <li key={c.id} className="flex items-center gap-2 ps-4 pe-1 py-1.5">
              <span className="min-w-0 flex-1 truncate font-medium">{who}</span>
              <button aria-label={t("history.recents.callTo", { who })} disabled={!canCall || !c.remote_number} onClick={() => onCall(c)} className="p-2 text-ok disabled:opacity-40">
                <Phone size={18} />
              </button>
              <button aria-label={t("history.recents.markDone", { who })} onClick={() => onDone(c)} className="p-2 text-muted">
                <Check size={18} />
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
