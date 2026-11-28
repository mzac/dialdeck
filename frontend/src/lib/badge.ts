// App icon badge (#124): navigator.setAppBadge with missed calls + waiting voicemail. Feature-detected; no-op elsewhere.
type BadgeNav = Navigator & { setAppBadge?: (n?: number) => Promise<void>; clearAppBadge?: () => Promise<void> };

export const badgeSupported = () => "setAppBadge" in navigator;

let last = -1;
export function setBadge(n: number) {
  const nav = navigator as BadgeNav;
  if (!nav.setAppBadge || n === last) return;
  last = n;
  const p = n > 0 ? nav.setAppBadge(n) : nav.clearAppBadge?.();
  p?.catch(() => {});
}
