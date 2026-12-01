import { Ban, CircleCheck, CircleMinus, CircleX } from "lucide-react";
import { type MessageKey, useT } from "../lib/i18n";

export type Status = "registered" | "failing" | "ringing" | "offline" | "busy";

const LABEL: Record<Status, MessageKey> = {
  registered: "status.registered",
  failing: "status.failing",
  ringing: "status.ringing",
  offline: "status.offline",
  busy: "status.busy",
};

const TONE: Record<Status, string> = {
  registered: "text-ok",
  failing: "text-danger",
  ringing: "text-warn",
  offline: "text-muted",
  busy: "text-danger",
};

/** Ringing: a circle with a quarter filled (a distinct shape, not just another colour). */
function Quarter({ size }: { size: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true" className="shrink-0">
      <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path d="M8 8V1.5A6.5 6.5 0 0 1 14.5 8Z" fill="currentColor" />
    </svg>
  );
}

function Glyph({ status, size }: { status: Status; size: number }) {
  if (status === "registered") return <CircleCheck size={size} aria-hidden="true" className="shrink-0" />; // check
  if (status === "failing") return <CircleX size={size} aria-hidden="true" className="shrink-0" />; // cross
  if (status === "ringing") return <Quarter size={size} />;
  if (status === "busy") return <Ban size={size} aria-hidden="true" className="shrink-0" />;
  return <CircleMinus size={size} aria-hidden="true" className="shrink-0" />;
}

/**
 * A status that never relies on colour alone (#184): shape + icon + text label.
 * `iconOnly` keeps the shape and moves the label to aria-label/title (for tight rows, e.g. a BLF key).
 */
export default function StatusBadge({ status, label, size = 14, iconOnly = false, className = "" }: { status: Status; label?: string; size?: number; iconOnly?: boolean; className?: string }) {
  const t = useT();
  const text = label ?? t(LABEL[status]);
  return (
    <span
      role="status"
      data-status={status}
      title={iconOnly ? text : undefined}
      aria-label={iconOnly ? text : undefined}
      className={`inline-flex items-center gap-1 text-xs font-medium ${TONE[status]} ${className}`}
    >
      <Glyph status={status} size={size} />
      {!iconOnly && <span>{text}</span>}
    </span>
  );
}
