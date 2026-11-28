// Feature-code buttons (J2): the code templates, the PBX presets and the pure helpers around them. No I/O here.
// A template holds digits and `* # + , ;` plus the placeholders {number} {ext} {slot}, which the UI asks for on press.

export type FeatureKind = "dial" | "dtmf" | "transfer" | "pickup";
export type FeatureWhere = "phone" | "incall" | "both";
export type Placeholder = "number" | "ext" | "slot";

export type FeatureButton = {
  id: number;
  label: string;
  kind: FeatureKind;
  template: string;
  profile_id: number | null;
  contact_id: number | null;
  where: FeatureWhere;
  position: number;
};

/** A button before it is saved. */
export type FeatureDraft = Pick<FeatureButton, "label" | "kind" | "template" | "where"> & Partial<Pick<FeatureButton, "profile_id" | "contact_id">>;

export const MAX_BUTTONS = 40;
export const KINDS: FeatureKind[] = ["dial", "dtmf", "transfer", "pickup"];

const TEMPLATE_RE = /^(?:[0-9*#+,;]|\{number\}|\{ext\}|\{slot\})+$/;

/** The same rule as the server: whitespace is dropped, up to 32 characters. */
export function normalizeTemplate(raw: string): string {
  return raw.replace(/\s/g, "");
}

export function validTemplate(raw: string): boolean {
  const v = normalizeTemplate(raw);
  return v.length > 0 && v.length <= 32 && TEMPLATE_RE.test(v);
}

/** The distinct placeholders of a template, in order of first use. */
export function placeholdersOf(template: string): Placeholder[] {
  const out: Placeholder[] = [];
  for (const m of template.matchAll(/\{(number|ext|slot)\}/g)) {
    const p = m[1] as Placeholder;
    if (!out.includes(p)) out.push(p);
  }
  return out;
}

/** Substitute the placeholders. Values keep only the characters a dial string allows. */
export function fillTemplate(template: string, values: Partial<Record<Placeholder, string>>): string {
  return template.replace(/\{(number|ext|slot)\}/g, (_, k: Placeholder) => (values[k] ?? "").replace(/[^0-9*#+A-Za-z]/g, ""));
}

/** Which kinds make sense where: the dialer places calls, a live call sends tones and transfers. */
const ON_PHONE: FeatureKind[] = ["dial", "pickup"];
const IN_CALL: FeatureKind[] = ["dtmf", "transfer"];

export type StripContext = { where: "phone" | "incall"; profileId: number | null; contactId?: number | null };

/** The buttons for one surface. Line-scoped buttons only show on their line; contact-scoped ones only on a call with that contact. */
export function visibleButtons(all: FeatureButton[], ctx: StripContext): FeatureButton[] {
  const kinds = ctx.where === "phone" ? ON_PHONE : IN_CALL;
  return all
    .filter((b) => kinds.includes(b.kind) && (b.where === "both" || b.where === ctx.where))
    .filter((b) => b.profile_id === null || b.profile_id === ctx.profileId)
    .filter((b) => (b.contact_id === null ? true : ctx.where === "incall" && b.contact_id === ctx.contactId))
    .sort((a, b) => a.position - b.position || a.id - b.id);
}

// ---- presets ("verify on your PBX": codes differ between installations) ----

export type Forwarding = { on: string; off: string };
export type Preset = { id: string; name: string; buttons: FeatureDraft[]; forwarding: Forwarding };

const park = (code: string): FeatureDraft[] => [
  { label: "Park", kind: "transfer", template: code, where: "incall" },
  { label: "Retrieve", kind: "dial", template: "{slot}", where: "phone" },
];

export const PRESETS: Preset[] = [
  {
    id: "freepbx",
    name: "FreePBX",
    forwarding: { on: "*72{number}", off: "*73" },
    buttons: [
      ...park("70"),
      { label: "Group pickup", kind: "pickup", template: "*8", where: "phone" },
      { label: "Pickup ext", kind: "pickup", template: "**{ext}", where: "phone" },
      { label: "DND on", kind: "dial", template: "*78", where: "phone" },
      { label: "DND off", kind: "dial", template: "*79", where: "phone" },
    ],
  },
  {
    id: "asterisk",
    name: "Asterisk defaults",
    forwarding: { on: "", off: "" },
    buttons: [...park("700"), { label: "Group pickup", kind: "pickup", template: "*8", where: "phone" }],
  },
  {
    id: "3cx",
    name: "3CX",
    forwarding: { on: "", off: "" },
    buttons: [
      { label: "Park", kind: "transfer", template: "*0", where: "incall" },
      { label: "Pickup ext", kind: "pickup", template: "*{ext}", where: "phone" },
    ],
  },
  {
    id: "generic",
    name: "Generic",
    forwarding: { on: "", off: "" },
    buttons: [
      { label: "Park", kind: "transfer", template: "{slot}", where: "incall" },
      { label: "Pickup", kind: "pickup", template: "{ext}", where: "phone" },
    ],
  },
];

export const presetById = (id: string) => PRESETS.find((p) => p.id === id);

/** Presets that carry forwarding codes, for the guide. */
export const forwardingPresets = () => PRESETS.filter((p) => p.forwarding.on);

/** The dial string for "turn on" / "turn off", or "" when the preset has no code or the number is missing. */
export function forwardingCode(preset: Preset, action: "on" | "off", number: string): string {
  const tpl = action === "on" ? preset.forwarding.on : preset.forwarding.off;
  if (!tpl) return "";
  if (placeholdersOf(tpl).includes("number") && !fillTemplate("{number}", { number })) return "";
  return fillTemplate(tpl, { number });
}
