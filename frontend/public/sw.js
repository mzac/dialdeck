// DialDeck service worker: call notifications (also when the app is closed) and an offline app shell.
const CACHE = "dialdeck-shell-v1";
// Everything is relative to the SW's scope, so the app works at "/" and under a BASE_PATH sub-path alike.
const SCOPE = self.registration.scope; // absolute URL, always ends with "/"
const ROOT = new URL(SCOPE).pathname; // "/" or "/dialdeck/"
const rel = (p) => new URL(p, SCOPE).href;
const TAG = "dialdeck-call";
const OFFLINE_HTML = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DialDeck</title>
<style>body{font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;padding:24px;text-align:center;background:#0f1115;color:#e6e8ee}p{max-width:22rem;line-height:1.5}</style></head>
<body><p><b>You're offline.</b><br>Calls will ring again when you're back online.</p></body></html>`;

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches
      .open(CACHE)
      .then((c) => c.add(ROOT))
      .catch(() => {}),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (e) =>
  e.waitUntil(
    (async () => {
      for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k);
      await pruneAssets();
      await self.clients.claim();
    })(),
  ),
);

// Drop cached /assets/ files that the current index.html no longer references (old hashed bundles pile up otherwise).
async function pruneAssets(html) {
  try {
    const cache = await caches.open(CACHE);
    if (html === undefined) html = await (await cache.match(ROOT))?.text();
    if (!html) return;
    for (const req of await cache.keys()) {
      const p = new URL(req.url).pathname;
      // index.html references bundles relatively ("./assets/x.js"), so compare the scope-relative path
      if (p.startsWith(ROOT + "assets/") && !html.includes(p.slice(ROOT.length))) await cache.delete(req);
    }
  } catch {
    /* best effort */
  }
}

// ---- offline shell ----------------------------------------------------------------------------------------------
// Never touched: /api/* and /ws-sip (and anything cross-origin or non-GET).
self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith(ROOT + "api/") || url.pathname.startsWith(ROOT + "ws-sip")) return;

  if (req.mode === "navigate") {
    e.respondWith(
      (async () => {
        try {
          const res = await fetch(req);
          if (res.ok && (res.headers.get("content-type") || "").includes("text/html")) {
            const copy = res.clone();
            e.waitUntil(
              (async () => {
                await (await caches.open(CACHE)).put(ROOT, copy.clone());
                await pruneAssets(await copy.text());
              })(),
            );
          }
          return res;
        } catch {
          return (await caches.match(ROOT)) || new Response(OFFLINE_HTML, { headers: { "Content-Type": "text/html; charset=utf-8" } });
        }
      })(),
    );
  } else if (url.pathname.startsWith(ROOT + "assets/")) {
    // stale-while-revalidate: serve the cached copy at once, refresh it in the background
    e.respondWith(
      (async () => {
        const cache = await caches.open(CACHE);
        const cached = await cache.match(req);
        const refresh = fetch(req)
          .then((res) => {
            if (res.ok) cache.put(req, res.clone());
            return res;
          })
          .catch(() => undefined);
        if (cached) {
          e.waitUntil(refresh);
          return cached;
        }
        return (await refresh) || Response.error();
      })(),
    );
  }
});

// ---- push -------------------------------------------------------------------------------------------------------
async function closeCallNotifications() {
  for (const n of await self.registration.getNotifications({ tag: TAG })) n.close();
}

// Every user-visible string comes from the server in the recipient's language (backend/i18n.py: `d.title`, `d.body`
// and the `d.s` table). The English literals below are only the fallback for a push from an older server.
// Show a notification in the recipient's language (lang from the server, text direction from the text itself).
const notify = (d, title, o) => self.registration.showNotification(title, { ...(d.lang ? { lang: d.lang } : {}), dir: "auto", ...o });
const S = (d, k, en) => (d.s && d.s[k]) || en;
const fill = (s, v) => s.split("{who}").join(v); // split/join: the caller name is not a replace() pattern ($&, $')

self.addEventListener("push", (e) => {
  let d = {};
  try {
    d = e.data ? e.data.json() : {};
  } catch {
    /* ignore */
  }
  if (d.type === "call") {
    const who = d.name || d.caller || S(d, "call.unknown", "Unknown caller");
    e.waitUntil(
      notify(d, who, {
        body: `${S(d, "call.incoming", "Incoming call")}${d.name && d.caller ? ` · ${d.caller}` : ""} · ${d.label || "DialDeck"}. ${S(d, "call.tap", "Tap to answer")}`,
        tag: TAG,
        renotify: true,
        requireInteraction: true,
        icon: rel("icon-192.png"),
        badge: rel("icon-192.png"),
        vibrate: [400, 200, 400, 200, 400],
        actions: [
          { action: "answer", title: S(d, "call.answer", "Answer") },
          { action: "decline", title: S(d, "call.decline", "Decline") },
        ],
        data: { url: rel(`?call=${d.profile}`), profile: d.profile, uid: d.uid || "", caller: d.caller || "" },
      }),
    );
  } else if (d.type === "note") {
    e.waitUntil(
      notify(d, d.title || S(d, "note.fallback", "New note"), {
        body: d.body || "",
        tag: "dialdeck-note",
        icon: rel("icon-192.png"),
        badge: rel("icon-192.png"),
        data: { url: rel("?messages=1") }, // the click opens the Messages inbox
      }),
    );
  } else if (d.type === "missed") {
    const who = d.name || d.caller || S(d, "call.unknown", "Unknown caller");
    // E2: app icon badge (a dot: the SW doesn't know the count; the app sets the exact number when it opens)
    if (self.navigator.setAppBadge) e.waitUntil(self.navigator.setAppBadge().catch(() => {}));
    // Same tag: replaces the ringing notification. Not sticky, no vibration loop.
    e.waitUntil(
      notify(d, d.title || d.summary || fill(S(d, "missed.from", "Missed call from {who}"), who), {
        body: d.label ? `${d.label}${d.name && d.caller ? ` · ${d.caller}` : ""}` : d.caller || "",
        tag: TAG,
        renotify: false,
        requireInteraction: false,
        icon: rel("icon-192.png"),
        badge: rel("icon-192.png"),
        data: { url: SCOPE },
      }),
    );
  } else if (d.type === "signin") {
    // E1: another device signed in to this account. Own tag so it never replaces a ringing call.
    e.waitUntil(
      notify(d, d.title || "New sign-in", {
        body: d.body || S(d, "signin.generic", "A new device signed in to your DialDeck account."),
        tag: "dialdeck-signin",
        renotify: true,
        requireInteraction: false,
        icon: rel("icon-192.png"),
        badge: rel("icon-192.png"),
        data: { url: rel("#settings") },
      }),
    );
  } else if (d.type === "reminder") {
    // I2 "Remind me": call this number back. Own tag so it never replaces a ringing call; the click opens ?dial=<n>.
    e.waitUntil(
      notify(d, d.title || S(d, "reminder.fallback", "Call back"), {
        body: d.body || "",
        tag: "dialdeck-reminder",
        renotify: true,
        requireInteraction: false,
        icon: rel("icon-192.png"),
        badge: rel("icon-192.png"),
        data: { url: rel(d.url || "") },
      }),
    );
  } else if (d.type === "call-ended") {
    // Answered elsewhere / declined: replace the sticky ringing notification (same tag) with a short, quiet one.
    // Browsers expect every push to show something, so this is not a silent push; it clears itself.
    e.waitUntil(
      (async () => {
        await notify(d, S(d, "call.answeredElsewhere", "Answered on another device"), {
          tag: TAG,
          silent: true,
          requireInteraction: false,
          icon: rel("icon-192.png"),
          badge: rel("icon-192.png"),
        });
        await new Promise((r) => setTimeout(r, 4000));
        await closeCallNotifications();
      })(),
    );
  } else {
    e.waitUntil(notify(d, S(d, "test.title", "DialDeck"), { body: S(d, "test.body", "Notifications are working on this device."), icon: rel("icon-192.png"), tag: "dialdeck-test" }));
  }
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const data = e.notification.data || {};
  if (e.action === "decline") {
    // Tell the server to hang up the caller that is waiting for this phone. The session cookie rides along.
    e.waitUntil(
      fetch(rel("api/push/decline"), {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile: data.profile, uid: data.uid || "" }),
      }).catch(() => {}),
    );
    return;
  }
  const answer = e.action === "answer";
  // Defense in depth: only ever open or steer pages inside our own scope (the payload is server-built, but be sure).
  const url = typeof data.url === "string" && data.url.startsWith(SCOPE) ? data.url : SCOPE;
  e.waitUntil(
    (async () => {
      const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const wins = all.filter((w) => w.url.startsWith(SCOPE)); // never steer another app on this origin
      // Prefer the tab that owns the phone (it holds the "dialdeck-phone" Web Lock), else any window.
      let target = null;
      try {
        const held = ((await self.navigator.locks.query()).held || []).find((l) => l.name === "dialdeck-phone");
        if (held) target = wins.find((w) => w.id === held.clientId) || null;
      } catch {
        /* no Web Locks in workers: fall back to the first window */
      }
      target = target || wins[0] || null;
      // `caller` limits Answer to the call that was notified (not any call that rings in the next seconds).
      const msg = { type: "open", url, answer, caller: String(data.caller || ""), ts: Date.now() };
      if (target) {
        target.postMessage(msg);
        if ("focus" in target) return target.focus();
        return;
      }
      // No window: open one and hand it the intent once it says it is ready (answering is never read from the URL).
      pending = msg;
      return self.clients.openWindow(url);
    })(),
  );
});

let pending = null;
self.addEventListener("message", (e) => {
  if (e.data?.type === "ready" && pending && Date.now() - pending.ts < 10000) {
    e.source?.postMessage(pending);
    pending = null;
  }
});
