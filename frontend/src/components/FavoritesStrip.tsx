import { Star } from "lucide-react";
import { useRef, useState } from "react";
import { passDialGate } from "../lib/dialer";
import { t, useT } from "../lib/i18n";
import { undoable } from "../lib/toast";
import { cleanNumber, phone, usePhone } from "../phone/engine";
import { useApp } from "../store";
import type { Favorite } from "../api";
import FavoriteSheet from "./FavoriteSheet";

export const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("") || "?";

/** Remove a favorite with a 5 s Undo: it is hidden at once and deleted on the server afterwards. */
export function useUndoableFavoriteRemove() {
  const removeFavorite = useApp((s) => s.removeFavorite);
  const [hidden, setHidden] = useState<number[]>([]);
  const remove = (f: Favorite) => {
    setHidden((h) => [...h, f.id]);
    undoable(
      t("contacts.fav.removed", { name: f.name }),
      () => removeFavorite(f.id).finally(() => setHidden((h) => h.filter((i) => i !== f.id))),
      () => setHidden((h) => h.filter((i) => i !== f.id)),
    );
  };
  return { hidden, remove };
}

/** Speed-dial row on the phone screen. Tap a favorite to call it, long-press to edit it. */
export default function FavoritesStrip() {
  const t = useT();
  const all = useApp((s) => s.favorites);
  const { updateFavorite } = useApp();
  const { hidden, remove } = useUndoableFavoriteRemove();
  const favorites = all.filter((f) => !hidden.includes(f.id));
  const reg = usePhone((s) => s.reg);
  const [editing, setEditing] = useState<Favorite | null>(null);
  // One gesture at a time: where the pointer went down, whether it scrolled, whether the long-press fired.
  const g = useRef({ x: 0, y: 0, moved: false, long: false, timer: 0 });
  if (favorites.length === 0) return null;

  const clear = () => {
    clearTimeout(g.current.timer);
    g.current.timer = 0;
  };

  return (
    <div className="-mx-4 mb-1 flex gap-3 overflow-x-auto px-4 pb-1 [scrollbar-width:none] md:hidden" aria-label={t("contacts.fav.list")}>
      {favorites.map((f) => (
        <button
          key={f.id}
          disabled={reg !== "registered"}
          onPointerDown={(e) => {
            g.current = { x: e.clientX, y: e.clientY, moved: false, long: false, timer: 0 };
            g.current.timer = window.setTimeout(() => {
              g.current.long = true;
              setEditing(f);
            }, 500);
          }}
          onPointerMove={(e) => {
            if (Math.hypot(e.clientX - g.current.x, e.clientY - g.current.y) > 10) {
              g.current.moved = true;
              clear();
            }
          }}
          onPointerUp={clear}
          onPointerCancel={clear}
          onContextMenu={(e) => e.preventDefault()}
          onClick={() => {
            const { moved, long } = g.current;
            g.current.moved = g.current.long = false;
            if (moved || long) return; // scrolling the strip or editing: don't dial
            void passDialGate(f.number).then((ok) => { if (ok) void phone.dialConfirm(f.number); });
          }}
          className="flex w-16 shrink-0 touch-pan-x flex-col items-center gap-1 select-none disabled:opacity-50"
          aria-label={t("contacts.fav.callAria", { name: f.name })}
          title={t("contacts.fav.title", { name: f.name, number: f.number })}
        >
          <span className="flex h-12 w-12 items-center justify-center rounded-full bg-accent/15 text-sm font-semibold text-accent">{initials(f.name)}</span>
          <span className="w-full truncate text-center text-[11px] text-muted">{f.name}</span>
        </button>
      ))}
      {editing && (
        <FavoriteSheet
          title={t("contacts.fav.edit")}
          initialName={editing.name}
          initialNumber={editing.number}
          numberEditable
          onSave={(name, number) => updateFavorite(editing.id, name, number)}
          onDelete={async () => remove(editing)}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

/** Star toggle for a number: add (asks for a name in a small sheet) or remove from favorites. */
export function FavoriteStar({ number, name = "", who, className = "" }: { number: string; name?: string; who?: string; className?: string }) {
  const t = useT();
  const { favorites, addFavorite } = useApp();
  const { hidden, remove } = useUndoableFavoriteRemove();
  const [open, setOpen] = useState(false);
  const n = cleanNumber(number);
  const fav = favorites.find((f) => f.number === n && !hidden.includes(f.id));
  if (!n) return null;
  return (
    <>
      <button
        type="button"
        aria-label={who ? t(fav ? "contacts.fav.removeFor" : "contacts.fav.addFor", { who }) : fav ? t("contacts.fav.remove") : t("contacts.fav.add")}
        className={`p-2 ${fav ? "text-warn" : "text-muted"} ${className}`}
        onClick={(e) => {
          e.stopPropagation();
          if (fav) remove(fav);
          else setOpen(true);
        }}
      >
        <Star size={20} className={fav ? "fill-current" : ""} />
      </button>
      {open && (
        <FavoriteSheet
          title={t("contacts.fav.add")}
          initialName={name}
          initialNumber={n}
          onSave={(label) => addFavorite(label, n)}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}
