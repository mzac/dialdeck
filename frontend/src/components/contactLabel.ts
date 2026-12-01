import { t, type MessageKey } from "../lib/i18n";

const KEYS: Record<string, MessageKey> = {
  mobile: "contacts.label.mobile",
  work: "contacts.label.work",
  home: "contacts.label.home",
  other: "contacts.label.other",
  sip: "contacts.label.sip",
};

/** The display name of a number label (`mobile`, `work`...); unknown labels (imported from a CardDAV book) pass through. */
export const numberLabel = (label: string): string => (KEYS[label] ? t(KEYS[label]) : label);
