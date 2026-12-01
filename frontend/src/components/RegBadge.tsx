import { usePhone } from "../phone/engine";
import { useApp } from "../store";
import StatusBadge, { type Status } from "./StatusBadge";
import { type MessageKey, useT } from "../lib/i18n";

function label(reg: string, upstream?: string): MessageKey {
  if (reg === "off") return "shell.reg.offline";
  if (reg === "failed") return "shell.reg.error";
  if (reg === "connecting") return "shell.reg.connecting";
  if (upstream === "Registered") return "shell.reg.ready";
  if (upstream === "Rejected") return "shell.reg.refused";
  if (!upstream || upstream === "Unknown") return "shell.reg.checking";
  return "shell.reg.pbxOffline";
}

type Tone = "ok" | "wait" | "bad" | "unknown";
// Shapes come from StatusBadge: check / quarter circle (in progress) / cross / minus. Colour is never the only signal.
const STATUS: Record<Tone, Status> = { ok: "registered", wait: "ringing", bad: "failing", unknown: "offline" };

/** Two status icons: this browser → DialDeck, and DialDeck → your PBX. They fail for different reasons.
 * Shape (check / dashed / alert / question) carries the state as well as colour. */
export default function RegBadge() {
  const t = useT();
  const reg = usePhone((s) => s.reg);
  const { status, activeProfileId, setPage } = useApp();
  const upstream = status?.profiles.find((p) => p.id === activeProfileId)?.upstream;

  const browser: Tone = reg === "registered" ? "ok" : reg === "connecting" ? "wait" : reg === "failed" ? "bad" : "unknown";
  const up: Tone = upstream === "Registered" ? "ok" : upstream === "Rejected" ? "bad" : upstream && upstream !== "Unknown" ? "wait" : "unknown";
  const browserText = t(`shell.reg.b.${browser}` as MessageKey);
  const upText = t(`shell.reg.p.${up}` as MessageKey);

  return (
    <button
      type="button"
      onClick={() => setPage("diag")}
      aria-label={t("shell.reg.aria")}
      aria-describedby="reg-detail"
      className="flex min-h-8 items-center gap-1.5 rounded-full bg-surface-2 px-2.5 py-1 text-xs font-medium active:bg-surface-3"
      title={t("shell.reg.title", { reg, pbx: upstream ?? t("shell.reg.unknown") })}
    >
      <StatusBadge status={STATUS[browser]} iconOnly label={t("shell.reg.browserLabel", { state: browserText })} className={browser === "wait" ? "animate-pulse" : ""} />
      <StatusBadge status={STATUS[up]} iconOnly label={t("shell.reg.pbxLabel", { state: upText })} />
      <span className="text-muted">{t(label(reg, upstream))}</span>
      <span id="reg-detail" className="sr-only">
        {t("shell.reg.detail", { browser: browserText, pbx: upText })}
      </span>
    </button>
  );
}
