/** "Copy diagnostics" for a ticket: browser, app version, registration state, recent errors. Never secrets: no
 * passwords, tokens, cookies, call numbers or contact names, only states and the phone engine's own event log. */
import { api } from "../../api";
import { phone, usePhone } from "../../phone/engine";
import { useApp } from "../../store";
import { recentErrors, scrub } from "./errors";

declare const __APP_VERSION__: string;

export async function buildDiagnostics(none: string, nothing: string): Promise<string> {
  const built = typeof __APP_VERSION__ === "string" ? __APP_VERSION__ : "dev";
  const server = await api.get<{ version: string; commit: string | null }>("/api/about/build").catch(() => null);
  const { reg, regError, log } = usePhone.getState();
  const { status, activeProfileId, user } = useApp.getState();
  const up = status?.profiles.find((p) => p.id === activeProfileId);
  const errors = recentErrors(log);
  return [
    "DialDeck diagnostics",
    `Time: ${new Date().toISOString()}`,
    `App version (this tab): ${built}`,
    `Server version: ${server?.version ?? none}${server?.commit ? ` (${server.commit.slice(0, 12)})` : ""}`,
    `Role: ${user?.role ?? none}`,
    `Browser: ${navigator.userAgent}`,
    `Secure context: ${window.isSecureContext ? "yes" : "NO"}`,
    `Standalone (Home Screen): ${window.matchMedia?.("(display-mode: standalone)").matches ? "yes" : "no"}`,
    `Notifications: ${typeof Notification === "undefined" ? "unsupported" : Notification.permission}`,
    `Browser leg: ${reg}${regError ? ` (${scrub(regError)})` : ""}`,
    `WebSocket: ${phone.uaConnected ? "open" : "closed"}`,
    `Phone server: ${status?.asterisk ?? none}`,
    `Line to PBX: ${up ? `${up.upstream}, ${up.browsers} device(s)` : none}`,
    "",
    "Recent errors:",
    ...(errors.length ? errors : [nothing]),
  ].join("\n");
}
