import { ChevronLeft, Lock, ShieldAlert } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { type EnvOnly, type SettingItem, settingsApi, SettingsError, type SettingsBody, type SettingValue } from "../lib/settingsApi";
import { type MessageKey, useT } from "../lib/i18n";
import HelpTip from "../components/HelpTip";
import { useApp } from "../store";
import LdapSection from "../components/settings/LdapSection";

const APPLY_NOTE: Record<SettingItem["apply"], string> = {
  live: "",
  rtp_reload: "Applies to new calls after you apply media settings.",
  asterisk_restart: "Needs a phone-server restart (never drops calls unless you choose Restart now).",
};

const TIPS: Record<string, MessageKey> = {
  STUN_URL: "onboarding.help.stun",
  TURN_URL: "onboarding.help.turn",
  EXTERNAL_IP: "onboarding.help.externalIp",
  RTP_START: "onboarding.help.rtp",
  RTP_END: "onboarding.help.rtp",
};

function Field({
  item,
  edit,
  error,
  onChange,
  frozen,
}: {
  item: SettingItem;
  edit: SettingValue | undefined;
  error?: string;
  onChange: (v: SettingValue | undefined) => void;
  frozen: boolean;
}) {
  const t = useT();
  const dirty = edit !== undefined;
  const disabled = item.locked || frozen;
  const id = `set-${item.key}`;
  const shown = dirty ? edit : item.value;
  let control: React.ReactNode;
  if (item.type === "bool") {
    control = (
      <label className="flex min-h-11 items-center gap-3">
        <input
          id={id}
          type="checkbox"
          className="h-5 w-5 accent-[var(--color-accent,theme(colors.accent))]"
          aria-label={item.label}
          checked={shown === true}
          disabled={disabled}
          onChange={(e) => onChange(e.target.checked === item.value ? undefined : e.target.checked)}
        />
        <span className="text-sm">{shown === true ? "On" : "Off"}</span>
      </label>
    );
  } else if (item.type === "enum") {
    control = (
      <select
        id={id}
        className="input"
        aria-label={item.label}
        disabled={disabled}
        value={String(shown ?? "")}
        onChange={(e) => onChange(e.target.value === item.value ? undefined : e.target.value)}
      >
        {!item.options.includes("") && item.default === "" && <option value="">(default)</option>}
        {item.options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    );
  } else if (item.type === "secret") {
    control = item.secret_set && !dirty ? (
      <div className="flex items-center gap-2">
        <span className="input flex-1 text-muted">•••••• set</span>
        {!disabled && (
          <>
            <button type="button" className="btn-ghost px-3 text-sm" aria-label={`Replace ${item.label}`} onClick={() => onChange("")}>
              Replace
            </button>
            <button type="button" className="btn-ghost px-3 text-sm text-danger" aria-label={`Clear ${item.label}`} onClick={() => onChange(null)}>
              Clear
            </button>
          </>
        )}
      </div>
    ) : edit === null ? (
      <div className="flex items-center gap-2">
        <span className="input flex-1 text-muted">Will be cleared</span>
        <button type="button" className="btn-ghost px-3 text-sm" onClick={() => onChange(undefined)}>
          Undo
        </button>
      </div>
    ) : (
      <div className="flex items-center gap-2">
        <input
          id={id}
          className="input flex-1"
          type="password"
          autoComplete="new-password"
          aria-label={item.label}
          placeholder={item.secret_set ? "New value" : "Not set"}
          disabled={disabled}
          value={typeof edit === "string" ? edit : ""}
          onChange={(e) => onChange(e.target.value === "" && !item.secret_set ? undefined : e.target.value)}
        />
        {dirty && (
          <button type="button" className="btn-ghost px-3 text-sm" onClick={() => onChange(undefined)}>
            Cancel
          </button>
        )}
      </div>
    );
  } else if (item.type === "int") {
    control = (
      <input
        id={id}
        className="input"
        type="number"
        inputMode="numeric"
        aria-label={item.label}
        min={item.min ?? undefined}
        max={item.max ?? undefined}
        disabled={disabled}
        value={shown === null || shown === undefined ? "" : String(shown)}
        onChange={(e) => {
          if (e.target.value === "") return onChange(null);
          const n = Number(e.target.value);
          onChange(n === item.value ? undefined : n);
        }}
      />
    );
  } else {
    control = (
      <input
        id={id}
        className="input"
        type="text"
        aria-label={item.label}
        placeholder={item.placeholder || (item.default ? String(item.default) : "")}
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        disabled={disabled}
        value={shown === null || shown === undefined ? "" : String(shown)}
        onChange={(e) => onChange(e.target.value === (item.value ?? "") ? undefined : e.target.value)}
      />
    );
  }
  return (
    <div className="px-4 py-3">
      <div className="mb-1 flex flex-wrap items-center gap-2">
        <label htmlFor={id} className="text-sm font-medium">
          {item.label}
        </label>
        {TIPS[item.key] && <HelpTip field={item.label}>{t(TIPS[item.key])}</HelpTip>}
        {item.env_locked && (
          <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted" title={`Set by environment (${item.env_var})`}>
            <Lock size={12} /> Set by environment ({item.env_var})
          </span>
        )}
        {item.sensitive && !item.locked && (
          <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-warn" title="Changing this asks for your password">
            <ShieldAlert size={12} /> Password required
          </span>
        )}
        {dirty && <span className="text-xs text-accent">Changed</span>}
      </div>
      {control}
      <p className="mt-1 text-xs text-muted">
        {item.help} {APPLY_NOTE[item.apply]}
      </p>
      {error && (
        <p className="mt-1 text-sm text-danger" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

function EnvOnlyList({ items }: { items: EnvOnly[] }) {
  return (
    <section>
      <h2 className="mb-2 text-sm font-medium text-muted">Environment only (for reference)</h2>
      <ul className="card divide-y divide-border">
        {items.map((e) => (
          <li key={e.env_var} className="px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <code className="text-sm">{e.env_var}</code>
              <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">
                <Lock size={12} /> environment only
              </span>
            </div>
            <div className="mt-1 break-all text-sm">{e.secret ? (e.set ? "•••••• set" : "not set") : e.value || <span className="text-muted">not set</span>}</div>
            <p className="text-xs text-muted">{e.help}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function AdminSettings() {
  const { setPage } = useApp();
  const [data, setData] = useState<SettingsBody | null>(null);
  const [edits, setEdits] = useState<Record<string, SettingValue | undefined>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState(false); // password prompt for sensitive changes
  const [pw, setPw] = useState("");
  const [totp, setTotp] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const [waiting, setWaiting] = useState(false); // restart armed, waiting for the last call to end
  const groupRefs = useRef<Record<string, HTMLElement | null>>({});

  const load = useCallback(async () => {
    try {
      setData(await settingsApi.get());
    } catch (e) {
      setFail((e as Error).message);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  // Opened from a setup check: scroll to the group that fixes it.
  useEffect(() => {
    if (!data) return;
    let g: string | null = null;
    try {
      g = sessionStorage.getItem("dialdeck.settingsGroup");
      sessionStorage.removeItem("dialdeck.settingsGroup");
    } catch {
      /* private mode */
    }
    if (g) groupRefs.current[g]?.scrollIntoView({ block: "start" });
  }, [data === null]); // eslint-disable-line react-hooks/exhaustive-deps

  // Poll while a restart is pending so the call count stays fresh.
  useEffect(() => {
    if (!data || data.pending === "none") return;
    // Back off 5 s -> 30 s and give up after ~10 minutes of "pending".
    const t0 = Date.now();
    let timer = 0;
    const tick = () => {
      const age = Date.now() - t0;
      if (age > 600_000) return;
      void load();
      timer = window.setTimeout(tick, age < 60_000 ? 5000 : 30_000);
    };
    timer = window.setTimeout(tick, 5000);
    return () => clearTimeout(timer);
  }, [data?.pending]); // eslint-disable-line react-hooks/exhaustive-deps

  if (fail && !data) return <div className="mx-auto max-w-2xl p-4 text-danger">{fail}</div>;
  if (!data) return <div className="mx-auto max-w-2xl p-4 text-muted">Loading...</div>;

  const dirtyKeys = Object.keys(edits).filter((k) => edits[k] !== undefined);
  const byKey = new Map(data.items.map((i) => [i.key, i]));
  const sensitiveDirty = dirtyKeys.some((k) => byKey.get(k)?.sensitive);

  function change(key: string, v: SettingValue | undefined) {
    setEdits((e) => {
      const n = { ...e };
      if (v === undefined) delete n[key];
      else n[key] = v;
      return n;
    });
    setErrors((e) => {
      const n = { ...e };
      delete n[key];
      return n;
    });
    setMsg("");
  }

  async function save(withPw: boolean) {
    setBusy(true);
    setFail("");
    setMsg("");
    try {
      const values: Record<string, SettingValue> = {};
      for (const k of dirtyKeys) values[k] = edits[k] as SettingValue;
      const body = await settingsApi.save(values, withPw ? pw : undefined, withPw && needTotp ? totp : undefined);
      setData(body);
      setEdits({});
      setErrors({});
      setAsk(false);
      setPw("");
      setTotp("");
      setNeedTotp(false);
      const n = body.applied?.length ?? 0;
      setMsg(n ? `Saved ${n} change${n === 1 ? "" : "s"}.` : "Nothing changed.");
    } catch (e) {
      const err = e as SettingsError;
      if (err.status === 401 && err.message === "totp_required") {
        setNeedTotp(true);
        setAsk(true);
      } else if (err.status === 401 && err.message === "password_required") {
        setAsk(true);
      } else if (err.status === 400 && Object.keys(err.errors ?? {}).length) {
        setErrors(err.errors);
        setAsk(false);
        setFail("Some values are not valid. Fix the marked fields and save again.");
      } else if (err.status === 400 && withPw) {
        setFail(err.message || "Wrong password");
      } else {
        setFail(err.message);
        if (err.status === 409) void load();
      }
    } finally {
      setBusy(false);
    }
  }

  function onSave(e?: FormEvent) {
    e?.preventDefault();
    if (dirtyKeys.length === 0) return;
    if (sensitiveDirty) {
      setAsk(true);
      return;
    }
    void save(false);
  }

  async function apply(mode: "now" | "when_idle") {
    setBusy(true);
    setFail("");
    try {
      const body = await settingsApi.apply(mode);
      setData(body);
      setWaiting(body.result === "restart_pending");
      setMsg(
        body.result === "restart_pending"
          ? "Restart pending: the phone server restarts as soon as the last call ends."
          : body.result === "reloaded"
            ? "Media settings reloaded. New calls use them."
            : "Applied.",
      );
    } catch (e) {
      setFail((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function cancelRestart() {
    setBusy(true);
    try {
      setData(await settingsApi.cancelRestart());
      setWaiting(false);
      setMsg("Pending restart cancelled.");
    } catch (e) {
      setFail((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const restart = data.pending === "asterisk_restart";
  const frozen = data.locked_all;

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4 pb-28" aria-label="Server settings" role="region">
      <div className="flex items-center gap-2">
        <button onClick={() => setPage("settings")} className="-ml-2 p-2 text-muted" aria-label="Back">
          <ChevronLeft />
        </button>
        <h1 className="text-xl font-semibold">Server settings</h1>
      </div>

      {frozen && (
        <p className="card flex items-start gap-2 p-4 text-sm">
          <Lock size={16} className="mt-0.5 shrink-0" /> Settings are locked (DIALDECK_SETTINGS_LOCKED). Change them in the environment and restart.
        </p>
      )}

      {data.pending !== "none" && (
        <section className="card space-y-3 border-warn p-4" aria-label="Pending changes">
          <p className="text-sm font-medium">{restart ? "Restart pending" : "Media settings changed"}</p>
          <p className="text-sm text-muted">
            {restart
              ? "The phone server has to restart to use the new settings. Registrations drop for a few seconds."
              : "Reload the media settings. Running calls are not affected; new calls use the new values."}{" "}
            {data.active_calls} active call{data.active_calls === 1 ? "" : "s"}.
          </p>
          {waiting && (
            <p className="text-sm font-medium" role="status">
              Restart pending until calls end.{" "}
              <button className="btn-ghost text-sm" disabled={busy} aria-label="Cancel pending restart" onClick={() => void cancelRestart()}>
                Cancel
              </button>
            </p>
          )}
          {!frozen && (
            <div className="flex flex-wrap gap-2">
              {restart ? (
                <>
                  <button className="btn-ghost text-sm" disabled={busy} aria-label="Restart when idle" onClick={() => void apply("when_idle")}>
                    Restart when idle
                  </button>
                  <button
                    className="btn-danger text-sm"
                    disabled={busy}
                    aria-label="Restart now"
                    onClick={() => {
                      if (data.active_calls === 0 || confirm(`This ends ${data.active_calls} active call(s). Restart now?`)) void apply("now");
                    }}
                  >
                    Restart now
                  </button>
                </>
              ) : (
                <button className="btn-primary text-sm" disabled={busy} aria-label="Reload media settings" onClick={() => void apply("now")}>
                  Reload media settings
                </button>
              )}
            </div>
          )}
        </section>
      )}

      <form onSubmit={onSave} className="space-y-4">
        {data.groups.map((g) => {
          const items = data.items.filter((i) => i.group === g.id);
          if (!items.length) return null;
          return (
            <section key={g.id} ref={(el) => {
                groupRefs.current[g.id] = el;
              }} className="scroll-mt-4">
              <h2 className="mb-2 text-sm font-medium text-muted">{g.label}</h2>
              <div className="card divide-y divide-border">
                {items.map((i) => (
                  <Field key={i.key} item={i} edit={edits[i.key]} error={errors[i.key]} onChange={(v) => change(i.key, v)} frozen={frozen} />
                ))}
              </div>
              {g.id === "ldap" && <LdapSection />}
            </section>
          );
        })}

        {ask && (
          <section className="card space-y-3 p-4" aria-label="Confirm with password">
            <p className="text-sm font-medium">Confirm with your password</p>
            <p className="text-sm text-muted">These changes affect who can sign in. Enter your admin password{needTotp ? " and your two-step code" : ""}.</p>
            <input className="input" type="password" autoComplete="current-password" aria-label="Admin password" value={pw} onChange={(e) => setPw(e.target.value)} />
            {needTotp && (
              <input className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} aria-label="Two-step code" value={totp} onChange={(e) => setTotp(e.target.value)} />
            )}
            <div className="flex gap-2">
              <button type="button" className="btn-primary" disabled={busy || !pw} aria-label="Confirm settings" onClick={() => void save(true)}>
                Confirm and save
              </button>
              <button type="button" className="btn-ghost" onClick={() => setAsk(false)}>
                Cancel
              </button>
            </div>
          </section>
        )}
      </form>

      <EnvOnlyList items={data.env_only} />

      <div className="fixed inset-x-0 bottom-16 z-20 border-t border-border bg-surface md:bottom-0">
        <div className="mx-auto flex max-w-2xl items-center gap-3 p-3">
          <div className="min-w-0 flex-1 text-sm" role="status">
            {fail ? <span className="text-danger">{fail}</span> : msg ? <span className="text-ok">{msg}</span> : <span className="text-muted">{dirtyKeys.length ? `${dirtyKeys.length} unsaved change${dirtyKeys.length === 1 ? "" : "s"}` : "No changes"}</span>}
          </div>
          {dirtyKeys.length > 0 && (
            <button className="btn-ghost" onClick={() => { setEdits({}); setErrors({}); setFail(""); }}>
              Discard
            </button>
          )}
          <button className="btn-primary" disabled={busy || frozen || dirtyKeys.length === 0} aria-label="Save settings" onClick={() => onSave()}>
            Save
          </button>
        </div>
      </div>
    </div>
  );
}
