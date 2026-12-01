import { type MessageKey, t } from "./i18n";
// Platform detection shared by the install coach, the iOS guidance and the "Why didn't it ring?" checklist.

export const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
export const isAndroid = () => /Android/i.test(navigator.userAgent);
export const isStandalone = () =>
  !!window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;

export type Platform = "ios" | "android" | "desktop";
export const platform = (): Platform => (isIOS() ? "ios" : isAndroid() ? "android" : "desktop");

/** Plain-language install steps for the current platform (null when already installed). */
export function installSteps(): string[] | null {
  if (isStandalone()) return null;
  const p = platform();
  const n = p === "ios" ? 4 : p === "android" ? 3 : 1;
  return Array.from({ length: n }, (_, i) => t(`shell.install.${p}.${i + 1}` as MessageKey));
}

/** A string list that is translated each time it is read (module-level constants cannot follow a language change). */
const live = (prefix: string, n: number): string[] =>
  new Proxy([] as string[], {
    get: (_, prop) => Reflect.get(Array.from({ length: n }, (__, i) => t(`${prefix}.${i + 1}` as MessageKey)), prop),
  });

/** What iOS does and does not allow a web app to do. Shown honestly, no promises. */
export const IOS_FACTS: string[] = live("shell.ios.fact", 5);

export const IOS_TIPS: string[] = live("shell.ios.tip", 6);
