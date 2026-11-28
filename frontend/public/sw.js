// DialDeck service worker: call notifications (also when the app is closed) and an offline app shell.
const CACHE = "dialdeck-shell-v1";
const TAG = "dialdeck-call";
const OFFLINE_HTML = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DialDeck</title>
<style>body{font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;padding:24px;text-align:center;background:#0f1115;color:#e6e8ee}p{max-width:22rem;line-height:1.5}</style></head>
<body><p><b>You're offline.</b><br>Calls will ring again when you're back online.</p></body></html>`;

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches
      .open(CACHE)
      .then((c) => c.add("/"))
      .catch(() => {}),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (e) =>
  e.waitUntil(
    (async () => {
      for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k);
      await self.clients.claim();
    })(),
  ),
);

// ---- offline shell ----------------------------------------------------------------------------------------------
// Never touched: /api/* and /ws-sip (and anything cross-origin or non-GET).
self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws-sip")) return;

  if (req.mode === "navigate") {
    e.respondWith(
      (async () => {
        try {
          const res = await fetch(req);
          if (res.ok && (res.headers.get("content-type") || "").includes("text/html")) {
            const copy = res.clone();
            e.waitUntil(caches.open(CACHE).then((c) => c.put("/", copy)));
          }
          return res;
        } catch {
          return (await caches.match("/")) || new Response(OFFLINE_HTML, { headers: { "Content-Type": "text/html; charset=utf-8" } });
        }
      })(),
    );
  } else if (url.pathname.startsWith("/assets/")) {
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

self.addEventListener("push", (e) => {
  let d = {};
  try {
    d = e.data ? e.data.json() : {};
  } catch {
    /* ignore */
  }
  if (d.type === "call") {
    const who = d.name || d.caller || "Unknown caller";
    e.waitUntil(
      self.registration.showNotification(who, {
        body: `Incoming call${d.name && d.caller ? ` · ${d.caller}` : ""} · ${d.label || "DialDeck"}. Tap to answer`,
        tag: TAG,
        renotify: true,
        requireInteraction: true,
        icon: "/icon-192.png",
        badge: "/icon-192.png",
        vibrate: [400, 200, 400, 200, 400],
        actions: [
          { action: "answer", title: "Answer" },
          { action: "decline", title: "Decline" },
        ],
        data: { url: `/?call=${d.profile}`, answerUrl: `/?call=${d.profile}&answer=1`, profile: d.profile },
      }),
    );
  } else if (d.type === "missed") {
    const who = d.name || d.caller || "Unknown caller";
    // Same tag: replaces the ringing notification. Not sticky, no vibration loop.
    e.waitUntil(
      self.registration.showNotification(`Missed call from ${who}`, {
        body: d.label ? `${d.label}${d.name && d.caller ? ` · ${d.caller}` : ""}` : d.caller || "",
        tag: TAG,
        renotify: false,
        requireInteraction: false,
        icon: "/icon-192.png",
        badge: "/icon-192.png",
        data: { url: "/" },
      }),
    );
  } else if (d.type === "call-ended") {
    // Answered elsewhere / declined: close the ringing notification. Browsers want every push to show something,
    // so flash a silent notification with the same tag first and close it straight away.
    e.waitUntil(
      (async () => {
        await self.registration.showNotification("DialDeck", { tag: TAG, silent: true, icon: "/icon-192.png" });
        await closeCallNotifications();
      })(),
    );
  } else {
    e.waitUntil(self.registration.showNotification("DialDeck", { body: "Notifications are working on this device.", icon: "/icon-192.png", tag: "dialdeck-test" }));
  }
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const data = e.notification.data || {};
  if (e.action === "decline") {
    // Tell the server to hang up the caller that is waiting for this phone. The session cookie rides along.
    e.waitUntil(
      fetch("/api/push/decline", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile: data.profile }),
      }).catch(() => {}),
    );
    return;
  }
  const url = (e.action === "answer" ? data.answerUrl : data.url) || data.url || "/";
  e.waitUntil(
    (async () => {
      const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const w of wins) {
        w.postMessage({ type: "open", url });
        if ("focus" in w) return w.focus();
      }
      return self.clients.openWindow(url);
    })(),
  );
});
