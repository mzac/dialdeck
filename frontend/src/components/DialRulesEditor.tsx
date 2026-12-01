import { useEffect, useState } from "react";
import { api } from "../api";
import { applyDialRules, type DialRules, NO_RULES } from "../lib/dialRules";
import { useT } from "../lib/i18n";

type Settings = { voicemail_number: string; dial_rules: DialRules; sync_error?: string };

const digits = (v: string, max: number) => v.replace(/[^0-9]/g, "").slice(0, max);

/**
 * Voicemail number + dialing rules for one account. Loads and saves by itself.
 * Props: profileId (an existing account) and, for an admin editing someone else's account, userId.
 */
export default function DialRulesEditor({ profileId, userId }: { profileId: number; userId?: number }) {
  const t = useT();
  const base = userId !== undefined ? `/api/users/${userId}/profiles/${profileId}/settings` : `/api/profiles/${profileId}/settings`;
  const [vm, setVm] = useState("");
  const [rules, setRules] = useState<DialRules>(NO_RULES);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [sample, setSample] = useState("+1 (555) 123-4567");

  useEffect(() => {
    api
      .get<Settings>(base)
      .then((s) => {
        setVm(s.voicemail_number);
        setRules(s.dial_rules);
      })
      .catch((e) => setErr(String(e.message ?? e)));
  }, [base]);

  async function save() {
    setErr("");
    setMsg("");
    try {
      const s = await api.put<Settings>(base, { voicemail_number: vm, dial_rules: rules });
      setVm(s.voicemail_number);
      setRules(s.dial_rules);
      if (s.sync_error) setErr(t("shell.dial.syncError", { error: s.sync_error }));
      else setMsg(t("shell.dial.saved"));
    } catch (e) {
      setErr(String((e as Error).message ?? e));
    }
  }

  const set = (patch: Partial<DialRules>) => setRules((r) => ({ ...r, ...patch }));
  const shown = sample.replace(/[^0-9a-zA-Z+*#]/g, "");

  return (
    <div className="space-y-3">
      <label className="block text-sm">
        {t("shell.dial.vm")}
        <input dir="ltr" className="input mt-1 w-full" inputMode="tel" placeholder={t("shell.dial.vmPlaceholder")} value={vm} onChange={(e) => setVm(e.target.value.replace(/[^0-9*#+]/g, "").slice(0, 20))} />
      </label>

      <h3 className="pt-1 text-sm font-medium text-muted">{t("shell.dial.rules")}</h3>
      <div className="grid grid-cols-2 gap-3">
        <label className="block text-sm">
          {t("shell.dial.plus")}
          <input dir="ltr" className="input mt-1 w-full" inputMode="numeric" placeholder={t("shell.dial.plusPlaceholder")} value={rules.plus_replacement} onChange={(e) => set({ plus_replacement: digits(e.target.value, 6) })} />
        </label>
        <label className="block text-sm">
          {t("shell.dial.country")}
          <input dir="ltr" className="input mt-1 w-full" inputMode="numeric" placeholder="1" value={rules.strip_country_code} onChange={(e) => set({ strip_country_code: digits(e.target.value, 4) })} />
        </label>
        <label className="block text-sm">
          {t("shell.dial.outside")}
          <input dir="ltr" className="input mt-1 w-full" inputMode="numeric" placeholder="9" value={rules.outside_line_prefix} onChange={(e) => set({ outside_line_prefix: digits(e.target.value, 4) })} />
        </label>
        <label className="block text-sm">
          {t("shell.dial.minLen")}
          <input
            dir="ltr"
            className="input mt-1 w-full"
            inputMode="numeric"
            value={rules.min_length_for_prefix}
            onChange={(e) => set({ min_length_for_prefix: Math.min(30, Math.max(1, Number(digits(e.target.value, 2)) || 1)) })}
          />
        </label>
      </div>

      <div className="rounded-lg bg-surface-2 p-3 text-sm">
        <label className="block text-xs text-muted">
          {t("shell.dial.try")}
          <input dir="ltr" className="input mt-1 w-full" value={sample} onChange={(e) => setSample(e.target.value.slice(0, 40))} />
        </label>
        <p className="mt-2 break-all">
          <span className="text-muted">{sample || "…"}</span> → <b>{applyDialRules(sample, rules) || "…"}</b>
          {shown && applyDialRules(sample, rules) === shown && <span className="ms-2 text-xs text-muted">{t("shell.dial.unchanged")}</span>}
        </p>
        <p className="mt-1 text-xs text-muted">{t("shell.dial.note")}</p>
      </div>

      {err && <p className="text-sm text-danger">{err}</p>}
      {msg && <p className="text-sm text-ok">{msg}</p>}
      <button className="btn-primary w-full" onClick={save}>
        {t("shell.common.save")}
      </button>
    </div>
  );
}
