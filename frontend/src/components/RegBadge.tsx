import { usePhone } from "../phone/engine";
import { useApp } from "../store";

/** Two dots: this browser → DialDeck, and DialDeck → your PBX. They fail for different reasons. */
export default function RegBadge() {
  const reg = usePhone((s) => s.reg);
  const { status, activeProfileId } = useApp();
  const upstream = status?.profiles.find((p) => p.id === activeProfileId)?.upstream;

  const browserColor =
    reg === "registered" ? "bg-ok" : reg === "connecting" ? "bg-warn animate-pulse" : reg === "failed" ? "bg-danger" : "bg-muted";
  const upColor = upstream === "Registered" ? "bg-ok" : upstream === "Rejected" ? "bg-danger" : upstream ? "bg-warn" : "bg-muted";
  const ready = reg === "registered" && upstream === "Registered";

  return (
    <span
      className="flex items-center gap-1.5 rounded-full bg-surface-2 px-2.5 py-1 text-xs font-medium"
      title={`Browser: ${reg} · PBX: ${upstream ?? "unknown"}`}
    >
      <span className={`h-2 w-2 rounded-full ${browserColor}`} />
      <span className={`h-2 w-2 rounded-full ${upColor}`} />
      <span className="text-muted">{ready ? "Ready" : reg === "off" ? "Offline" : reg === "failed" ? "Error" : "Connecting"}</span>
    </span>
  );
}
