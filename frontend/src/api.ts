import { apiUrl } from "./lib/base";
import { emitAuthLost } from "./lib/events";

/** 401s on these are normal (wrong password, not signed in yet). */
const AUTH_PATHS = ["/api/auth/login", "/api/auth/me", "/api/auth/hint", "/api/passkeys/login", "/api/passkeys/reauth"];
/** 401 details that ask the signed-in admin to re-enter their password / code: not a lost session. */
const REAUTH_DETAILS = ["password_required", "totp_required", "Wrong code"];

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export type ReqOpts = { keepalive?: boolean };

async function request<T>(method: string, path: string, body?: unknown, opts?: ReqOpts): Promise<T> {
  const res = await fetch(apiUrl(path), {
    method,
    credentials: "same-origin",
    keepalive: opts?.keepalive,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && !AUTH_PATHS.some((p) => path.startsWith(p)) && !REAUTH_DETAILS.includes(data.detail)) emitAuthLost();
    let msg = res.statusText;
    if (typeof data.detail === "string") msg = data.detail;
    else if (Array.isArray(data.detail))
      msg = data.detail
        .map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg.replace(/^Value error, /, "")}`)
        .join("\n");
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

export const api = {
  get: <T>(p: string) => request<T>("GET", p),
  post: <T>(p: string, b?: unknown, o?: ReqOpts) => request<T>("POST", p, b ?? {}, o),
  put: <T>(p: string, b: unknown) => request<T>("PUT", p, b),
  patch: <T>(p: string, b: unknown) => request<T>("PATCH", p, b),
  del: <T>(p: string, o?: ReqOpts) => request<T>("DELETE", p, undefined, o),
};

export type User = {
  id: number;
  username: string;
  role: "admin" | "user";
  is_disabled: boolean;
  must_change_password: boolean;
  sso_linked?: boolean; // signs in through the identity provider (only on /api/auth/me)
};

export type Codec = "ulaw" | "alaw" | "g722" | "opus";

export type Profile = {
  id: number;
  owner_id: number;
  label: string;
  is_default: boolean;
  /** true: a line an admin shared with you (reduced view; it can't be your server default). */
  shared?: boolean;
  is_enabled: boolean;
  server_host: string;
  server_port: number;
  /** false: the port was left empty (5060 unless DNS SRV says otherwise). */
  server_port_explicit?: boolean;
  transport: "udp" | "tcp";
  username: string;
  auth_username: string;
  domain: string;
  display_name: string;
  codecs: Codec[];
  expiry: number;
  has_password: boolean;
  color?: string;
};

export type ProfileStatus = {
  id: number;
  label: string;
  owner: string;
  enabled: boolean;
  upstream: string;
  browsers: number;
  /** Set when DialDeck found the server through DNS SRV. */
  srv?: { target: string; port: number } | null;
};

export type Status = { asterisk: string; last_error: string; profiles: ProfileStatus[] };

export type WebRtcSession = {
  ws_path: string;
  username: string;
  password: string;
  domain: string;
  display_name: string;
  ice_servers: RTCIceServer[];
  video?: boolean;
};

export type Favorite = { id: number; name: string; number: string };
