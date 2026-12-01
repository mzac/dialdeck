import { KeyRound } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, type User } from "../api";
import Logo from "../components/Logo";
import { useApp } from "../store";
import Provision, { provisionToken } from "./Provision";
import { apiUrl } from "../lib/base";
import { type MessageKey, t as translate, useT } from "../lib/i18n";
import { rememberDefault } from "../lib/platform";
import { conditionalSupported, isCancelled, passkeysSupported, passkeySignIn } from "../lib/webauthn";

// Error codes the OIDC callback redirects with (backend/api/auth.py _oidc_fail) -> message keys.
const SSO_ERRORS: Record<string, MessageKey> = {
  unreachable: "login.sso.unreachable",
  refused: "login.sso.refused",
  expired: "login.sso.expired",
  failed: "login.sso.failed",
  signin_required: "login.sso.signinRequired",
  identity_taken: "login.sso.identityTaken",
  account_linked: "login.sso.accountLinked",
  identity_connected: "login.sso.identityConnected",
  no_username: "login.sso.noUsername",
  local_exists: "login.sso.localExists",
  no_account: "login.sso.noAccount",
  disabled: "login.sso.disabled",
  conflict: "login.sso.conflict",
};

export default function Login() {
  const [token, setToken] = useState(provisionToken());
  useEffect(() => {
    const h = () => setToken(provisionToken());
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);
  return token ? <Provision token={token} /> : <LoginForm />;
}

function LoginForm() {
  const t = useT();
  const setUser = useApp((s) => s.setUser);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [totp, setTotp] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const [firstRun, setFirstRun] = useState(false);
  const [legacy, setLegacy] = useState<{ username: string; password: string } | null>(null);
  const [oidc, setOidc] = useState<{ enabled: boolean; label: string } | null>(null);
  const [passkeys, setPasskeys] = useState(false);
  const [pkBusy, setPkBusy] = useState(false);
  const [remember, setRemember] = useState(rememberDefault);
  const [rememberMe, setRememberMe] = useState<{ enabled: boolean; days: number } | null>(null);
  const keep = !!rememberMe?.enabled && remember; // what we ask the server for (it caps it anyway)
  const keepRef = useRef(keep);
  useEffect(() => {
    keepRef.current = keep;
  }, [keep]);

  // Passkeys: the server says whether they can work here (HTTPS, not switched off); the browser says whether it has them.
  useEffect(() => {
    if (!passkeys) return;
    const ctl = new AbortController();
    let live = true;
    // Conditional UI: the username field offers saved passkeys; picking one signs in. Quietly absent where unsupported.
    void conditionalSupported().then(async (ok) => {
      if (!ok || !live) return;
      try {
        setUser(await passkeySignIn<User>({ conditional: true, signal: ctl.signal, remember: () => keepRef.current }));
      } catch {
        /* aborted (the user typed a password or pressed the button) or dismissed: nothing to show */
      }
    });
    return () => {
      live = false;
      ctl.abort();
    };
  }, [passkeys, setUser]);

  async function passkeyLogin() {
    setPkBusy(true);
    setError("");
    try {
      setUser(await passkeySignIn<User>({ remember: () => keepRef.current }));
    } catch (err) {
      if (!isCancelled(err)) setError(translate("login.passkey.failed"));
    } finally {
      setPkBusy(false);
    }
  }

  useEffect(() => {
    api
      .get<{
        first_run?: boolean;
        default_login?: { username: string; password: string };
        oidc?: { enabled: boolean; label: string };
        passkeys?: boolean;
        remember_me?: { enabled: boolean; days: number };
      }>("/api/auth/hint")
      .then((r) => {
        setFirstRun(!!r.first_run);
        setLegacy(r.default_login ?? null);
        if (r.oidc?.enabled) setOidc(r.oidc);
        if (r.remember_me) setRememberMe(r.remember_me);
        setPasskeys(!!r.passkeys && passkeysSupported());
      })
      .catch(() => {});
    // the OIDC callback sends failures back as /?sso_error=...
    const params = new URLSearchParams(window.location.search);
    const ssoError = params.get("sso_error");
    if (ssoError) {
      setError(translate(Object.hasOwn(SSO_ERRORS, ssoError) ? SSO_ERRORS[ssoError]! : "login.sso.generic")); // a code only: never show the URL's text
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setUser(await api.post<User>("/api/auth/login", { username, password, ...(needTotp ? { totp } : {}), ...(keep ? { remember: true } : {}) }));
    } catch (err) {
      const msg = (err as Error).message;
      if (msg === "totp_required") {
        setNeedTotp(true);
        setError("");
      } else {
        setError(msg);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="pt-safe pb-safe flex min-h-full items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-6">
        <div className="flex justify-center pb-2">
          <Logo big />
        </div>
        {oidc && (
          <>
            <a href={apiUrl(keep ? "/api/auth/oidc/start?remember=1" : "/api/auth/oidc/start")} className="btn-primary block w-full text-center">
              {t("login.signInWith", { label: oidc.label })}
            </a>
            <p className="text-center text-xs text-muted">{t("login.orUseAccount")}</p>
          </>
        )}
        {legacy && (
          <div className="rounded-xl border border-accent/40 bg-accent/10 p-3 text-sm">
            {t("login.firstRunDefault", { user: legacy.username, pass: legacy.password })}
          </div>
        )}
        {firstRun && <div className="rounded-xl border border-accent/40 bg-accent/10 p-3 text-sm">{t("login.firstRunLog")}</div>}
        <div>
          <label className="label" htmlFor="username">
            {t("login.username")}
          </label>
          <input
            id="username"
            className="input"
            autoComplete={passkeys ? "username webauthn" : "username"}
            autoCapitalize="none"
            autoCorrect="off"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="password">
            {t("login.password")}
          </label>
          <input
            id="password"
            className="input"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>
        {needTotp && (
          <div>
            <label className="label" htmlFor="totp">
              {t("login.totp")}
            </label>
            <input
              id="totp"
              className="input"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9 ]*"
              maxLength={7}
              autoFocus
              value={totp}
              onChange={(e) => setTotp(e.target.value)}
              required
            />
          </div>
        )}
        {rememberMe?.enabled && (
          <label className="flex items-center gap-2 text-sm" htmlFor="remember">
            <input id="remember" type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            {t("login.remember", { days: rememberMe.days })}
          </label>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
        <button className="btn-primary w-full" disabled={busy}>
          {busy ? t("login.signingIn") : t("login.signIn")}
        </button>
        {passkeys && (
          <button type="button" className="btn-ghost w-full" disabled={pkBusy} onClick={() => void passkeyLogin()}>
            <KeyRound size={16} aria-hidden="true" /> {pkBusy ? t("login.passkey.waiting") : t("login.passkey")}
          </button>
        )}
      </form>
    </div>
  );
}
