export default function Logo({ big = false }: { big?: boolean }) {
  return (
    <div className="flex items-center gap-2">
      <img src="/icon.svg" alt="" className={big ? "h-12 w-12" : "h-8 w-8"} />
      <span className={`font-semibold tracking-tight ${big ? "text-2xl" : "text-lg"}`}>DialDeck</span>
    </div>
  );
}
