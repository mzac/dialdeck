import { Info } from "lucide-react";
import { useState } from "react";
import { forwardingCode, forwardingPresets, presetById } from "../lib/featurePresets";
import { haptic } from "../lib/haptics";
import { formatLocale, useT } from "../lib/i18n";
import { uget, uset } from "../lib/storage";
import { toast } from "../lib/toast";
import { phone, usePhone } from "../phone/engine";
import { useApp } from "../store";

type Last = { action: "on" | "off"; number: string; at: number; preset: string };
const nowMs = () => Date.now();

function readLast(profileId: number | null): Last | null {
  try {
    return (JSON.parse(uget("forwarding") ?? "{}") as Record<string, Last>)[String(profileId)] ?? null;
  } catch {
    return null;
  }
}
function writeLast(profileId: number, last: Last) {
  try {
    const all = JSON.parse(uget("forwarding") ?? "{}") as Record<string, Last>;
    uset("forwarding", JSON.stringify({ ...all, [String(profileId)]: last }));
  } catch {
    /* private mode: the reminder is a convenience */
  }
}

/**
 * Call forwarding by feature code (#60): pick the PBX preset, enter the number, and Turn on / Turn off dial the codes on
 * the active line. The forwarding itself lives on the PBX, which DialDeck cannot query, so the last action is only a
 * local reminder.
 */
export default function ForwardingGuide() {
  const t = useT();
  const profileId = useApp((s) => s.activeProfileId);
  const reg = usePhone((s) => (profileId === null ? undefined : s.regByProfile[profileId]?.reg));
  const presets = forwardingPresets();
  const [last, setLast] = useState(() => readLast(profileId));
  const [presetId, setPresetId] = useState(last?.preset ?? presets[0]!.id);
  const [number, setNumber] = useState(last?.number ?? "");
  const preset = presetById(presetId) ?? presets[0]!;
  const offline = profileId === null || reg !== "registered";

  const run = async (action: "on" | "off") => {
    const code = forwardingCode(preset, action, number);
    if (!code || profileId === null) {
      toast(t("forwarding.needNumber"), { tone: "warn" });
      return;
    }
    haptic("tap");
    await phone.dial(code, profileId);
    const next: Last = { action, number: action === "on" ? number.trim() : (last?.number ?? ""), at: nowMs(), preset: preset.id };
    writeLast(profileId, next);
    setLast(next);
  };

  return (
    <section className="card space-y-3 p-4" aria-labelledby="fwd-title">
      <div>
        <h2 id="fwd-title" className="font-medium">
          {t("forwarding.title")}
        </h2>
        <p className="mt-1 text-xs text-muted">{t("forwarding.help")}</p>
      </div>
      <p role="note" className="flex gap-2 rounded-xl bg-surface-2 p-3 text-sm">
        <Info size={18} className="mt-0.5 shrink-0 text-muted" aria-hidden="true" />
        <span>{t("forwarding.banner")}</span>
      </p>
      <div>
        <label className="label" htmlFor="fwd-preset">
          {t("forwarding.preset")}
        </label>
        <select id="fwd-preset" className="input" value={preset.id} onChange={(e) => setPresetId(e.target.value)}>
          {presets.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({t("features.verify")})
            </option>
          ))}
        </select>
        <p className="mt-1 text-xs text-muted" dir="ltr">
          {t("forwarding.codes", { on: preset.forwarding.on, off: preset.forwarding.off })}
        </p>
      </div>
      <div>
        <label className="label" htmlFor="fwd-number">
          {t("forwarding.number")}
        </label>
        <input id="fwd-number" dir="ltr" inputMode="tel" autoComplete="off" className="input" value={number} onChange={(e) => setNumber(e.target.value)} />
      </div>
      <div className="flex gap-2">
        <button type="button" className="btn-primary flex-1" disabled={offline || !forwardingCode(preset, "on", number)} onClick={() => void run("on")}>
          {t("forwarding.on")}
        </button>
        <button type="button" className="btn-ghost flex-1" disabled={offline} onClick={() => void run("off")}>
          {t("forwarding.off")}
        </button>
      </div>
      {offline && <p className="text-xs text-muted">{t("forwarding.offline")}</p>}
      {last && (
        <p className="text-xs text-muted" aria-live="polite">
          {last.action === "on"
            ? t("forwarding.last.on", { number: last.number, when: new Date(last.at).toLocaleString(formatLocale()) })
            : t("forwarding.last.off", { when: new Date(last.at).toLocaleString(formatLocale()) })}
        </p>
      )}
    </section>
  );
}
