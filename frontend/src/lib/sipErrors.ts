export type HumanSipError = { title: string; detail: string; fix?: string };

const TABLE: Record<number, HumanSipError> = {
  400: { title: "Request not understood", detail: "The phone server rejected the request as malformed.", fix: "Check the number for stray characters and try again." },
  401: { title: "Wrong username or password", detail: "Your PBX refused the sign-in.", fix: "Check the username (and auth username) and password for this account." },
  403: { title: "Not allowed", detail: "Your PBX forbids this call or account.", fix: "Check the account's permissions, or whether this destination is blocked by your provider." },
  404: { title: "Number not found", detail: "Nobody answers at that number.", fix: "Check the number, and any dialing prefix or country code." },
  408: { title: "No response", detail: "The other side did not answer in time.", fix: "Check your connection and the PBX address, then try again." },
  480: { title: "Unavailable", detail: "That person is not reachable right now.", fix: "Try again later." },
  481: { title: "Call no longer exists", detail: "The call was already ended on the server.", fix: "Start a new call." },
  484: { title: "Incomplete number", detail: "The number is too short or missing digits.", fix: "Dial the full number including area code." },
  486: { title: "Busy", detail: "The other party is on another call.", fix: "Try again in a moment." },
  487: { title: "Cancelled", detail: "The call was cancelled before it was answered." },
  488: { title: "No common audio format", detail: "Both sides could not agree on a codec.", fix: "Enable more codecs in the account settings." },
  500: { title: "Server error", detail: "Your PBX hit an internal error.", fix: "Try again; if it persists, tell your PBX administrator." },
  502: { title: "Gateway problem", detail: "The PBX could not reach the next hop.", fix: "Try again in a moment." },
  503: { title: "Service unavailable", detail: "The PBX or provider is overloaded or down.", fix: "Try again shortly." },
  600: { title: "Busy everywhere", detail: "The person is busy on all their devices.", fix: "Try again later." },
  603: { title: "Declined", detail: "The other party rejected the call." },
};

/** F2: set from the user's own outbound policy. A 403 before ringing on such an account is the policy, not the PBX. */
let policyRestricted = false;
export const setPolicyRestricted = (v: boolean) => {
  policyRestricted = v;
};

/** Plain-language text for a SIP failure code (407 is treated as 401; unknown codes get a generic fallback). */
export function humanSipError(code: number, reason = "", ringing = false): HumanSipError {
  if (code === 403 && policyRestricted && !ringing)
    return { title: "Not allowed on this account", detail: "An administrator limits which numbers this account can call.", fix: "Ask them to allow this number, or use another account." };
  const hit = TABLE[code === 407 ? 401 : code];
  if (hit) return hit;
  const raw = reason ? `${code} ${reason}` : String(code);
  if (code >= 500 && code < 600) return { title: "Server problem", detail: `The PBX reported an error (${raw}).`, fix: "Try again shortly." };
  if (code >= 600) return { title: "Call refused", detail: `The call was refused (${raw}).` };
  return { title: "Call failed", detail: `The call could not be completed (${raw}).`, fix: "Try again." };
}

/** Failures that are not SIP responses (WebSocket down, ICE/media failure). */
export function humanTransportError(kind: "ws" | "ice" | "media" | "network"): HumanSipError {
  switch (kind) {
    case "ws":
      return { title: "Can't reach the phone server", detail: "The connection to DialDeck was lost.", fix: "Check your network; DialDeck reconnects automatically." };
    case "ice":
    case "media":
      return { title: "No audio path", detail: "The call connected but sound could not flow between you.", fix: "Check your network, VPN or firewall, or try another network." };
    default:
      return { title: "Network problem", detail: "The request could not be sent.", fix: "Check your connection and try again." };
  }
}

/** One-line form: "Title. Fix." */
export const sipErrorLine = (e: HumanSipError) => (e.fix ? `${e.title}. ${e.fix}` : e.title);
