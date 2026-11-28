import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { setPolicyRestricted } from "./sipErrors";

/** Outbound call policy (batch F2). The server enforces it in the dialplan; this is for UI hints only. */
export type OutboundPolicy = {
  mode: "open" | "allowlist" | "blocklist";
  allow_numbers: string[];
  blocked_prefixes: string[];
  emergency_numbers: string[];
  restricted: boolean;
};

export type PolicyPreset = { label: string; mode: OutboundPolicy["mode"]; blocked_prefixes?: string[]; allow_numbers?: string[] };

export const DEFAULT_EMERGENCY = ["911", "112", "999", "000"];
export const POLICY_ENTRY = /^[0-9+*#xX]{1,20}$/;

/** Shown in the dialer when a call is refused by the owner's policy. */
export const POLICY_BLOCKED_MESSAGE = "Not allowed on this account";

export const getMyPolicy = () => api.get<OutboundPolicy>("/api/policy");

/** Digits as dialled, ignoring spaces and punctuation people paste in. */
export const normalizeDialled = (n: string) => n.replace(/[\s().-]/g, "");

let myEmergency: Promise<string[]> | null = null;
/** The signed-in user's emergency numbers (cached; the defaults when the policy can't be read). */
export function myEmergencyNumbers(): Promise<string[]> {
  myEmergency ??= getMyPolicy()
    .then((p) => p.emergency_numbers)
    .catch(() => {
      myEmergency = null;
      return DEFAULT_EMERGENCY;
    });
  return myEmergency;
}

export function isEmergency(number: string, list: string[] = DEFAULT_EMERGENCY): boolean {
  return list.includes(normalizeDialled(number));
}

/** One-line plain-language summary for the read-only notice ("What this account can call"). */
export function describePolicy(p: OutboundPolicy): string {
  if (p.mode === "allowlist") return p.allow_numbers.length ? `You can only call: ${p.allow_numbers.join(", ")} (and emergency numbers).` : "Outgoing calls are turned off (emergency numbers still work).";
  if (p.mode === "blocklist") return `Calls starting with ${p.blocked_prefixes.join(", ")} are blocked.`;
  return "";
}

/** Fetches the signed-in user's own policy once (null while loading or on error). */
export function useMyPolicy(): OutboundPolicy | null {
  const [p, setP] = useState<OutboundPolicy | null>(null);
  useEffect(() => {
    let live = true;
    getMyPolicy().then((v) => {
        setPolicyRestricted(!!v.restricted);
        if (live) setP(v);
      }).catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  return p;
}

/**
 * Emergency confirm gate for the dialer. Usage in Phone.tsx:
 *   const emergency = useEmergencyConfirm();
 *   // in the call handler:   if (!(await emergency.confirm(number))) return;
 *   // in the JSX:            {emergency.sheet}
 * `confirm` resolves true immediately for non-emergency numbers. The sheet is shown once per call attempt.
 */
export function useEmergencyConfirm(list?: string[]) {
  const [pending, setPending] = useState<string | null>(null);
  const resolver = useRef<((ok: boolean) => void) | null>(null);
  const mine = useMyPolicy();
  const numbers = list ?? mine?.emergency_numbers ?? DEFAULT_EMERGENCY;

  const confirm = useCallback(
    (number: string) => {
      if (!isEmergency(number, numbers)) return Promise.resolve(true);
      return new Promise<boolean>((resolve) => {
        resolver.current?.(false);
        resolver.current = resolve;
        setPending(normalizeDialled(number));
      });
    },
    [numbers],
  );
  const settle = (ok: boolean) => {
    resolver.current?.(ok);
    resolver.current = null;
    setPending(null);
  };
  return { confirm, pending, settle };
}
