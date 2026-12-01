import { describe, expect, it } from "vitest";

// Same rules as scripts/check-i18n.mjs: non-English catalogs may be incomplete (missing keys fall back to en), but may
// not define keys that en lacks, and every message must use the same placeholders as its English source.
const files = import.meta.glob<Record<string, string>>("../i18n/*/*.json", { eager: true, import: "default" });
const byLang: Record<string, Record<string, string>> = {};
const enFiles = new Set<string>();
for (const [path, dict] of Object.entries(files)) {
  const [, , lang, file] = path.split("/");
  (byLang[lang!] ??= {});
  Object.assign(byLang[lang!]!, dict);
  if (lang === "en") enFiles.add(file!);
}
const en = byLang.en!;
const ph = (s: string) => {
  // A placeholder is {name} or {name, …}. A "{" right after a plural/select selector (one, other, =0, …) opens branch
  // text, not a placeholder, so "{Imported # contact.}" or a one-word "{contact}" branch is not counted.
  const out: string[] = [];
  for (const m of s.matchAll(/\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*([,}])/g)) {
    if (/(?:^|[\s{}])(?:zero|one|two|few|many|other|=\d+)\s*$/.test(s.slice(0, m.index))) continue;
    out.push(m[1]);
  }
  return out.sort().join(",");
};

describe("i18n catalogs", () => {
  it("has a catalog for every supported language, with the same file names as en", () => {
    for (const lang of ["fr", "es", "de", "pt-BR", "ar"]) {
      const have = new Set(Object.keys(files).filter((p) => p.split("/")[2] === lang).map((p) => p.split("/")[3]));
      expect([...enFiles].filter((f) => !have.has(f))).toEqual([]);
    }
  });
  for (const lang of Object.keys(byLang).filter((l) => l !== "en")) {
    it(`${lang}: no keys that en lacks`, () => {
      expect(Object.keys(byLang[lang]!).filter((k) => !(k in en))).toEqual([]);
    });
    it(`${lang}: placeholders match en`, () => {
      const bad = Object.entries(byLang[lang]!).filter(([k, v]) => k in en && ph(v) !== ph(en[k]!)).map(([k]) => k);
      expect(bad).toEqual([]);
    });
  }
});
