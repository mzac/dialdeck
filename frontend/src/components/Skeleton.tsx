import { useT } from "../lib/i18n";

/** Grey placeholder bar. Pulses (not under reduced motion, see index.css). */
export function Skeleton({ className = "" }: { className?: string }) {
  return <span aria-hidden="true" className={`block animate-pulse rounded bg-surface-2 ${className}`} />;
}

/** Placeholder list rows (avatar + two lines) shown while a list loads. */
export function SkeletonList({ rows = 6, label }: { rows?: number; label?: string }) {
  const t = useT();
  return (
    <div role="status" aria-busy="true" aria-label={label ?? t("motion.loading")} className="card divide-y divide-border overflow-hidden">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-3 px-3 py-3">
          <Skeleton className="h-10 w-10 shrink-0 rounded-full" />
          <span className="min-w-0 flex-1 space-y-2">
            <Skeleton className="h-3.5 w-2/5" />
            <Skeleton className="h-3 w-3/5" />
          </span>
        </div>
      ))}
    </div>
  );
}
