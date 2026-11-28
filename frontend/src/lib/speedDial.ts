// Speed dial slots 2..9 (#28): a tiny store shared by the dialer (long-press a key) and Settings.
import { create } from "zustand";
import { api } from "../api";

export type Slot = { digit: number; label: string; number: string };
export const SLOT_DIGITS = [2, 3, 4, 5, 6, 7, 8, 9] as const;

type State = {
  slots: Record<number, Slot>;
  loaded: boolean;
  load: (force?: boolean) => Promise<void>;
  save: (digit: number, label: string, number: string) => Promise<void>;
  clear: (digit: number) => Promise<void>;
};

let inflight: Promise<void> | null = null;

export const useSpeedDial = create<State>((set, get) => ({
  slots: {},
  loaded: false,
  load: async (force = false) => {
    if (get().loaded && !force) return;
    inflight ??= api
      .get<Slot[]>("/api/speed-dials")
      .then((rows) => set({ slots: Object.fromEntries(rows.map((r) => [r.digit, r])), loaded: true }))
      .finally(() => {
        inflight = null;
      });
    await inflight;
  },
  save: async (digit, label, number) => {
    const row = await api.put<Slot>(`/api/speed-dials/${digit}`, { label, number });
    set((s) => ({ slots: { ...s.slots, [digit]: row } }));
  },
  clear: async (digit) => {
    await api.del(`/api/speed-dials/${digit}`);
    set((s) => {
      const { [digit]: _gone, ...rest } = s.slots;
      return { slots: rest };
    });
  },
}));
