import type { ElementType, ReactNode } from "react";

/**
 * Keeps phone numbers, SIP URIs, the keypad and other left-to-right islands unmirrored inside an RTL page.
 * `dir="ltr"` plus `unicode-bidi: isolate` so surrounding RTL text cannot reorder them.
 */
export default function Ltr({ as: Tag = "span", className = "", children }: { as?: ElementType; className?: string; children: ReactNode }) {
  return (
    <Tag dir="ltr" style={{ unicodeBidi: "isolate" }} className={className || undefined}>
      {children}
    </Tag>
  );
}
