import { useApp } from "../store";
import { initials } from "./FavoritesStrip";
import { passDialGate } from "../lib/dialer";
import { useT } from "../lib/i18n";
import { phone, usePhone } from "../phone/engine";

/** Big favorite tiles (simple mode, kiosk, guest): a photo-less avatar with the initials, and the name in large type. */
export default function FavoriteTiles({ columns = "grid-cols-2" }: { columns?: string }) {
  const t = useT();
  const favorites = useApp((s) => s.favorites);
  const reg = usePhone((s) => s.reg);
  return (
    <ul aria-label={t("modes.favorites")} className={`grid ${columns} gap-3`}>
      {favorites.map((f) => (
        <li key={f.id}>
          <button
            type="button"
            disabled={reg !== "registered"}
            aria-label={t("modes.callName", { name: f.name })}
            onClick={() => void passDialGate(f.number).then((ok) => ok && void phone.dialConfirm(f.number))}
            className="flex min-h-32 w-full flex-col items-center justify-center gap-2 rounded-2xl bg-surface-2 p-3 active:scale-[0.98] disabled:opacity-50"
          >
            <span className="flex h-16 w-16 items-center justify-center rounded-full bg-accent/15 text-2xl font-semibold text-accent">{initials(f.name)}</span>
            <span className="w-full truncate text-center text-xl font-medium" dir="auto">
              {f.name}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
