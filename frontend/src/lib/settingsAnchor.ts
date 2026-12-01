// "Open Settings at this section": the Account page's 2FA / Devices links. SettingsPage calls `consumeSettingsAnchor()`
// once it is mounted and scrolls to (and focuses) the element with that id.
import { useApp } from "../store";

export const SETTINGS_TWOFA = "settings-twofa";
export const SETTINGS_DEVICES = "settings-devices";

let pending: string | null = null;

export function openSettingsAt(id: string) {
  pending = id;
  useApp.getState().openSub("account"); // the Account and security group holds both sections
}

/** The section id to jump to (once), or null. */
export function consumeSettingsAnchor(): string | null {
  const id = pending;
  pending = null;
  return id;
}
