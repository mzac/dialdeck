import type { Codec } from "../api";

export type Preset = {
  id: string;
  label: string;
  /** Leave unset when the host is specific to the user's account/PBX. */
  server_host?: string;
  server_port: number;
  transport: "udp" | "tcp";
  codecs: Codec[];
  /** What to put in the username field. */
  auth_hint: string;
  /** Provider-specific hints. Kept conservative: check your provider's own documentation. */
  notes: string;
  /** Placeholder for the server field when no fixed host is known. */
  host_placeholder?: string;
};

const ALL_PRESETS: Preset[] = [
  {
    id: "generic",
    label: "Generic SIP",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    auth_hint: "The SIP username or extension your provider gave you.",
    notes: "Use the details you would enter in a desk phone or softphone.",
  },
  {
    id: "freepbx",
    label: "FreePBX / Asterisk (PJSIP extension)",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    auth_hint: "The extension number, e.g. 1001.",
    notes:
      "Create a PJSIP extension and use its secret as the password. Use the PBX's address as the server. If your PBX uses a non-default PJSIP port (FreePBX often uses 5160 for chan_sip, 5060 for PJSIP), change the port under Advanced.",
    host_placeholder: "pbx.example.com",
  },
  {
    id: "3cx",
    label: "3CX",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    auth_hint: "The extension number. 3CX shows a separate Authentication ID and password in the extension's phone provisioning details.",
    notes:
      "Put the extension in Username and the Authentication ID in Auth username (Advanced) if it differs. Use your 3CX FQDN as the server. 3CX may need the SIP port from its settings, and it may block unknown devices: allow this server's IP if registration fails.",
    host_placeholder: "yourcompany.3cx.example",
  },
  {
    id: "fritzbox",
    label: "FRITZ!Box",
    server_host: "fritz.box",
    server_port: 5060,
    transport: "udp",
    codecs: ["alaw", "ulaw"],
    auth_hint: "The username of the IP phone you created in the FRITZ!Box, not your FRITZ!Box admin login.",
    notes:
      "In the FRITZ!Box open Telephony > Telephony Devices > Set up new device > Telephone (with or without answering machine) > LAN/WLAN (IP telephone), and set a username and password. Use those here. DialDeck must be able to reach fritz.box: from another network use the FRITZ!Box's LAN IP instead and make sure the connection is allowed.",
  },
  {
    id: "grandstream",
    label: "Grandstream UCM",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    auth_hint: "The extension number.",
    notes:
      "Use the UCM's IP or hostname and the extension's SIP password. The UCM may require 'Allow Local Network Only' to be off, or the DialDeck server's address to be in its allowed list. Check the SIP port in the UCM settings.",
    host_placeholder: "ucm.example.com",
  },
  {
    id: "yeastar",
    label: "Yeastar",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    auth_hint: "The extension number, with the extension's registration password.",
    notes:
      "Use the PBX's address as the server. Yeastar's extension settings have a separate registration name and password; use the registration name as Username (and Auth username if different). Check that SIP registrations from this server's IP are allowed.",
    host_placeholder: "pbx.example.com",
  },
  {
    id: "voipms",
    label: "voip.ms",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw"],
    auth_hint: "Your sub-account username (looks like 123456_name), not your main account login.",
    notes:
      "Create a sub-account in the voip.ms portal and use its username and password. Pick one of voip.ms's POP servers near you for the server (for example toronto1.voip.ms; see their server list). G.711 µ-law is the usual codec. Restrict the sub-account's allowed IPs if you can.",
    host_placeholder: "toronto1.voip.ms",
  },
  {
    id: "twilio",
    label: "Twilio SIP domain",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw"],
    auth_hint: "A username from a Credential List attached to your Twilio SIP Domain.",
    notes:
      "Twilio requires a SIP Domain with a Credential List for registration. Use the domain (yourname.sip.twilio.com) as the server. Twilio recommends TLS, which DialDeck does not support yet toward upstream; check that your Twilio domain still allows UDP/TCP registration, and keep credentials strong.",
    host_placeholder: "yourname.sip.twilio.com",
  },
  {
    id: "telnyx",
    label: "Telnyx",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    auth_hint: "The SIP connection's username (credential authentication).",
    notes:
      "Create a SIP connection with credential authentication in the Telnyx portal and use that username and password. Telnyx documents its registration server in the connection settings; enter it here.",
    host_placeholder: "see your Telnyx SIP connection",
  },
  {
    id: "callcentric",
    label: "Callcentric",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    auth_hint: "Your Callcentric number (e.g. 1777xxxxxxx) or extension, as shown in your account.",
    notes: "Use the SIP server name Callcentric lists for your account and the SIP password from your account's settings (not your web login password).",
    host_placeholder: "see your Callcentric account",
  },
  {
    id: "sipgate",
    label: "sipgate (Germany)",
    server_port: 5060,
    transport: "udp",
    codecs: ["alaw", "ulaw"],
    auth_hint: "Your SIP ID (e.g. 1234567e0) from the sipgate account settings.",
    notes: "In the sipgate web portal, open the device's SIP credentials: use the SIP ID as Username and the SIP password shown there (not your login password). Enter the registrar name shown there as server.",
    host_placeholder: "see your sipgate SIP credentials",
  },
];

export const GENERIC_PRESET = ALL_PRESETS.find((p) => p.id === "generic")!;

export function findPreset(id: string): Preset {
  return PRESETS.find((p) => p.id === id) ?? GENERIC_PRESET;
}

/** Generic SIP first (the default), then the rest alphabetically by label, ignoring case. */
export const PRESETS = [
  ...ALL_PRESETS.filter((p) => p.id === "generic"),
  ...ALL_PRESETS.filter((p) => p.id !== "generic").sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: "base" })),
];
