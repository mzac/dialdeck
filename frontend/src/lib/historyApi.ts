// Call-history API types and helpers (J3). Fetches go through `api`, which resolves paths with apiUrl().
import { api } from "../api";
import { apiUrl } from "./base";

export type HistoryCall = {
  id: number;
  profile_id: number | null;
  profile_label: string;
  direction: "in" | "out";
  remote_number: string;
  remote_name: string;
  started_at: number;
  answered_at: number | null;
  ended_at: number | null;
  seconds: number;
  disposition: string | null;
  note: string;
  rating: number | null;
  mos: number | null;
  quality: { mos?: number; rtt_ms?: number; jitter_ms?: number; loss_pct?: number } | null;
  tags: string[];
  follow_up: boolean;
  pinned: boolean;
};

export type HistoryPatch = Partial<Pick<HistoryCall, "note" | "rating" | "tags" | "follow_up" | "pinned">>;

export type StatsLine = { profile_id: number | null; label: string; calls: number[]; minutes: number[]; missed: number[] };
export type HistoryStats = {
  weeks: string[]; // Monday of each week (YYYY-MM-DD), oldest first
  lines: StatsLine[];
  totals: { calls: number[]; minutes: number[]; missed: number[] };
};

export const callsWithNumber = (number: string, limit = 200) =>
  api.get<HistoryCall[]>(`/api/history?number=${encodeURIComponent(number)}&limit=${limit}`);

export const patchCall = (id: number, patch: HistoryPatch) => api.patch<HistoryCall>(`/api/history/${id}`, patch);

export const fetchStats = (weeks = 8) => api.get<HistoryStats>(`/api/history/stats?weeks=${weeks}`);

/** Download URL for the CSV export (a normal link: the browser sends the session cookie). */
export const exportUrl = (from?: number, to?: number) => {
  const q = new URLSearchParams();
  if (from !== undefined) q.set("from", String(from));
  if (to !== undefined) q.set("to", String(to));
  const s = q.toString();
  return apiUrl(`/api/history/export.csv${s ? `?${s}` : ""}`);
};

export type HistoryPrefs = { retention_days: 0 | 30 | 90 | 180 | 365; digest: boolean };
export const getHistoryPrefs = () => api.get<HistoryPrefs>("/api/me/history-prefs");
export const putHistoryPrefs = (p: HistoryPrefs) => api.put<HistoryPrefs>("/api/me/history-prefs", p);
