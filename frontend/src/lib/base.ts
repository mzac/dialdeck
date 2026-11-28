/** Sub-path hosting (BASE_PATH). The server injects `<base href="/dialdeck/">` into index.html, so every URL here is
 * derived from `document.baseURI` and nothing in the app hard-codes a leading "/". At "/" this is the identity. */

let override: string | null = null;

/** Tests (and nothing else) pin the base. */
export function setBaseForTests(url: string | null): void {
  override = url;
}

function baseUri(): string {
  if (override) return override;
  return typeof document !== "undefined" && document.baseURI ? document.baseURI : "http://localhost/";
}

/** "/api/x?y=1" or "api/x" -> a same-origin path under the base ("/dialdeck/api/x?y=1"). Absolute URLs pass through. */
export function apiUrl(path: string): string {
  if (/^[a-z][a-z0-9+.-]*:/i.test(path) || path.startsWith("//")) return path;
  const u = new URL(path.replace(/^\/+/, ""), baseUri());
  return u.pathname + u.search + u.hash;
}

/** Same, as an absolute http(s) URL (links to share, protocol handlers). */
export function absUrl(path: string): string {
  return new URL(path.replace(/^\/+/, ""), baseUri()).href;
}

/** ws(s) URL of a path under the base: wsUrl("ws-sip"). */
export function wsUrl(path: string): string {
  const u = new URL(path.replace(/^\/+/, ""), baseUri());
  u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
  return u.href;
}

/** The base path without trailing slash ("" at the root, "/dialdeck" otherwise). */
export function basePath(): string {
  return new URL(baseUri()).pathname.replace(/\/+$/, "");
}
