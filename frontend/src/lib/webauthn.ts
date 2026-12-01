/** Passkey (WebAuthn) client helpers. Plain navigator.credentials, no dependency; the server does all verification. */
import { api } from "../api";

export type CreationOptions = {
  challenge: string;
  rp: { name: string; id: string };
  user: { id: string; name: string; displayName: string };
  pubKeyCredParams: { type: "public-key"; alg: number }[];
  timeout?: number;
  authenticatorSelection?: AuthenticatorSelectionCriteria;
  attestation?: AttestationConveyancePreference;
  excludeCredentials?: { type: "public-key"; id: string }[];
};
export type RequestOptions = {
  challenge: string;
  rpId: string;
  timeout?: number;
  userVerification?: UserVerificationRequirement;
  allowCredentials?: { type: "public-key"; id: string }[];
};
export type Passkey = {
  id: number;
  label: string;
  created_at: string;
  last_used_at: string | null;
  backup_eligible: boolean;
  transports: string[];
};
export type PasskeyList = { available: boolean; reason: "" | "disabled" | "https_required" | "hostname_required" | "unusable_host"; items: Passkey[] };

/** Credential as the server expects it (see backend/api/passkeys.py CredIn). */
export type CredentialJSON = {
  id: string;
  response: {
    clientDataJSON: string;
    attestationObject?: string;
    authenticatorData?: string;
    signature?: string;
    userHandle?: string | null;
    transports?: string[];
  };
};

export const b64uToBuf = (s: string): ArrayBuffer => {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob(s.replace(/-/g, "+").replace(/_/g, "/") + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
};
export const bufToB64u = (buf: ArrayBuffer | null | undefined): string => {
  if (!buf) return "";
  let bin = "";
  for (const b of new Uint8Array(buf)) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
};

export const passkeysSupported = (): boolean => typeof window !== "undefined" && !!window.PublicKeyCredential && !!navigator.credentials;

/** Can the browser fill a passkey into the username field (conditional UI)? */
export async function conditionalSupported(): Promise<boolean> {
  try {
    return passkeysSupported() && (await PublicKeyCredential.isConditionalMediationAvailable?.()) === true;
  } catch {
    return false;
  }
}

/** True when the user closed or refused the browser's passkey prompt (not an error worth shouting about). */
export const isCancelled = (e: unknown): boolean => e instanceof DOMException && (e.name === "NotAllowedError" || e.name === "AbortError");

export async function createCredential(o: CreationOptions): Promise<CredentialJSON> {
  const cred = (await navigator.credentials.create({
    publicKey: {
      ...o,
      challenge: b64uToBuf(o.challenge),
      user: { ...o.user, id: b64uToBuf(o.user.id) },
      excludeCredentials: (o.excludeCredentials ?? []).map((c) => ({ type: c.type, id: b64uToBuf(c.id) })),
    },
  })) as PublicKeyCredential | null;
  if (!cred) throw new DOMException("No credential", "NotAllowedError");
  const r = cred.response as AuthenticatorAttestationResponse;
  return {
    id: bufToB64u(cred.rawId),
    response: {
      clientDataJSON: bufToB64u(r.clientDataJSON),
      attestationObject: bufToB64u(r.attestationObject),
      transports: r.getTransports?.() ?? [],
    },
  };
}

export async function getCredential(o: RequestOptions, opts?: { conditional?: boolean; signal?: AbortSignal }): Promise<CredentialJSON> {
  const cred = (await navigator.credentials.get({
    publicKey: {
      challenge: b64uToBuf(o.challenge),
      rpId: o.rpId,
      timeout: o.timeout,
      userVerification: o.userVerification ?? "required",
      allowCredentials: (o.allowCredentials ?? []).map((c) => ({ type: c.type, id: b64uToBuf(c.id) })),
    },
    ...(opts?.conditional ? { mediation: "conditional" as CredentialMediationRequirement } : {}),
    signal: opts?.signal,
  })) as PublicKeyCredential | null;
  if (!cred) throw new DOMException("No credential", "NotAllowedError");
  const r = cred.response as AuthenticatorAssertionResponse;
  return {
    id: bufToB64u(cred.rawId),
    response: {
      clientDataJSON: bufToB64u(r.clientDataJSON),
      authenticatorData: bufToB64u(r.authenticatorData),
      signature: bufToB64u(r.signature),
      userHandle: r.userHandle ? bufToB64u(r.userHandle) : null,
    },
  };
}

/** Add a passkey to the signed-in account. `password` only when the server asks for it (`password_required`). */
export async function registerPasskey(label: string, password?: string, totp?: string): Promise<Passkey> {
  const options = await api.post<CreationOptions>("/api/passkeys/register/begin", { ...(password ? { password } : {}), ...(totp ? { totp } : {}) });
  const credential = await createCredential(options);
  return api.post<Passkey>("/api/passkeys/register/finish", { credential, label });
}

/** Sign in without typing anything. Pass `conditional` + a signal for the autofill (conditional UI) flavour. */
export async function passkeySignIn<U>(opts?: { conditional?: boolean; signal?: AbortSignal; remember?: () => boolean }): Promise<U> {
  const options = await api.post<RequestOptions>("/api/passkeys/login/begin");
  const credential = await getCredential(options, opts);
  return api.post<U>("/api/passkeys/login/finish", { credential, ...(opts?.remember?.() ? { remember: true } : {}) });
}

/** Fresh assertion by one of the signed-in user's passkeys: good for one password-free confirmation (2 minutes). */
export async function passkeyReauth(purpose: "" | "unlock" = ""): Promise<void> {
  const options = await api.post<RequestOptions>("/api/passkeys/reauth/begin");
  const credential = await getCredential(options);
  await api.post("/api/passkeys/reauth/finish", purpose ? { credential, purpose } : { credential });
}
