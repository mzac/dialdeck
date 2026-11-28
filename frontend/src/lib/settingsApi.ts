import { type Page, useApp } from "../store";

/** Admin Settings API (own fetch: the PUT error body carries per-field errors that api.ts would flatten). */

export type SettingItem = {
  key: string;
  label: string;
  help: string;
  group: string;
  type: "bool" | "int" | "str" | "secret" | "enum";
  options: string[];
  min: number | null;
  max: number | null;
  placeholder: string;
  value: string | number | boolean | null; // null for secrets
  secret_set: boolean | null;
  default: string | number | boolean | null;
  source: "env" | "db" | "default";
  locked: boolean;
  env_locked: boolean;
  env_var: string;
  apply: "live" | "rtp_reload" | "asterisk_restart";
  sensitive: boolean;
};

export type EnvOnly = { env_var: string; help: string; secret: boolean; set: boolean; value: string | null };

export type SettingsBody = {
  locked_all: boolean;
  groups: { id: string; label: string }[];
  items: SettingItem[];
  env_only: EnvOnly[];
  pending: "none" | "rtp_reload" | "asterisk_restart";
  active_calls: number;
  applied?: string[];
  result?: string;
};

export type SettingValue = string | number | boolean | null;

export class SettingsError extends Error {
  constructor(
    public status: number,
    message: string,
    public errors: Record<string, string> = {},
  ) {
    super(message);
  }
}

async function call<T>(method: string, body?: unknown, sub = ""): Promise<T> {
  const path = method === "POST" ? `/api/admin/settings${sub || "/asterisk"}` : "/api/admin/settings";
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : res.statusText;
    throw new SettingsError(res.status, detail, data.errors ?? {});
  }
  return data as T;
}

export const settingsApi = {
  get: () => call<SettingsBody>("GET"),
  save: (values: Record<string, SettingValue>, password?: string, totp?: string) =>
    call<SettingsBody>("PUT", { values, password: password || undefined, totp: totp || undefined }),
  apply: (mode: "now" | "when_idle") => call<SettingsBody>("POST", { mode }),
  cancelRestart: () => call<SettingsBody>("POST", undefined, "/asterisk/cancel"),
};

/** Where a setup check's fix is a setting: check id → settings group (used by the Status page links). */
export const CHECK_SETTING: Record<string, string> = {
  external_ip: "network",
  rtp_range: "media",
  ice: "ice",
  https: "signin",
  proxy_auth: "proxy",
  oidc: "oidc",
  vapid: "push",
};

/** Jump to the Admin Settings page, optionally scrolled to one group. */
export function openSettings(group?: string) {
  try {
    if (group) sessionStorage.setItem("dialdeck.settingsGroup", group);
  } catch {
    /* private mode */
  }
  // "settings" must be in the Page union / PAGES list in store.ts (integration hook)
  useApp.getState().setPage("adminsettings" as Page);
}
