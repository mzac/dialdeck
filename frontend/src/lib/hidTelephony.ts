/**
 * HID Telephony helpers for headsets (pure functions, no WebHID calls: see webhid.ts for the device side).
 *
 * WebHID hands us `device.collections`, a parsed view of the HID report descriptor. `buildLayout` flattens it to a list
 * of fields with bit offsets; `parseInput` turns an input report into hook / mute / flash events; `buildOutput` makes
 * the LED output reports (Off-Hook, Ring, Mute). Report data never includes the report ID byte (WebHID strips it).
 */

export const PAGE_TELEPHONY = 0x0b;
export const PAGE_LED = 0x08;
export const USAGE_HOOK = 0x20;
export const USAGE_FLASH = 0x21;
export const USAGE_PHONE_MUTE = 0x2f;
export const LED_MUTE = 0x09;
export const LED_OFF_HOOK = 0x17;
export const LED_RING = 0x18;

/** Subset of WebHID's HIDReportItem that we read. `usages` are full usages: (page << 16) | id. */
export type HidItem = {
  isConstant?: boolean;
  isRange?: boolean;
  usages?: number[];
  usageMinimum?: number;
  usageMaximum?: number;
  reportSize?: number;
  reportCount?: number;
};
export type HidReport = { reportId?: number; items?: HidItem[] };
export type HidCollection = {
  usagePage?: number;
  usage?: number;
  inputReports?: HidReport[];
  outputReports?: HidReport[];
  children?: HidCollection[];
};

export type Field = { page: number; usage: number; bit: number; size: number };
export type Layout = { inputs: Map<number, Field[]>; outputs: Map<number, Field[]> };

const split = (full: number) => ({ page: (full >>> 16) & 0xffff, usage: full & 0xffff });

function fieldsOf(items: HidItem[]): Field[] {
  const out: Field[] = [];
  let bit = 0;
  for (const it of items) {
    const size = it.reportSize ?? 0;
    const count = it.reportCount ?? 0;
    if (!it.isConstant) {
      let list = it.usages ?? [];
      if (it.isRange && it.usageMinimum !== undefined && it.usageMaximum !== undefined) {
        list = [];
        for (let u = it.usageMinimum; u <= it.usageMaximum && list.length < 256; u++) list.push(u);
      }
      for (let i = 0; i < count; i++) {
        const full = list.length ? list[Math.min(i, list.length - 1)] : 0;
        const { page, usage } = split(full);
        out.push({ page, usage, bit: bit + i * size, size });
      }
    }
    bit += size * count;
  }
  return out;
}

export function buildLayout(collections: HidCollection[]): Layout {
  const layout: Layout = { inputs: new Map(), outputs: new Map() };
  const walk = (c: HidCollection) => {
    for (const r of c.inputReports ?? []) layout.inputs.set(r.reportId ?? 0, [...(layout.inputs.get(r.reportId ?? 0) ?? []), ...fieldsOf(r.items ?? [])]);
    for (const r of c.outputReports ?? []) layout.outputs.set(r.reportId ?? 0, [...(layout.outputs.get(r.reportId ?? 0) ?? []), ...fieldsOf(r.items ?? [])]);
    (c.children ?? []).forEach(walk);
  };
  collections.forEach(walk);
  return layout;
}

/** True when the device has a Telephony-page collection (what `requestDevice` is filtered on). */
export const isTelephony = (collections: HidCollection[]) => collections.some((c) => c.usagePage === PAGE_TELEPHONY);

export function getBits(bytes: Uint8Array, bit: number, size: number): number {
  let v = 0;
  for (let i = 0; i < size; i++) {
    const b = bit + i;
    const byte = bytes[b >> 3];
    if (byte === undefined) return 0;
    v |= ((byte >> (b & 7)) & 1) << i;
  }
  return v >>> 0;
}

export function setBits(bytes: Uint8Array, bit: number, size: number, value: number) {
  for (let i = 0; i < size; i++) {
    const b = bit + i;
    if (b >> 3 >= bytes.length) return;
    if ((value >> i) & 1) bytes[b >> 3] |= 1 << (b & 7);
    else bytes[b >> 3] &= ~(1 << (b & 7));
  }
}

/** Vendor quirks. `muteMode`: "toggle" = each press of the mute button reports 1 (a press), "level" = the value is the muted state. */
export type Quirk = { name: string; muteMode: "toggle" | "level"; hookMode: "level" | "toggle" };
export const DEFAULT_QUIRK: Quirk = { name: "Generic", muteMode: "level", hookMode: "level" };
// Best-effort values following the vendors' HID usage tables; not verified on hardware.
export const QUIRKS: Record<number, Quirk> = {
  0x0b0e: { name: "Jabra", muteMode: "toggle", hookMode: "level" },
  0x047f: { name: "Poly", muteMode: "toggle", hookMode: "level" },
  0x06cb: { name: "Poly", muteMode: "toggle", hookMode: "level" },
  0x6993: { name: "Yealink", muteMode: "level", hookMode: "level" },
  0x1778: { name: "Yealink", muteMode: "level", hookMode: "level" },
};
export const quirkFor = (vendorId: number): Quirk => QUIRKS[vendorId] ?? DEFAULT_QUIRK;

export type HidState = { hook: boolean; mute: boolean };
export type HidEvent = { type: "hook"; offHook: boolean } | { type: "mute"; muted: boolean } | { type: "mutePress" } | { type: "flash" };

/** Parse one input report. `prev` is the last seen state (level controls only emit on change). Returns events and the new state. */
export function parseInput(layout: Layout, reportId: number, data: Uint8Array, prev: HidState, quirk: Quirk = DEFAULT_QUIRK): { events: HidEvent[]; state: HidState } {
  const events: HidEvent[] = [];
  const state = { ...prev };
  for (const f of layout.inputs.get(reportId) ?? []) {
    if (f.page !== PAGE_TELEPHONY) continue;
    const v = getBits(data, f.bit, f.size);
    if (f.usage === USAGE_HOOK) {
      const off = v !== 0;
      if (quirk.hookMode === "toggle") {
        if (off) {
          state.hook = !state.hook;
          events.push({ type: "hook", offHook: state.hook });
        }
      } else if (off !== state.hook) {
        state.hook = off;
        events.push({ type: "hook", offHook: off });
      }
    } else if (f.usage === USAGE_PHONE_MUTE) {
      if (quirk.muteMode === "toggle") {
        if (v !== 0) events.push({ type: "mutePress" });
      } else if ((v !== 0) !== state.mute) {
        state.mute = v !== 0;
        events.push({ type: "mute", muted: state.mute });
      }
    } else if (f.usage === USAGE_FLASH && v !== 0) {
      events.push({ type: "flash" });
    }
  }
  return { events, state };
}

export type Leds = { offHook: boolean; ring: boolean; mute: boolean };

/** Output reports (one per report ID that has LED fields) setting the LEDs the device actually has. */
export function buildOutput(layout: Layout, leds: Leds): { reportId: number; data: Uint8Array }[] {
  const out: { reportId: number; data: Uint8Array }[] = [];
  for (const [reportId, fields] of layout.outputs) {
    const mine = fields.filter((f) => f.page === PAGE_LED && [LED_MUTE, LED_OFF_HOOK, LED_RING].includes(f.usage));
    if (!mine.length) continue;
    const bits = fields.reduce((m, f) => Math.max(m, f.bit + f.size), 0);
    const data = new Uint8Array(Math.ceil(bits / 8));
    for (const f of mine) {
      const on = f.usage === LED_MUTE ? leds.mute : f.usage === LED_OFF_HOOK ? leds.offHook : leds.ring;
      setBits(data, f.bit, f.size, on ? 1 : 0);
    }
    out.push({ reportId, data });
  }
  return out;
}
