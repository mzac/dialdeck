import { type MessageKey, t } from "./i18n";

export type HumanSipError = { title: string; detail: string; fix?: string };

/** SIP codes with their own text (keys `err.sip.<code>.title|detail|fix` in i18n/en/errors.json), and which have a fix. */
const CODES = new Set([400, 401, 403, 404, 408, 480, 481, 484, 486, 487, 488, 500, 502, 503, 600, 603]);
const NO_FIX = new Set([487, 603]);

const build = (prefix: string, hasFix: boolean, params?: Record<string, string>): HumanSipError => ({
  title: t(`${prefix}.title` as MessageKey, params),
  detail: t(`${prefix}.detail` as MessageKey, params),
  ...(hasFix && { fix: t(`${prefix}.fix` as MessageKey, params) }),
});

/** F2: set from the user's own outbound policy. A 403 before ringing on such an account is the policy, not the PBX. */
let policyRestricted = false;
export const setPolicyRestricted = (v: boolean) => {
  policyRestricted = v;
};

/** Plain-language text for a SIP failure code (407 is treated as 401; unknown codes get a generic fallback). */
export function humanSipError(code: number, reason = "", ringing = false): HumanSipError {
  if (code === 403 && policyRestricted && !ringing) return build("err.sip.policy", true);
  const known = code === 407 ? 401 : code;
  if (CODES.has(known)) return build(`err.sip.${known}`, !NO_FIX.has(known));
  const raw = reason ? `${code} ${reason}` : String(code);
  if (code >= 500 && code < 600) return build("err.sip.5xx", true, { raw });
  if (code >= 600) return build("err.sip.6xx", false, { raw });
  return build("err.sip.other", true, { raw });
}

/** Failures that are not SIP responses (WebSocket down, ICE/media failure). */
export function humanTransportError(kind: "ws" | "ice" | "media" | "network"): HumanSipError {
  switch (kind) {
    case "ws":
      return build("err.ws", true);
    case "ice":
    case "media":
      return build("err.media", true);
    default:
      return build("err.network", true);
  }
}

/** One-line form: "Title. Fix." */
export const sipErrorLine = (e: HumanSipError) => (e.fix ? t("err.line", { title: e.title, fix: e.fix }) : e.title);
