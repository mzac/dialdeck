import { Siren, X } from "lucide-react";

/** Bottom sheet shown once per emergency call attempt. Render it with the state from `useEmergencyConfirm()`. */
export default function EmergencyConfirm({ number, onConfirm, onCancel }: { number: string | null; onConfirm: () => void; onCancel: () => void }) {
  if (!number) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50" onClick={onCancel} role="dialog" aria-modal="true" aria-label="Emergency call">
      <div className="w-full max-w-md space-y-3 rounded-t-2xl bg-surface p-4 pb-[max(1rem,env(safe-area-inset-bottom))]" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-danger">
            <Siren size={20} /> Calling {number}
          </h2>
          <button type="button" aria-label="Close" className="p-2 text-muted" onClick={onCancel}>
            <X size={20} />
          </button>
        </div>
        <p className="text-sm">Calling {number}: your location isn't sent automatically. Make sure you can tell them where you are.</p>
        <div className="flex gap-2">
          <button className="btn-primary flex-1 bg-danger" autoFocus onClick={onConfirm}>
            Call {number}
          </button>
          <button className="btn-ghost flex-1" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
