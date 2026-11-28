import { t } from "./i18n";

const BADGES: Record<string, Parameters<typeof t>[0]> = {
  Household: "directory.badge.household",
  User: "directory.badge.user",
  "Address book": "directory.badge.book",
};
/** Display text for a source badge: the built-in ones are translated, CardDAV labels are the user's own text. */
export const badgeLabel = (b: string): string => (BADGES[b] ? t(BADGES[b]!) : b);
