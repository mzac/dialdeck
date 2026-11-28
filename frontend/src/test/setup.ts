// Vitest runs in plain node (no jsdom): give the few modules that touch `window` at import time a harmless stand-in.
const w = globalThis as unknown as { window?: unknown };
if (!w.window) w.window = { addEventListener() {}, removeEventListener() {}, setInterval, clearInterval, setTimeout, clearTimeout };
const g = globalThis as unknown as { location?: unknown };
if (!g.location) g.location = { href: "http://localhost/", origin: "http://localhost", protocol: "http:", host: "localhost", pathname: "/", search: "", hash: "" };
