import { getLanguage, tRich, useT } from "../lib/i18n";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api, type User } from "../api";
import Logo from "../components/Logo";
import { apiUrl } from "../lib/base";
import { useReauth } from "../components/Reauth";
import { qrMatrix } from "../lib/qr";
import { useApp } from "../store";

/** Token from `#/provision/<token>` (or `#provision/<token>`), or null. */
export function provisionToken(): string | null {
  const m = /^#\/?provision\/([A-Za-z0-9_-]{20,128})$/.exec(location.hash);
  return m ? m[1] : null;
}

type Token = {
  id: number;
  purpose: "qr" | "invite";
  user_id: number;
  username: string;
  expires_at: string;
  token?: string;
  path?: string;
};

const linkOf = (t: Token) => `${location.origin}${t.path}`;

// These calls are unauthenticated and a 401 (wrong code) is normal: bypass api.ts so it does not mean "session lost".
async function open<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(apiUrl(path), {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : res.statusText);
  return data as T;
}

/** The page opened from a QR / invite link. Shown instead of the login form (and over the app when signed in). */
export default function Provision({ token }: { token: string }) {
  const t = useT();
  const setUser = useApp((s) => s.setUser);
  const signedIn = useApp((s) => s.user);
  const [info, setInfo] = useState<{ purpose: "qr" | "invite"; username: string; totp_required: boolean } | null>(null);
  const [dead, setDead] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    open<NonNullable<typeof info>>("/api/provision/info", { token })
      .then(setInfo)
      .catch((e: Error) => setDead(e.message));
  }, [token]);

  const leave = () => {
    history.replaceState(null, "", location.pathname + location.search);
    location.hash = "";
  };

  async function redeem(e?: FormEvent) {
    e?.preventDefault();
    if (info?.purpose === "invite" && password !== confirm) return setError(t("auth.prov.mismatch"));
    setBusy(true);
    setError("");
    try {
      await open("/api/provision/redeem", {
        token,
        ...(info?.purpose === "invite" ? { password } : {}),
        ...(info?.totp_required ? { totp: code } : {}),
      });
      history.replaceState(null, "", location.pathname + location.search); // the token is spent: don't keep it in the URL
      setUser(await api.get<User>("/api/auth/me"));
      location.hash = "";
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="pt-safe pb-safe flex min-h-full items-center justify-center p-4">
      <form onSubmit={redeem} className="card w-full max-w-sm space-y-4 p-6">
        <div className="flex justify-center pb-2">
          <Logo big />
        </div>
        {dead ? (
          <>
            <p role="alert" className="text-sm text-danger">
              {dead}
            </p>
            <button type="button" className="btn-primary w-full" onClick={leave}>
              {t("auth.prov.goLogin")}
            </button>
          </>
        ) : !info ? (
          <p className="text-center text-sm text-muted">{t("auth.prov.checking")}</p>
        ) : (
          <>
            <p className="text-sm">
              {info.purpose === "invite" ? (
                <>
                  {tRich("auth.prov.welcome", { name: <b>{info.username}</b> })}
                </>
              ) : (
                <>
                  {tRich("auth.prov.signInAs", { name: <b>{info.username}</b> })}
                </>
              )}
            </p>
            {signedIn && signedIn.username !== info.username && (
              <p className="text-xs text-muted">
                {tRich("auth.prov.replaces", { name: <b>{signedIn.username}</b> })}
              </p>
            )}
            <input type="text" autoComplete="username" hidden readOnly value={info.username} />
            {info.purpose === "invite" && (
              <>
                <div>
                  <label className="label" htmlFor="pv-pw">
                    {t("auth.pw.new")}
                  </label>
                  <input id="pv-pw" className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
                </div>
                <div>
                  <label className="label" htmlFor="pv-pw2">
                    {t("auth.pw.confirm")}
                  </label>
                  <input id="pv-pw2" className="input" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
                </div>
              </>
            )}
            {info.totp_required && (
              <div>
                <label className="label" htmlFor="pv-totp">
                  {t("auth.prov.code")}
                </label>
                <input id="pv-totp" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={7} value={code} onChange={(e) => setCode(e.target.value)} required />
              </div>
            )}
            {error && (
              <p role="alert" className="text-sm text-danger">
                {error}
              </p>
            )}
            <button className="btn-primary w-full" disabled={busy}>
              {busy ? t("auth.prov.working") : info.purpose === "invite" ? t("auth.prov.setAndSign") : t("auth.prov.signHere")}
            </button>
            <button type="button" className="btn-ghost w-full" onClick={leave}>
              {t("shell.common.cancel")}
            </button>
          </>
        )}
      </form>
    </div>
  );
}

function QrSvg({ text }: { text: string }) {
  const t = useT();
  const m = useMemo(() => qrMatrix(text), [text]);
  const n = m.length;
  const path = m.flatMap((row, y) => row.map((d, x) => (d ? `M${x + 4} ${y + 4}h1v1h-1z` : ""))).join("");
  return (
    <svg role="img" aria-label={t("auth.prov.qr")} viewBox={`0 0 ${n + 8} ${n + 8}`} className="mx-auto w-56 max-w-full rounded-lg" shapeRendering="crispEdges">
      <rect width="100%" height="100%" fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}

function useCountdown(iso: string | undefined): number {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (!iso) return;
    const tick = () => setLeft(Math.max(0, Math.round((Date.parse(iso) - Date.now()) / 1000)));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [iso]);
  return left;
}

/** "Sign in another device": a 10-minute QR + link for your own account (admins: pass `userId` for someone else). */
export function SignInAnotherDevice({ userId }: { userId?: number }) {
  const t = useT();
  const [tok, setTok] = useState<Token | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const left = useCountdown(tok?.expires_at);
  const { ask, node } = useReauth();

  async function create() {
    setError("");
    if (userId) {  // a code for someone else's account needs the admin's password
      ask(t("auth.prov.createCodeAsk"), async (c) => setTok(await api.post<Token>("/api/provision/qr", { user_id: userId, ...c })));
      return;
    }
    try {
      setTok(await api.post<Token>("/api/provision/qr", {}));
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function cancel() {
    if (tok) await api.del(`/api/provision/${tok.id}`).catch(() => {});
    setTok(null);
  }

  if (!tok || left === 0) {
    return (
      <div className="space-y-2">
        {node}
        {tok && <p className="text-sm text-muted">{t("auth.prov.expired")}</p>}
        {error && <p className="text-sm text-danger">{error}</p>}
        <button className="btn-primary w-full" onClick={create}>
          {t("auth.prov.another")}
        </button>
      </div>
    );
  }
  const link = linkOf(tok);
  return (
    <div className="space-y-3 text-center">
      <p className="text-sm text-muted">
        {tok.username
          ? t("auth.prov.scanAs", { name: tok.username, time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` })
          : t("auth.prov.scan", { time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` })}
      </p>
      <QrSvg text={link} />
      <div className="flex gap-2">
        <button
          className="btn-ghost flex-1"
          onClick={() => {
            void navigator.clipboard?.writeText(link).then(() => setCopied(true));
          }}
        >
          {copied ? t("about.copied") : t("auth.prov.copyLink")}
        </button>
        <button className="btn-danger flex-1" onClick={cancel}>
          {t("auth.prov.cancelCode")}
        </button>
      </div>
    </div>
  );
}

/** Admin: invite links (7 days) for a new or existing user, plus the list of outstanding links with revoke. */
export function InviteLinks({ users }: { users?: { id: number; username: string }[] }) {
  const t = useT();
  const [list, setList] = useState<Token[]>([]);
  const [username, setUsername] = useState("");
  const [existing, setExisting] = useState("");
  const [fresh, setFresh] = useState<Token | null>(null);
  const [error, setError] = useState("");
  const { ask, node } = useReauth();

  const load = useCallback(() => api.get<Token[]>("/api/provision").then(setList).catch(() => {}), []);
  useEffect(() => {
    void load();
  }, [load]);

  function create(e: FormEvent) {
    e.preventDefault();
    setError("");
    const body = existing ? { user_id: Number(existing) } : { username };
    ask(t("auth.prov.createInviteAsk"), async (c) => {
      setFresh(await api.post<Token>("/api/provision/invite", { ...body, ...c }));
      setUsername("");
      void load();
    });
  }

  return (
    <div className="space-y-3">
      {node}
      <form onSubmit={create} className="space-y-2">
        {!existing && (
          <input className="input" aria-label={t("auth.prov.newUser")} placeholder={t("auth.prov.newUser")} autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} required />
        )}
        {users && (
          <select className="input" aria-label={t("auth.prov.existing")} value={existing} onChange={(e) => setExisting(e.target.value)}>
            <option value="">{t("auth.prov.aNewUser")}</option>
            {users.map((u) => (
              <option key={u.id} value={u.id}>
                {u.username}
              </option>
            ))}
          </select>
        )}
        {error && <p className="text-sm text-danger">{error}</p>}
        <button className="btn-primary w-full">{t("auth.prov.createInvite")}</button>
      </form>
      {fresh && (
        <div className="rounded-xl border border-accent/40 bg-accent/10 p-3 text-sm">
          <p>
            {tRich("auth.prov.inviteFor", { name: <b>{fresh.username}</b> })}
          </p>
          <p aria-label={t("auth.prov.inviteLink")} dir="ltr" className="mt-1 text-start break-all font-mono text-xs">
            {linkOf(fresh)}
          </p>
          <button className="mt-2 font-medium text-accent" onClick={() => void navigator.clipboard?.writeText(linkOf(fresh))}>
            {t("auth.prov.copyLink")}
          </button>
        </div>
      )}
      {list.length > 0 && (
        <ul className="divide-y divide-border text-sm">
          {list.map((tk) => (
            <li key={tk.id} className="flex items-center justify-between gap-2 py-2">
              <span>
                {tk.username} <span className="text-muted">· {tk.purpose === "qr" ? t("auth.prov.kindQr") : t("auth.prov.kindInvite")} · {t("auth.prov.until", { when: new Date(tk.expires_at).toLocaleString(getLanguage()) })}</span>
              </span>
              <button
                className="text-danger"
                aria-label={t("auth.prov.revokeAria", { kind: tk.purpose === "qr" ? t("auth.prov.kindQr") : t("auth.prov.kindInvite"), name: tk.username })}
                onClick={() => void api.del(`/api/provision/${tk.id}`).then(load)}
              >
                {t("auth.prov.revoke")}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
