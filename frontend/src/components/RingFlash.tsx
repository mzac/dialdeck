import { usePhone } from "../phone/engine";
import { effectiveMode, ringOverrideFor, type RingCall, useRingStyle } from "../lib/ringStyle";

/**
 * Full-screen flash for the "Flash the screen" ring mode (#181). A slow pulse (about 1.3 s per cycle, well under the
 * three-flashes-a-second limit), and a steady soft tint instead when the user prefers reduced motion.
 */
export default function RingFlash() {
  const call = usePhone((s) => s.call);
  const style = useRingStyle();
  if (!call || call.state !== "incoming" || call.silenced) return null;
  if (ringOverrideFor(call as unknown as RingCall).silent || effectiveMode(style) !== "flash") return null;
  return (
    <div
      aria-hidden="true"
      data-testid="ring-flash"
      className="pointer-events-none fixed inset-0 z-[60] bg-white/60 motion-safe:animate-pulse motion-reduce:bg-white/25"
    />
  );
}
