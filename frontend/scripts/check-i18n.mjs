#!/usr/bin/env node
// Extraction check: message keys used in src/ vs keys defined in src/i18n/en/*.json (no dependencies).
//   node scripts/check-i18n.mjs          -> exit 1 on undefined keys or placeholder mismatches; unused keys are warnings
//   node scripts/check-i18n.mjs --strict -> unused keys fail too
// A "used key" is the first argument of t(...)/tRich(...), or any string literal that starts with a known namespace
// (`nav.`, `call.`...) and is a dotted identifier, so keys kept in tables (`label: "nav.phone"`) are found too.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const strict = process.argv.includes("--strict");

const walk = (dir) =>
  readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });

const load = (lang) => {
  const dir = join(root, "i18n", lang);
  return Object.assign({}, ...readdirSync(dir).filter((f) => f.endsWith(".json")).map((f) => JSON.parse(readFileSync(join(dir, f), "utf8"))));
};

const en = load("en");
const defined = new Set(Object.keys(en));
const namespaces = new Set([...defined].map((k) => k.split(".")[0]));

const used = new Map(); // key -> first file
const KEY = /^[a-z][A-Za-z0-9]*(\.[A-Za-z0-9_]+)+$/;
for (const file of walk(root).filter((f) => /\.(tsx?|jsx?)$/.test(f) && !f.endsWith(".test.ts") && !f.includes("/i18n/"))) {
  const src = readFileSync(file, "utf8");
  const rel = file.slice(root.length + 1);
  for (const m of src.matchAll(/\bt(?:Rich)?\(\s*["'`]([^"'`]+)["'`]/g)) if (!used.has(m[1])) used.set(m[1], rel);
  for (const m of src.matchAll(/["'`]([a-z][A-Za-z0-9]*(?:\.[A-Za-z0-9_]+)+)["'`]/g)) {
    if (KEY.test(m[1]) && namespaces.has(m[1].split(".")[0]) && !used.has(m[1])) used.set(m[1], rel);
  }
}

// Keys kept in JSON data files (whatsnew.json: "shell.whatsnew.v1_1_0.1"): used, and checked like the ones in code.
for (const m of readFileSync(join(root, "whatsnew.json"), "utf8").matchAll(/"([a-z][A-Za-z0-9]*(?:\.[A-Za-z0-9_]+)+)"/g)) {
  if (KEY.test(m[1]) && namespaces.has(m[1].split(".")[0]) && !used.has(m[1])) used.set(m[1], "whatsnew.json");
}

// Keys built at run time (t(`err.sip.${code}.title`), t(prefix + ".x")): the static part counts as a prefix that marks
// every defined key below it as used, instead of reporting an undefined key.
const prefixed = (k) => {
  const i = k.indexOf("${");
  if (i === 0) return true; // fully dynamic: nothing to check
  const base = i > 0 ? k.slice(0, i) : k;
  const dot = base.endsWith(".") ? base : base + ".";
  const hits = [...defined].filter((d) => d.startsWith(dot));
  if (i < 0 && !hits.length) return false;
  if (i > 0 || hits.length) for (const d of hits) used.set(d, used.get(d) ?? used.get(k));
  return i > 0 || hits.length > 0;
};

let bad = 0;
for (const [k, f] of [...used]) {
  if (!defined.has(k) && !prefixed(k)) {
    console.error(`undefined key  ${k}  (${f})`);
    bad++;
  }
}
const unused = [...defined].filter((k) => !used.has(k));
for (const k of unused) console.warn(`unused key     ${k}`);
if (strict) bad += unused.length;

// Other languages: (a) a key that is not in en FAILS, (b) placeholder names (and plural/select selectors) must match
// en and FAIL otherwise, (c) missing keys are only counted (they fall back to en at runtime).
const ph = (s) => {
  // A placeholder is {name} or {name, …}. A "{" right after a plural/select selector (one, other, =0, …) opens branch
  // text, not a placeholder, so "{Imported # contact.}" or a one-word "{contact}" branch is not counted.
  const out = [];
  for (const m of s.matchAll(/\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*([,}])/g)) {
    if (/(?:^|[\s{}])(?:zero|one|two|few|many|other|=\d+)\s*$/.test(s.slice(0, m.index))) continue;
    out.push(m[1]);
  }
  return out.sort().join(",");
};
const report = [];
for (const lang of readdirSync(join(root, "i18n")).filter((d) => d !== "en")) {
  const dict = load(lang);
  let extra = 0;
  let mismatch = 0;
  for (const [k, v] of Object.entries(dict)) {
    if (!defined.has(k)) {
      console.error(`${lang}: key not in en: ${k}`);
      extra++;
    } else if (ph(v) !== ph(en[k])) {
      console.error(`${lang}: placeholders differ for ${k}`);
      mismatch++;
    }
  }
  bad += extra + mismatch;
  const missing = [...defined].filter((k) => !(k in dict)).length;
  report.push(`${lang}: ${missing} missing`);
}
if (report.length) console.warn(`translation coverage (warning only): ${report.join(", ")}`);

console.log(`${defined.size} keys defined, ${used.size} used, ${unused.length} unused, ${bad} problem(s)`);
process.exit(bad ? 1 : 0);
