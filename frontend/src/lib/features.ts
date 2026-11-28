// Feature-code buttons (J2): the button store (own rows, loaded once) and what pressing one does.
// Nothing here talks to Asterisk: dial/pickup place a call like any number, dtmf sends tones, transfer sends a blind REFER.
import { create } from "zustand";
import { api } from "../api";
import { phone } from "../phone/engine";
import { type FeatureButton, type FeatureDraft, type Placeholder, fillTemplate, normalizeTemplate } from "./featurePresets";
import { haptic } from "./haptics";
import { t } from "./i18n";
import { toast } from "./toast";
import { useApp } from "../store";

type Body = FeatureDraft & { position?: number };
type Store = {
  buttons: FeatureButton[];
  loaded: boolean;
  load: (force?: boolean) => Promise<void>;
  add: (b: Body) => Promise<void>;
  edit: (id: number, b: Body) => Promise<void>;
  remove: (id: number) => Promise<void>;
  reset: () => void;
};

let inflight: Promise<void> | null = null;

const payload = (b: Body) => ({
  label: b.label.trim(),
  kind: b.kind,
  template: normalizeTemplate(b.template),
  where: b.where,
  profile_id: b.profile_id ?? null,
  contact_id: b.contact_id ?? null,
  ...(b.position !== undefined ? { position: b.position } : {}),
});

export const useFeatures = create<Store>((set, get) => {
  const reload = () => get().load(true);
  return {
    buttons: [],
    loaded: false,
    load: async (force = false) => {
      if (get().loaded && !force) return;
      inflight ??= api
        .get<FeatureButton[]>("/api/features")
        .then((buttons) => set({ buttons, loaded: true }))
        .finally(() => {
          inflight = null;
        });
      await inflight;
    },
    add: async (b) => {
      await api.post("/api/features", payload(b));
      await reload();
    },
    edit: async (id, b) => {
      await api.put(`/api/features/${id}`, payload(b));
      await reload();
    },
    remove: async (id) => {
      await api.del(`/api/features/${id}`);
      await reload();
    },
    reset: () => set({ buttons: [], loaded: false }),
  };
});

// Literal keys (not built from template strings) so `npm run i18n:check` can see them.
export const PLACEHOLDER_KEY = { number: "features.ph.number", ext: "features.ph.ext", slot: "features.ph.slot" } as const;
export const KIND_KEY = {
  dial: "features.kind.dial",
  dtmf: "features.kind.dtmf",
  transfer: "features.kind.transfer",
  pickup: "features.kind.pickup",
} as const;
export const WHERE_KEY = { phone: "features.where.phone", incall: "features.where.incall", both: "features.where.both" } as const;

export type PressCtx = { profileId: number | null; callId?: string };

/** Tones only: `,` `;` and `+` are dial-string syntax, not DTMF. */
const toneDigits = (code: string) => code.replace(/[^0-9*#]/g, "");

/** Do what the button says with its placeholders already filled in. Returns false when nothing could be done. */
export async function runFeature(b: FeatureButton, values: Partial<Record<Placeholder, string>>, ctx: PressCtx): Promise<boolean> {
  const code = fillTemplate(b.template, values);
  if (!code) return false;
  haptic("tap");
  try {
    switch (b.kind) {
      case "dial":
      case "pickup":
        if (ctx.profileId === null) return false;
        await phone.dial(code, b.profile_id ?? ctx.profileId);
        return true;
      case "dtmf": {
        const tones = toneDigits(code);
        if (!tones) return false;
        phone.sendDtmf(tones, ctx.callId ? { id: ctx.callId } : {});
        toast(t("features.sent", { code: tones }));
        return true;
      }
      case "transfer":
        await phone.transfer(code);
        toast(t("features.listenForSlot"), { tone: "info" });
        return true;
    }
  } catch (e) {
    toast((e as Error).message || t("features.failed"), { tone: "error" });
    return false;
  }
}

// Feature buttons are per user: forget them on logout / user switch. (Subscribing here rather than calling reset()
// from the store avoids a store <-> toast import cycle.)
useApp.subscribe((s, prev) => {
  if (s.user?.id !== prev.user?.id) useFeatures.getState().reset();
});
