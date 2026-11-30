import { Info, TriangleAlert, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useT } from "../lib/i18n";

type Item = { id: number; text: string; level: "info" | "warn" };
const KEY = "dd.annDismissed";

function dismissed(): number[] {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((n): n is number => typeof n === "number") : [];
  } catch {
    return [];
  }
}

/**
 * Admin announcements (#193): plain text only (React escapes it), dismissible per id. Remembering the dismissal is a
 * per-browser convenience, so storage failures are ignored. Mount once, above the page content.
 */
export default function AnnouncementBanner() {
  const t = useT();
  const [items, setItems] = useState<Item[]>([]);
  const [gone, setGone] = useState<number[]>(dismissed);

  useEffect(() => {
    let live = true;
    const load = () =>
      api
        .get<Item[]>("/api/announcements/active")
        .then((r) => live && setItems(r))
        .catch(() => {});
    void load();
    const id = window.setInterval(load, 5 * 60_000);
    return () => {
      live = false;
      window.clearInterval(id);
    };
  }, []);

  function dismiss(id: number) {
    const next = [...gone, id].slice(-50);
    setGone(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      /* private window: it comes back next visit */
    }
  }

  const shown = items.filter((a) => !gone.includes(a.id));
  if (shown.length === 0) return null;
  return (
    <div className="space-y-1 px-3 pt-2">
      {shown.map((a) => (
        <div
          key={a.id}
          role={a.level === "warn" ? "alert" : "status"}
          className={`flex items-start gap-2 rounded-lg border p-2 text-sm ${a.level === "warn" ? "border-warn/40 bg-warn/10" : "border-border bg-surface-2"}`}
        >
          {a.level === "warn" ? <TriangleAlert size={16} className="mt-0.5 shrink-0 text-warn" aria-hidden="true" /> : <Info size={16} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />}
          <span className="min-w-0 flex-1 break-words">{a.text}</span>
          <button type="button" className="btn-ghost -m-1 min-h-9 min-w-9 p-1" aria-label={t("ann.dismiss")} onClick={() => dismiss(a.id)}>
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}
