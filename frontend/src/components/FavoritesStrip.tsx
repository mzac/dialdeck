import { Star } from "lucide-react";
import { cleanNumber, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

export const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("") || "?";

/** Speed-dial row on the phone screen. Tap a favorite to call it. */
export default function FavoritesStrip() {
  const favorites = useApp((s) => s.favorites);
  const reg = usePhone((s) => s.reg);
  if (favorites.length === 0) return null;
  return (
    <div className="-mx-4 mb-1 flex gap-3 overflow-x-auto px-4 pb-1 [scrollbar-width:none]" aria-label="Favorites">
      {favorites.map((f) => (
        <button
          key={f.id}
          disabled={reg !== "registered"}
          onClick={() => void phone.dial(f.number)}
          className="flex w-16 shrink-0 flex-col items-center gap-1 disabled:opacity-50"
          aria-label={`Call ${f.name}`}
          title={`${f.name} · ${f.number}`}
        >
          <span className="flex h-12 w-12 items-center justify-center rounded-full bg-accent/15 text-sm font-semibold text-accent">{initials(f.name)}</span>
          <span className="w-full truncate text-center text-[11px] text-muted">{f.name}</span>
        </button>
      ))}
    </div>
  );
}

/** Star toggle for a number: add (asks for a name) or remove from favorites. */
export function FavoriteStar({ number, name = "", className = "" }: { number: string; name?: string; className?: string }) {
  const { favorites, addFavorite, removeFavorite } = useApp();
  const n = cleanNumber(number);
  const fav = favorites.find((f) => f.number === n);
  if (!n) return null;
  return (
    <button
      type="button"
      aria-label={fav ? "Remove from favorites" : "Add to favorites"}
      className={`p-2 ${fav ? "text-warn" : "text-muted"} ${className}`}
      onClick={async (e) => {
        e.stopPropagation();
        if (fav) return void removeFavorite(fav.id);
        const label = prompt(`Name for ${n}:`, name || "");
        if (label?.trim()) await addFavorite(label.trim(), n).catch((err) => alert((err as Error).message));
      }}
    >
      <Star size={20} className={fav ? "fill-current" : ""} />
    </button>
  );
}
