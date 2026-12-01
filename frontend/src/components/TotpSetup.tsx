import { type FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import { KeyRound } from "lucide-react";
import { phone } from "../phone/engine";
import { useT } from "../lib/i18n";
import { SaveStatus, SettingsCard, SettingsCardSkeleton } from "./settings/ui";

/** Two-step sign-in (authenticator app). Self-contained: drop <TotpSetup /> into a settings page. */
export default function TotpSetup() {
  const t = useT();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [pending, setPending] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [asking, setAsking] = useState(false); // asking for password + code to turn it off
  const [starting, setStarting] = useState(false); // asking for the password to begin setup
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    api
      .get<{ enabled: boolean }>("/api/auth/totp")
      .then((r) => setEnabled(r.enabled))
      .catch(() => setLoadFailed(true));
  }, []);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const start = (e: FormEvent) => {
    e.preventDefault();
    return run(async () => {
      setPending(await api.post("/api/auth/totp/setup", { password }));
      setStarting(false);
      setPassword("");
    });
  };

  const enable = (e: FormEvent) => {
    e.preventDefault();
    return run(async () => {
      await api.post("/api/auth/totp/enable", { code });
      void phone.refreshAllLines();
      setEnabled(true);
      setPending(null);
      setCode("");
    });
  };

  const disable = (e: FormEvent) => {
    e.preventDefault();
    return run(async () => {
      await api.post("/api/auth/totp/disable", { password, code });
      void phone.refreshAllLines();
      setEnabled(false);
      setAsking(false);
      setPassword("");
      setCode("");
    });
  };

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked: the text is selectable anyway */
    }
  }

  if (loadFailed) return null;
  if (enabled === null) return <SettingsCardSkeleton rows={1} title={t("settings.twoFactor")} />;

  return (
    <SettingsCard
      id="settings-twofa"
      tabIndex={-1}
      ariaLabel={t("settings.twoFactor")}
      title={t("settings.twoFactor")}
      icon={KeyRound}
      help={
        enabled
          ? t("auth.totp.helpOn")
          : t("auth.totp.helpOff")
      }
    >

      {!enabled && !pending && !starting && (
        <button className="btn-ghost" onClick={() => setStarting(true)} disabled={busy}>
          {t("auth.totp.setup")}
        </button>
      )}

      {!enabled && !pending && starting && (
        <form onSubmit={start} className="space-y-3">
          <div>
            <label className="label" htmlFor="totp-setup-pw">
              {t("settings.backup.password")}
            </label>
            <input
              id="totp-setup-pw"
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy}>
              {t("auth.totp.continue")}
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => {
                setStarting(false);
                setPassword("");
              }}
            >
              {t("shell.common.cancel")}
            </button>
          </div>
        </form>
      )}

      {!enabled && pending && (
        <form onSubmit={enable} className="space-y-3">
          <p className="text-sm">
            {t("auth.totp.addKey")}
          </p>
          <code dir="ltr" className="block break-all rounded-xl bg-surface-2 p-3 text-start text-sm select-all">{pending.secret}</code>
          <div className="flex gap-2">
            <button type="button" className="btn-ghost" onClick={() => copy(pending.secret)}>
              {copied ? t("about.copied") : t("auth.totp.copyKey")}
            </button>
            <a className="btn-ghost" href={pending.uri}>
              {t("auth.totp.open")}
            </a>
          </div>
          <div>
            <label className="label" htmlFor="totp-code">
              {t("auth.totp.thenCode")}
            </label>
            <input
              id="totp-code"
              className="input"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={7}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              required
            />
          </div>
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy}>
              {t("auth.totp.turnOn")}
            </button>
            <button type="button" className="btn-ghost" onClick={() => setPending(null)}>
              {t("shell.common.cancel")}
            </button>
          </div>
        </form>
      )}

      {enabled && !asking && (
        <button className="btn-ghost text-danger" onClick={() => setAsking(true)}>
          {t("auth.totp.turnOff")}
        </button>
      )}

      {enabled && asking && (
        <form onSubmit={disable} className="space-y-3">
          <div>
            <label className="label" htmlFor="totp-pw">
              {t("settings.backup.password")}
            </label>
            <input
              id="totp-pw"
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="label" htmlFor="totp-off-code">
              {t("auth.totp.current")}
            </label>
            <input
              id="totp-off-code"
              className="input"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={7}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              required
            />
          </div>
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy}>
              {t("auth.totp.turnOff")}
            </button>
            <button type="button" className="btn-ghost" onClick={() => setAsking(false)}>
              {t("shell.common.cancel")}
            </button>
          </div>
        </form>
      )}

      <SaveStatus msg={error ? { ok: false, text: error } : null} />
    </SettingsCard>
  );
}
