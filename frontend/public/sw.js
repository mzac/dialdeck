// DialDeck service worker: shows incoming-call notifications, including when the app is closed.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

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
        tag: "dialdeck-call",
        renotify: true,
        requireInteraction: true,
        icon: "/icon-192.png",
        badge: "/icon-192.png",
        vibrate: [400, 200, 400, 200, 400],
        data: { url: `/?call=${d.profile}` },
      }),
    );
  } else {
    e.waitUntil(self.registration.showNotification("DialDeck", { body: "Notifications are working on this device.", icon: "/icon-192.png", tag: "dialdeck-test" }));
  }
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/";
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
