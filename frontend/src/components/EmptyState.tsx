import type { ReactNode } from "react";

/** A friendly empty list: icon, one line of what is missing, and the next action. */
export default function EmptyState({ icon, title, hint, action }: { icon?: ReactNode; title: string; hint?: string; action?: { label: string; onClick: () => void } }) {
  return (
    <div className="flex flex-col items-center gap-2 py-12 text-center">
      {icon && <div className="text-muted">{icon}</div>}
      <p className="font-medium">{title}</p>
      {hint && <p className="max-w-xs text-sm text-muted">{hint}</p>}
      {action && (
        <button type="button" className="btn-primary mt-2" onClick={action.onClick}>
          {action.label}
        </button>
      )}
    </div>
  );
}
