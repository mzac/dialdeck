import type { Codec } from "../api";
import { t } from "./i18n";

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
    get auth_hint() {
      return t("shell.preset.generic.auth_hint");
    },
    get notes() {
      return t("shell.preset.generic.notes");
    },
  },
  {
    id: "freepbx",
    label: "FreePBX / Asterisk (PJSIP extension)",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    get auth_hint() {
      return t("shell.preset.freepbx.auth_hint");
    },
    get notes() {
      return t("shell.preset.freepbx.notes");
    },
    host_placeholder: "pbx.example.com",
  },
  {
    id: "3cx",
    label: "3CX",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    get auth_hint() {
      return t("shell.preset.3cx.auth_hint");
    },
    get notes() {
      return t("shell.preset.3cx.notes");
    },
    host_placeholder: "yourcompany.3cx.example",
  },
  {
    id: "fritzbox",
    label: "FRITZ!Box",
    server_host: "fritz.box",
    server_port: 5060,
    transport: "udp",
    codecs: ["alaw", "ulaw"],
    get auth_hint() {
      return t("shell.preset.fritzbox.auth_hint");
    },
    get notes() {
      return t("shell.preset.fritzbox.notes");
    },
  },
  {
    id: "grandstream",
    label: "Grandstream UCM",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    get auth_hint() {
      return t("shell.preset.grandstream.auth_hint");
    },
    get notes() {
      return t("shell.preset.grandstream.notes");
    },
    host_placeholder: "ucm.example.com",
  },
  {
    id: "yeastar",
    label: "Yeastar",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    get auth_hint() {
      return t("shell.preset.yeastar.auth_hint");
    },
    get notes() {
      return t("shell.preset.yeastar.notes");
    },
    host_placeholder: "pbx.example.com",
  },
  {
    id: "voipms",
    label: "voip.ms",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw"],
    get auth_hint() {
      return t("shell.preset.voipms.auth_hint");
    },
    get notes() {
      return t("shell.preset.voipms.notes");
    },
    host_placeholder: "toronto1.voip.ms",
  },
  {
    id: "twilio",
    label: "Twilio SIP domain",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw"],
    get auth_hint() {
      return t("shell.preset.twilio.auth_hint");
    },
    get notes() {
      return t("shell.preset.twilio.notes");
    },
    host_placeholder: "yourname.sip.twilio.com",
  },
  {
    id: "telnyx",
    label: "Telnyx",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    get auth_hint() {
      return t("shell.preset.telnyx.auth_hint");
    },
    get notes() {
      return t("shell.preset.telnyx.notes");
    },
    host_placeholder: "see your Telnyx SIP connection",
  },
  {
    id: "callcentric",
    label: "Callcentric",
    server_port: 5060,
    transport: "udp",
    codecs: ["ulaw", "alaw"],
    get auth_hint() {
      return t("shell.preset.callcentric.auth_hint");
    },
    get notes() {
      return t("shell.preset.callcentric.notes");
    },
    host_placeholder: "see your Callcentric account",
  },
  {
    id: "sipgate",
    label: "sipgate (Germany)",
    server_port: 5060,
    transport: "udp",
    codecs: ["alaw", "ulaw"],
    get auth_hint() {
      return t("shell.preset.sipgate.auth_hint");
    },
    get notes() {
      return t("shell.preset.sipgate.notes");
    },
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
