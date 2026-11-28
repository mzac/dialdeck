import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { toast } from "../lib/toast";

/** Small bottom sheet to name (or edit/delete) a favorite. Replaces browser prompt()/alert(). */
export default function FavoriteSheet({
  title,
  initialName,
  initialNumber,
  numberEditable = false,
  onSave,
  onDelete,
  onClose,
}: {
  title: string;
  initialName: string;
  initialNumber: string;
  numberEditable?: boolean;
  onSave: (name: string, number: string) => Promise<void>;
  onDelete?: () => Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState(initialName);
  const [number, setNumber] = useState(initialNumber);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.focus();
    ref.current?.select();
  }, []);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await fn();
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/50 md:items-center"
      onClick={(e) => {
        e.stopPropagation();
        if (e.target === e.currentTarget) onClose();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onClose();
        }
      }}
    >
      <form
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="pb-safe w-full max-w-sm space-y-3 rounded-t-2xl bg-surface p-4 shadow-xl md:rounded-2xl"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim() && number.trim()) void run(async () => {
              await onSave(name.trim(), number.trim());
              toast(initialName || numberEditable ? "Saved" : "Favorite added", { tone: "success" });
            });
        }}
      >
        <div className="font-semibold">{title}</div>
        <div>
          <label className="label" htmlFor="fav-name">
            Name
          </label>
          <input id="fav-name" ref={ref} className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
        </div>
        {numberEditable ? (
          <div>
            <label className="label" htmlFor="fav-number">
              Number
            </label>
            <input id="fav-number" className="input" type="tel" inputMode="tel" value={number} onChange={(e) => setNumber(e.target.value)} required />
          </div>
        ) : (
          <div className="text-sm text-muted">{initialNumber}</div>
        )}
        {error && <p className="text-sm whitespace-pre-line text-danger">{error}</p>}
        <div className="flex gap-2">
          {onDelete && (
            <button type="button" className="btn-ghost text-danger" disabled={busy} onClick={() => void run(onDelete)}>
              Delete
            </button>
          )}
          <button type="button" className="btn-ghost ml-auto" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={busy}>
            Save
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
