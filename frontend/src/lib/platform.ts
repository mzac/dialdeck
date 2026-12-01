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
  if (isIOS()) return ["Open DialDeck in Safari.", "Tap the Share button.", "Choose Add to Home Screen, then Add.", "Open DialDeck from the new icon and turn notifications on there."];
  if (isAndroid()) return ["Open the browser menu.", "Choose Install app (or Add to Home screen).", "Open DialDeck from the new icon."];
  return ["Use the install icon in the address bar (Chrome, Edge) to run DialDeck in its own window."];
}

/** What iOS does and does not allow a web app to do. Shown honestly, no promises. */
export const IOS_FACTS: string[] = [
  "There is no CallKit for web apps: an incoming call cannot use the full-screen phone screen or the system ringer.",
  "Notifications only work once DialDeck is added to the Home Screen (iOS 16.4 or newer). In Safari tabs they are not available.",
  "A notification is a banner, not a ringtone. It may be delayed, and Silent mode or a Focus can hide it.",
  "iOS suspends web apps in the background. For calls to ring with sound, keep DialDeck open on screen.",
  "The microphone is only available while DialDeck is open and in front.",
];

export const IOS_TIPS: string[] = [
  "Add DialDeck to the Home Screen and allow notifications when asked.",
  "In Settings > Notifications > DialDeck, turn on Time Sensitive Notifications and Banners, and keep Sounds on.",
  "In Focus modes, add DialDeck to Allowed Apps (or turn the Focus off when you expect calls).",
  "Turn off Low Power Mode when you expect calls: it delays background work.",
  "Keep the ring/silent switch on ring. Keep DialDeck open and the screen on for the most reliable ringing.",
  "For important calls, also forward your number to a mobile phone as a backup.",
];
