import { useEffect, useState } from "react";
import { api } from "../api";
import { DEFAULT_EMERGENCY, type OutboundPolicy, POLICY_ENTRY, type PolicyPreset } from "../lib/policy";

const FALLBACK_PRESETS: Record<string, PolicyPreset> = {
  international: { label: "Block international", mode: "blocklist", blocked_prefixes: ["+", "00", "011"] },
  premium: { label: "Block premium numbers", mode: "blocklist", blocked_prefixes: ["1900", "0900", "09xx"] },
  child: { label: "Allow-list only (child)", mode: "allowlist", allow_numbers: [] },
};

const parse = (s: string) => Array.from(new Set(s.split(/[\s,;]+/).map((x) => x.trim().toLowerCase()).filter(Boolean)));

/** Admin editor for one user's outbound policy. Server validates again; this just gives early, readable errors. */
export default function PolicyEditor({ userId, username }: { userId: number; username: string }) {
  const base = `/api/users/${userId}/policy`;
  const [mode, setMode] = useState<OutboundPolicy["mode"]>("open");
  const [allow, setAllow] = useState("");
  const [blocked, setBlocked] = useState("");
  const [emerg, setEmerg] = useState(DEFAULT_EMERGENCY.join(", "));
  const [presets, setPresets] = useState(FALLBACK_PRESETS);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<OutboundPolicy>(base).then((p) => {
      setMode(p.mode);
      setAllow(p.allow_numbers.join(", "));
      setBlocked(p.blocked_prefixes.join(", "));
      setEmerg(p.emergency_numbers.join(", "));
    }).catch((e) => setError((e as Error).message));
    api.get<{ presets: Record<string, PolicyPreset> }>("/api/policy/presets").then((r) => setPresets(r.presets)).catch(() => {});
  }, [base]);

  function apply(p: PolicyPreset) {
    setMode(p.mode);
    if (p.blocked_prefixes) setBlocked(p.blocked_prefixes.join(", "));
    if (p.allow_numbers) setAllow(p.allow_numbers.join(", "));
    setMsg("");
  }

  async function save() {
    setError("");
    setMsg("");
    const a = parse(allow);
    const b = parse(blocked);
    const e = parse(emerg);
    const bad = [...a, ...b].find((x) => !POLICY_ENTRY.test(x));
    if (bad) return setError(`"${bad}" isn't valid. Use digits, + * # and x for any digit (up to 20 characters).`);
    if (e.length === 0 || e.some((x) => !/^[0-9]{2,6}$/.test(x))) return setError("Emergency numbers are 2 to 6 digits; keep at least one.");
    if (mode === "allowlist" && a.length === 0 && !window.confirm(`With an empty allow-list ${username} can only call emergency numbers. Continue?`)) return;
    try {
      const r = await api.put<OutboundPolicy & { sync_error?: string }>(base, { mode, allow_numbers: a, blocked_prefixes: b, emergency_numbers: e });
      setMsg(r.sync_error ? `Saved, but the phone server did not reload: ${r.sync_error}` : "Saved.");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="mt-3 space-y-3 rounded-lg bg-surface-2 p-3" aria-label={`Call restrictions for ${username}`}>
      <p className="text-sm font-medium">Outgoing call restrictions for {username}</p>
      <div className="flex flex-wrap gap-2">
        {Object.entries(presets).map(([k, p]) => (
          <button key={k} type="button" className="btn min-h-9 border border-border bg-surface px-3 text-sm text-text" onClick={() => apply(p)}>
            {p.label}
          </button>
        ))}
      </div>
      <select className="input" aria-label="Restriction mode" value={mode} onChange={(e) => setMode(e.target.value as OutboundPolicy["mode"])}>
        <option value="open">No restrictions</option>
        <option value="blocklist">Block numbers starting with…</option>
        <option value="allowlist">Only allow these numbers</option>
      </select>
      {mode === "allowlist" && (
        <label className="block text-sm">
          Allowed numbers
          <input className="input mt-1 font-mono" aria-label="Allowed numbers" placeholder="1001, 1002, 15xx" value={allow} onChange={(e) => setAllow(e.target.value)} autoCapitalize="none" spellCheck={false} />
          <span className="text-xs text-muted">Whole numbers as dialled. x matches any digit.</span>
        </label>
      )}
      {mode === "blocklist" && (
        <label className="block text-sm">
          Blocked prefixes
          <input className="input mt-1 font-mono" aria-label="Blocked prefixes" placeholder="+, 00, 011, 1900" value={blocked} onChange={(e) => setBlocked(e.target.value)} autoCapitalize="none" spellCheck={false} />
          <span className="text-xs text-muted">Checked on the number as dialled and after dial rules. x matches any digit.</span>
        </label>
      )}
      <label className="block text-sm">
        Emergency numbers (always allowed)
        <input className="input mt-1 font-mono" aria-label="Emergency numbers" value={emerg} onChange={(e) => setEmerg(e.target.value)} inputMode="numeric" />
      </label>
      {error && <p className="text-sm text-danger">{error}</p>}
      {msg && <p className="text-sm text-ok">{msg}</p>}
      <button className="btn-primary min-h-9 px-3 text-sm" onClick={save}>
        Save restrictions
      </button>
    </div>
  );
}
