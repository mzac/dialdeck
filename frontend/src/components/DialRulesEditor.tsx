import { useEffect, useState } from "react";
import { api } from "../api";
import { applyDialRules, type DialRules, NO_RULES } from "../lib/dialRules";

type Settings = { voicemail_number: string; dial_rules: DialRules; sync_error?: string };

const digits = (v: string, max: number) => v.replace(/[^0-9]/g, "").slice(0, max);

/**
 * Voicemail number + dialing rules for one account. Loads and saves by itself.
 * Props: profileId (an existing account) and, for an admin editing someone else's account, userId.
 */
export default function DialRulesEditor({ profileId, userId }: { profileId: number; userId?: number }) {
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
      if (s.sync_error) setErr(`Saved, but the phone server did not accept it: ${s.sync_error}`);
      else setMsg("Saved.");
    } catch (e) {
      setErr(String((e as Error).message ?? e));
    }
  }

  const set = (patch: Partial<DialRules>) => setRules((r) => ({ ...r, ...patch }));
  const shown = sample.replace(/[^0-9a-zA-Z+*#]/g, "");

  return (
    <div className="space-y-3">
      <label className="block text-sm">
        Voicemail number
        <input className="input mt-1 w-full" inputMode="tel" placeholder="e.g. *97" value={vm} onChange={(e) => setVm(e.target.value.replace(/[^0-9*#+]/g, "").slice(0, 20))} />
      </label>

      <h3 className="pt-1 text-sm font-medium text-muted">Dialing rules</h3>
      <div className="grid grid-cols-2 gap-3">
        <label className="block text-sm">
          Replace "+" with
          <input className="input mt-1 w-full" inputMode="numeric" placeholder="011 or 00" value={rules.plus_replacement} onChange={(e) => set({ plus_replacement: digits(e.target.value, 6) })} />
        </label>
        <label className="block text-sm">
          Drop country code
          <input className="input mt-1 w-full" inputMode="numeric" placeholder="1" value={rules.strip_country_code} onChange={(e) => set({ strip_country_code: digits(e.target.value, 4) })} />
        </label>
        <label className="block text-sm">
          Outside line prefix
          <input className="input mt-1 w-full" inputMode="numeric" placeholder="9" value={rules.outside_line_prefix} onChange={(e) => set({ outside_line_prefix: digits(e.target.value, 4) })} />
        </label>
        <label className="block text-sm">
          Prefix numbers of at least
          <input
            className="input mt-1 w-full"
            inputMode="numeric"
            value={rules.min_length_for_prefix}
            onChange={(e) => set({ min_length_for_prefix: Math.min(30, Math.max(1, Number(digits(e.target.value, 2)) || 1)) })}
          />
        </label>
      </div>

      <div className="rounded-lg bg-surface-2 p-3 text-sm">
        <label className="block text-xs text-muted">
          Try a number
          <input className="input mt-1 w-full" value={sample} onChange={(e) => setSample(e.target.value.slice(0, 40))} />
        </label>
        <p className="mt-2 break-all">
          <span className="text-muted">{sample || "…"}</span> → <b>{applyDialRules(sample, rules) || "…"}</b>
          {shown && applyDialRules(sample, rules) === shown && <span className="ml-2 text-xs text-muted">(unchanged)</span>}
        </p>
        <p className="mt-1 text-xs text-muted">Applies to every call from this account, including tel: links and favorites. Digits only; numbers like *97 are never prefixed.</p>
      </div>

      {err && <p className="text-sm text-danger">{err}</p>}
      {msg && <p className="text-sm text-ok">{msg}</p>}
      <button className="btn-primary w-full" onClick={save}>
        Save
      </button>
    </div>
  );
}
