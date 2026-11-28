import { usePhone } from "../phone/engine";
import { useApp } from "../store";

function label(reg: string, upstream?: string) {
  if (reg === "off") return "Offline";
  if (reg === "failed") return "Phone error";
  if (reg === "connecting") return "Connecting";
  if (upstream === "Registered") return "Ready";
  if (upstream === "Rejected") return "PBX refused";
  if (!upstream || upstream === "Unknown") return "Checking PBX";
  return "PBX offline";
}

/** Two dots: this browser → DialDeck, and DialDeck → your PBX. They fail for different reasons. */
export default function RegBadge() {
  const reg = usePhone((s) => s.reg);
  const { status, activeProfileId, setPage } = useApp();
  const upstream = status?.profiles.find((p) => p.id === activeProfileId)?.upstream;

  const browserColor =
    reg === "registered" ? "bg-ok" : reg === "connecting" ? "bg-warn animate-pulse" : reg === "failed" ? "bg-danger" : "bg-muted";
  const upColor = upstream === "Registered" ? "bg-ok" : upstream === "Rejected" ? "bg-danger" : upstream ? "bg-warn" : "bg-muted";

  return (
    <button
      type="button"
      onClick={() => setPage("diag")}
      aria-label="Connection status and diagnostics"
      className="flex min-h-8 items-center gap-1.5 rounded-full bg-surface-2 px-2.5 py-1 text-xs font-medium active:bg-surface-3"
      title={`Browser: ${reg} · PBX: ${upstream ?? "unknown"} (tap for diagnostics)`}
    >
      <span className={`h-2 w-2 rounded-full ${browserColor}`} />
      <span className={`h-2 w-2 rounded-full ${upColor}`} />
      <span className="text-muted">{label(reg, upstream)}</span>
    </button>
  );
}
