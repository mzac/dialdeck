import { usePhone } from "../phone/engine";
import { useApp } from "../store";
import StatusBadge, { type Status } from "./StatusBadge";

function label(reg: string, upstream?: string) {
  if (reg === "off") return "Offline";
  if (reg === "failed") return "Phone error";
  if (reg === "connecting") return "Connecting";
  if (upstream === "Registered") return "Ready";
  if (upstream === "Rejected") return "PBX refused";
  if (!upstream || upstream === "Unknown") return "Checking PBX";
  return "PBX offline";
}

type Tone = "ok" | "wait" | "bad" | "unknown";
// Shapes come from StatusBadge: check / quarter circle (in progress) / cross / minus. Colour is never the only signal.
const STATUS: Record<Tone, Status> = { ok: "registered", wait: "ringing", bad: "failing", unknown: "offline" };

/** Two status icons: this browser → DialDeck, and DialDeck → your PBX. They fail for different reasons.
 * Shape (check / dashed / alert / question) carries the state as well as colour. */
export default function RegBadge() {
  const reg = usePhone((s) => s.reg);
  const { status, activeProfileId, setPage } = useApp();
  const upstream = status?.profiles.find((p) => p.id === activeProfileId)?.upstream;

  const browser: Tone = reg === "registered" ? "ok" : reg === "connecting" ? "wait" : reg === "failed" ? "bad" : "unknown";
  const up: Tone = upstream === "Registered" ? "ok" : upstream === "Rejected" ? "bad" : upstream && upstream !== "Unknown" ? "wait" : "unknown";
  const browserText = { ok: "connected", wait: "connecting", bad: "failed", unknown: "offline" }[browser];
  const upText = { ok: "registered", wait: "not connected", bad: "refused the account", unknown: "unknown" }[up];

  return (
    <button
      type="button"
      onClick={() => setPage("diag")}
      aria-label="Connection status and diagnostics"
      aria-describedby="reg-detail"
      className="flex min-h-8 items-center gap-1.5 rounded-full bg-surface-2 px-2.5 py-1 text-xs font-medium active:bg-surface-3"
      title={`Browser: ${reg} · PBX: ${upstream ?? "unknown"} (tap for diagnostics)`}
    >
      <StatusBadge status={STATUS[browser]} iconOnly label={`Browser: ${browserText}`} className={browser === "wait" ? "animate-pulse" : ""} />
      <StatusBadge status={STATUS[up]} iconOnly label={`PBX: ${upText}`} />
      <span className="text-muted">{label(reg, upstream)}</span>
      <span id="reg-detail" className="sr-only">
        Browser to DialDeck: {browserText}. DialDeck to PBX: {upText}.
      </span>
    </button>
  );
}
