import { Lock, ShieldAlert } from "lucide-react";
import { SubPageHeader } from "../components/settings/ui";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { type EnvOnly, type SettingItem, settingsApi, SettingsError, type SettingsBody, type SettingValue } from "../lib/settingsApi";
import { type MessageKey, useT } from "../lib/i18n";
import HelpTip from "../components/HelpTip";
import LdapSection from "../components/settings/LdapSection";

const APPLY_NOTE: Record<SettingItem["apply"], MessageKey | ""> = {
  live: "",
  rtp_reload: "admin.settings.apply.rtp",
  asterisk_restart: "admin.settings.apply.restart",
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
        <span className="text-sm">{shown === true ? t("admin.settings.on") : t("admin.settings.off")}</span>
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
        {!item.options.includes("") && item.default === "" && <option value="">{t("admin.settings.default")}</option>}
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
        <span className="input flex-1 text-muted">{t("admin.settings.secretSet")}</span>
        {!disabled && (
          <>
            <button type="button" className="btn-ghost px-3 text-sm" aria-label={t("admin.settings.replaceAria", { name: item.label })} onClick={() => onChange("")}>
              {t("admin.settings.replace")}
            </button>
            <button type="button" className="btn-ghost px-3 text-sm text-danger" aria-label={t("admin.settings.clearAria", { name: item.label })} onClick={() => onChange(null)}>
              {t("admin.settings.clear")}
            </button>
          </>
        )}
      </div>
    ) : edit === null ? (
      <div className="flex items-center gap-2">
        <span className="input flex-1 text-muted">{t("admin.settings.willClear")}</span>
        <button type="button" className="btn-ghost px-3 text-sm" onClick={() => onChange(undefined)}>
          {t("admin.settings.undo")}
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
          placeholder={item.secret_set ? t("admin.settings.newValue") : t("admin.settings.notSet")}
          disabled={disabled}
          value={typeof edit === "string" ? edit : ""}
          onChange={(e) => onChange(e.target.value === "" && !item.secret_set ? undefined : e.target.value)}
        />
        {dirty && (
          <button type="button" className="btn-ghost px-3 text-sm" onClick={() => onChange(undefined)}>
            {t("shell.common.cancel")}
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
          <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted" title={t("admin.settings.envSet", { name: item.env_var })}>
            <Lock size={12} aria-hidden="true" /> {t("admin.settings.envSet", { name: item.env_var })}
          </span>
        )}
        {item.sensitive && !item.locked && (
          <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-warn" title={t("admin.settings.sensitiveTitle")}>
            <ShieldAlert size={12} aria-hidden="true" /> {t("admin.settings.sensitive")}
          </span>
        )}
        {dirty && <span className="text-xs text-accent">{t("admin.settings.changed")}</span>}
      </div>
      {control}
      <p className="mt-1 text-xs text-muted">
        {item.help} {APPLY_NOTE[item.apply] && t(APPLY_NOTE[item.apply] as MessageKey)}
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
  const t = useT();
  return (
    <section>
      <h2 className="mb-2 text-sm font-medium text-muted">{t("admin.settings.envOnly")}</h2>
      <ul className="card divide-y divide-border">
        {items.map((e) => (
          <li key={e.env_var} className="px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <code className="text-sm">{e.env_var}</code>
              <span className="inline-flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">
                <Lock size={12} aria-hidden="true" /> {t("admin.settings.envOnlyBadge")}
              </span>
            </div>
            <div className="mt-1 break-all text-sm">{e.secret ? (e.set ? t("admin.settings.secretSet") : t("admin.settings.notSetLower")) : e.value || <span className="text-muted">{t("admin.settings.notSetLower")}</span>}</div>
            <p className="text-xs text-muted">{e.help}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function AdminSettings() {
  const t = useT();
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
    const started = Date.now();
    let timer = 0;
    const tick = () => {
      const age = Date.now() - started;
      if (age > 600_000) return;
      void load();
      timer = window.setTimeout(tick, age < 60_000 ? 5000 : 30_000);
    };
    timer = window.setTimeout(tick, 5000);
    return () => clearTimeout(timer);
  }, [data?.pending]); // eslint-disable-line react-hooks/exhaustive-deps

  if (fail && !data) return <div className="mx-auto max-w-2xl p-4 text-danger">{fail}</div>;
  if (!data) return <div className="mx-auto max-w-2xl p-4 text-muted">{t("settings.loading")}</div>;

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
      setMsg(n ? t("admin.settings.saved", { n }) : t("admin.settings.nothing"));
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
        setFail(t("admin.settings.invalid"));
      } else if (err.status === 400 && withPw) {
        setFail(err.message || t("admin.settings.wrongPassword"));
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
          ? t("admin.settings.msg.pending")
          : body.result === "reloaded"
            ? t("admin.settings.msg.reloaded")
            : t("admin.settings.msg.applied"),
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
      setMsg(t("admin.settings.msg.cancelled"));
    } catch (e) {
      setFail((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const restart = data.pending === "asterisk_restart";
  const frozen = data.locked_all;

  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4 pb-28" aria-label={t("settings.row.adminsettings")} role="region">
      <SubPageHeader title={t("settings.row.adminsettings")} />

      {frozen && (
        <p className="card flex items-start gap-2 p-4 text-sm">
          <Lock size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> {t("admin.settings.locked")}
        </p>
      )}

      {data.pending !== "none" && (
        <section className="card space-y-3 border-warn p-4" aria-label={t("admin.settings.pending")}>
          <p className="text-sm font-medium">{restart ? t("admin.settings.restartPending") : t("admin.settings.mediaChanged")}</p>
          <p className="text-sm text-muted">
            {restart ? t("admin.settings.restartHelp") : t("admin.settings.mediaHelp")} {t("admin.settings.activeCalls", { n: data.active_calls })}
          </p>
          {waiting && (
            <p className="text-sm font-medium" role="status">
              {t("admin.settings.waiting")}{" "}
              <button className="btn-ghost text-sm" disabled={busy} aria-label={t("admin.settings.cancelRestart")} onClick={() => void cancelRestart()}>
                {t("shell.common.cancel")}
              </button>
            </p>
          )}
          {!frozen && (
            <div className="flex flex-wrap gap-2">
              {restart ? (
                <>
                  <button className="btn-ghost text-sm" disabled={busy} aria-label={t("admin.settings.restartIdle")} onClick={() => void apply("when_idle")}>
                    {t("admin.settings.restartIdle")}
                  </button>
                  <button
                    className="btn-danger text-sm"
                    disabled={busy}
                    aria-label={t("admin.settings.restartNow")}
                    onClick={() => {
                      if (data.active_calls === 0 || confirm(t("admin.settings.restartConfirm", { n: data.active_calls }))) void apply("now");
                    }}
                  >
                    {t("admin.settings.restartNow")}
                  </button>
                </>
              ) : (
                <button className="btn-primary text-sm" disabled={busy} aria-label={t("admin.settings.reload")} onClick={() => void apply("now")}>
                  {t("admin.settings.reload")}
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
          <section className="card space-y-3 p-4" aria-label={t("admin.settings.confirmAria")}>
            <p className="text-sm font-medium">{t("admin.settings.confirmTitle")}</p>
            <p className="text-sm text-muted">{needTotp ? t("admin.settings.confirmHelpTotp") : t("admin.settings.confirmHelp")}</p>
            <input className="input" type="password" autoComplete="current-password" aria-label={t("admin.settings.adminPassword")} value={pw} onChange={(e) => setPw(e.target.value)} />
            {needTotp && (
              <input className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} aria-label={t("admin.settings.twoStep")} value={totp} onChange={(e) => setTotp(e.target.value)} />
            )}
            <div className="flex gap-2">
              <button type="button" className="btn-primary" disabled={busy || !pw} aria-label={t("admin.settings.confirmBtn")} onClick={() => void save(true)}>
                {t("admin.settings.confirmSave")}
              </button>
              <button type="button" className="btn-ghost" onClick={() => setAsk(false)}>
                {t("shell.common.cancel")}
              </button>
            </div>
          </section>
        )}
      </form>

      <EnvOnlyList items={data.env_only} />

      <div className="fixed inset-x-0 bottom-16 z-20 border-t border-border bg-surface md:bottom-0">
        <div className="mx-auto flex max-w-2xl items-center gap-3 p-3">
          <div className="min-w-0 flex-1 text-sm" role="status">
            {fail ? <span className="text-danger">{fail}</span> : msg ? <span className="text-ok">{msg}</span> : <span className="text-muted">{dirtyKeys.length ? t("admin.settings.unsaved", { n: dirtyKeys.length }) : t("admin.settings.noChanges")}</span>}
          </div>
          {dirtyKeys.length > 0 && (
            <button className="btn-ghost" onClick={() => { setEdits({}); setErrors({}); setFail(""); }}>
              {t("admin.settings.discard")}
            </button>
          )}
          <button className="btn-primary" disabled={busy || frozen || dirtyKeys.length === 0} aria-label={t("admin.settings.saveBtn")} onClick={() => onSave()}>
            {t("shell.common.save")}
          </button>
        </div>
      </div>
    </div>
  );
}
