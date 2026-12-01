import { type MessageKey, t } from "./i18n";
// Platform detection shared by the install coach, the iOS guidance and the "Why didn't it ring?" checklist.

export const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
export const isAndroid = () => /Android/i.test(navigator.userAgent);
export const isStandalone = () =>
  !!window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;

/** "Keep me signed in" starts ticked where a short session silently stops incoming calls and push: phones and the
 * installed app. Desktop browsers start unticked (shared computers). The person can always change it. */
export const rememberDefault = () => isStandalone() || isIOS() || isAndroid();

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
export const live = (prefix: string, n: number): string[] => {
  const list = () => Array.from({ length: n }, (_, i) => t(`${prefix}.${i + 1}` as MessageKey));
  // Every trap forwards to a fresh list: `map`/`filter` check `has` for each index, spread reads `length` and the iterator.
  return new Proxy([] as string[], {
    get: (_, prop) => Reflect.get(list(), prop),
    has: (_, prop) => Reflect.has(list(), prop),
    ownKeys: () => Reflect.ownKeys(list()),
    getOwnPropertyDescriptor: (_, prop) => {
      const d = Reflect.getOwnPropertyDescriptor(list(), prop);
      // `length` is non-configurable on the target, so it must stay that way here; indices are reported configurable.
      return d && { ...d, configurable: prop !== "length" };
    },
  });
};

/** What iOS does and does not allow a web app to do. Shown honestly, no promises. */
export const IOS_FACTS: string[] = live("shell.ios.fact", 5);

export const IOS_TIPS: string[] = live("shell.ios.tip", 6);
