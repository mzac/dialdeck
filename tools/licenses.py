#!/usr/bin/env python3
"""Component and licence inventory for Settings > About (stdlib only).

  licenses.py npm    --lock frontend/package-lock.json [--node-modules DIR] --out npm.json
        Production frontend packages (no "dev": true) from the lockfile; licence texts from node_modules when present.
  licenses.py build  --requirements requirements.txt [--npm npm.json] [--apk-db /lib/apk/db/installed]
                     --version X --out /app/licenses.json [--license-file LICENSE] [--ringtones DIR] [--texts DIR]
        Python packages from the hashed requirements (licence metadata read from the installed distributions), the
        npm list, Alpine packages from the apk database, plus DialDeck and Asterisk. Exits 1 on an unknown or
        non-allowlisted licence.
  licenses.py check  --requirements requirements.txt --lock frontend/package-lock.json
        The same checks without writing anything (CI): Python packages must be installed, npm comes from the lockfile.

Every component gets {type: app|server|web|os, name, version, license (SPDX expression), url, purl, hashes?, texts}.
`texts` are keys into the top-level `licenseTexts`, so a text shared by many packages is stored once.
"""

import argparse
import hashlib
import json
import os
import platform
import re
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

# Per ecosystem: what may ship. server and web code is linked into the app, so permissive (and MPL file-level copyleft)
# only. OS packages are separate programs and shared libraries from the Alpine base image, so the usual copyleft
# licences are fine there.
PERMISSIVE = {
    "0BSD", "Apache-2.0", "BlueOak-1.0.0", "BSD-2-Clause", "BSD-3-Clause", "CC0-1.0", "CC-BY-4.0", "ISC", "MIT",
    "MIT-0", "MPL-2.0", "PSF-2.0", "Python-2.0", "Unlicense", "Zlib",
}  # fmt: skip
OS_EXTRA = {
    "AGPL-3.0-or-later", "Artistic-1.0-Perl", "BSD-4-Clause", "BSL-1.0", "bzip2-1.0.6", "FTL", "GPL-1.0-or-later",
    "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later", "HPND", "IJG", "LGPL-2.0-or-later",
    "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later", "libpng-2.0", "MPL-1.1", "OpenSSL",
    "Public-Domain", "SSH-OpenSSH", "X11", "Zlib", "blessing", "curl", "NCSA", "SGI-B-2.0", "TCL", "OFL-1.1",
    "Linux-syscall-note", "TU-Berlin-2.0", "AFL-2.1", "OpenSSL-Exception", "GCC-exception-3.1", "Bison-exception-2.2", "LicenseRef-Alpine-Public-Domain",
}  # fmt: skip
# Bundled app assets may also use the SIL Open Font License (fonts shipped as-is, e.g. Noto Sans Arabic).
ALLOWED = {"app": PERMISSIVE | {"OFL-1.1"}, "server": PERMISSIVE, "web": PERMISSIVE, "os": PERMISSIVE | OS_EXTRA}

# Free-text licence strings seen in older package metadata -> SPDX.
ALIASES = {
    "mit license": "MIT", "mit": "MIT", "the mit license": "MIT", "expat": "MIT",
    "bsd license": None,  # ambiguous: 2 or 3 clause, so it must be fixed in OVERRIDES
    "bsd-3-clause": "BSD-3-Clause", "bsd 3-clause": "BSD-3-Clause", "new bsd": "BSD-3-Clause",
    "bsd-2-clause": "BSD-2-Clause", "apache 2.0": "Apache-2.0", "apache-2.0": "Apache-2.0",
    "apache software license": "Apache-2.0", "apache license 2.0": "Apache-2.0", "apache 2": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0", "isc license": "ISC", "isc": "ISC", "mpl-2.0": "MPL-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0", "psf": "PSF-2.0", "python software foundation license": "PSF-2.0",
    "public domain": "Public-Domain", "gpl-2.0": "GPL-2.0-only", "gpl-3.0": "GPL-3.0-only", "gpl2": "GPL-2.0-only",
    "gplv2": "GPL-2.0-only", "gplv2+": "GPL-2.0-or-later", "gplv3": "GPL-3.0-only", "gplv3+": "GPL-3.0-or-later",
    "lgpl-2.1": "LGPL-2.1-only", "lgpl-2.1+": "LGPL-2.1-or-later", "lgpl": "LGPL-2.1-or-later", "bsd": None,
    "zlib": "Zlib", "mpl2": "MPL-2.0", "mpl": "MPL-2.0", "openssl": "OpenSSL", "x11": "X11", "mit-0": "MIT-0",
}  # fmt: skip
CLASSIFIERS = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: BSD License": None,
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: The Unlicense (Unlicense)": "Unlicense",
}  # fmt: skip
# Fixes for packages whose metadata is missing or ambiguous: normalised name -> SPDX. Add a line (with a comment on
# where the licence was confirmed) instead of widening the allowlist.
OVERRIDES: dict[str, str] = {}

ASTERISK_SRC = "https://downloads.asterisk.org/pub/telephony/asterisk/"
LICENSE_FILE = re.compile(r"^(licen[sc]e|copying|notice|unlicense)([-_.].*)?$", re.I)
MAX_TEXT = 100_000
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def spdx(raw: str | None) -> str:
    """Best-effort SPDX expression for a raw licence string; '' when it can't be told."""
    raw = (raw or "").strip()
    if not raw or len(raw) > 200 or "\n" in raw:
        return ""
    if raw.lower() in ALIASES:
        return ALIASES[raw.lower()] or ""
    return raw


def tokens(expr: str) -> list[str]:
    return re.findall(r"\(|\)|[^\s()]+", expr)


def expr_ok(expr: str, allowed: set[str]) -> bool:
    """Is the SPDX expression satisfiable from the allowlist? `A OR B` needs one side, `A AND B` both, `X WITH exc` the
    licence X (exceptions only widen). Unknown or empty -> False."""
    toks = tokens(expr)
    pos = 0

    def atom() -> bool:
        nonlocal pos
        if pos >= len(toks):
            return False
        t = toks[pos]
        pos += 1
        if t == "(":
            v = or_()
            if pos < len(toks) and toks[pos] == ")":
                pos += 1
            else:
                return False
            return v
        ok = t.rstrip("+") in allowed or t in allowed
        if pos < len(toks) and toks[pos].upper() == "WITH":
            pos += 2
        return ok

    def and_() -> bool:
        nonlocal pos
        v = atom()
        while pos < len(toks) and toks[pos].upper() == "AND":
            pos += 1
            v = atom() and v
        return v

    def or_() -> bool:
        nonlocal pos
        v = and_()
        while pos < len(toks) and toks[pos].upper() == "OR":
            pos += 1
            v = and_() or v
        return v

    try:
        return or_() and pos == len(toks)
    except IndexError:
        return False


def read_texts(directory: Path | None, limit: int = 4) -> list[str]:
    """Licence files in a package directory. Tests and nested node_modules (other packages) are skipped."""
    out: list[str] = []
    if not directory or not directory.is_dir():
        return out
    for f in sorted(directory.rglob("*")):
        if len(out) >= limit:
            break
        if any(part in ("node_modules", "test", "tests") for part in f.relative_to(directory).parts[:-1]):
            continue
        if f.is_file() and LICENSE_FILE.match(f.stem if f.suffix in (".txt", ".md", ".rst") else f.name):
            try:
                out.append(f.read_text("utf-8", "replace")[:MAX_TEXT].strip())
            except OSError:
                pass
    return [t for t in out if t]


def read_texts_file(f: Path) -> list[str]:
    try:
        return [f.read_text("utf-8", "replace")[:MAX_TEXT].strip()]
    except OSError:
        return []


def spdx_text_files(expr: str, texts_dir: Path | None) -> list[str]:
    """One bundled standard text per licence id in the expression (Alpine ships none). Exceptions (after WITH) skipped."""
    out: list[str] = []
    toks = tokens(expr)
    for i, t in enumerate(toks):
        if t in "()" or t.upper() in ("AND", "OR", "WITH") or (i and toks[i - 1].upper() == "WITH") or not texts_dir:
            continue
        f = texts_dir / f"{t.rstrip('+')}.txt"
        if f.is_file():
            out.append(f.read_text("utf-8", "replace")[:MAX_TEXT].strip())
    return out


# ---- python ----------------------------------------------------------------------------------------------------------


def parse_requirements(path: Path) -> list[dict]:
    text = path.read_text().replace("\\\n", " ")
    out = []
    for line in text.splitlines():
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;]+)", line)
        if m and not re.search(r"sys_platform\s*==\s*['\"]win32['\"]", line):  # Windows-only: never in the image
            out.append({"name": m[1], "version": m[2], "hashes": re.findall(r"--hash=sha256:([0-9a-f]{64})", line)})
    return out


def python_license(dist: metadata.Distribution) -> str:
    md = dist.metadata
    if md.get("License-Expression"):
        return md["License-Expression"].strip()
    for c in md.get_all("Classifier") or []:
        if c in CLASSIFIERS and CLASSIFIERS[c]:
            return CLASSIFIERS[c]
    lic = spdx(md.get("License"))
    return lic


def python_components(req: Path) -> list[dict]:
    out = []
    for r in parse_requirements(req):
        c = {
            "type": "server", "name": r["name"], "version": r["version"], "license": "", "url": "", "texts": [],
            "hashes": r["hashes"], "purl": f"pkg:pypi/{norm(r['name'])}@{r['version']}",
        }  # fmt: skip
        try:
            dist = metadata.distribution(r["name"])
        except metadata.PackageNotFoundError:
            c["problem"] = "not installed, so its licence can't be read"
        else:
            if dist.version != r["version"]:
                c["problem"] = f"installed version is {dist.version}, requirements.txt says {r['version']}"
            md = dist.metadata
            c["license"] = OVERRIDES.get(norm(r["name"])) or python_license(dist)
            c["url"] = md.get("Home-page") or next(
                (u.split(",", 1)[1].strip() for u in md.get_all("Project-URL") or [] if "," in u), ""
            )
            texts = []
            for f in dist.files or []:
                if LICENSE_FILE.match(f.name.rsplit(".", 1)[0] if f.suffix in (".txt", ".md", ".rst") else f.name):
                    try:
                        texts.append(Path(dist.locate_file(f)).read_text("utf-8", "replace")[:MAX_TEXT].strip())
                    except OSError:
                        pass
            c["_texts"] = [t for t in dict.fromkeys(texts) if t][:4]
        out.append(c)
    return out


# ---- npm -------------------------------------------------------------------------------------------------------------


def npm_components(lock: Path, node_modules: Path | None) -> list[dict]:
    pkgs = json.loads(lock.read_text()).get("packages", {})
    out = []
    for path, p in sorted(pkgs.items()):
        if not path or p.get("dev") or p.get("link"):
            continue
        name = path.rsplit("node_modules/", 1)[-1]
        lic = p.get("license")
        if isinstance(lic, dict):
            lic = lic.get("type")
        c = {
            "type": "web", "name": name, "version": p.get("version", ""), "license": OVERRIDES.get(norm(name))
            or spdx(lic if isinstance(lic, str) else ""), "url": f"https://www.npmjs.com/package/{name}",
            "purl": f"pkg:npm/{name.replace('@', '%40', 1)}@{p.get('version', '')}", "texts": [],
        }  # fmt: skip
        if p.get("integrity"):
            c["integrity"] = p["integrity"]
        if node_modules:
            c["_texts"] = read_texts(node_modules.parent / path)  # the exact (possibly nested) copy
        out.append(c)
    return out


# ---- alpine ----------------------------------------------------------------------------------------------------------


def apk_components(db: Path) -> list[dict]:
    out = []
    for block in db.read_text("utf-8", "replace").split("\n\n"):
        f = {}
        for line in block.splitlines():
            if len(line) > 2 and line[1] == ":":
                f.setdefault(line[0], line[2:])
        if not f.get("P") or f["P"].startswith("."):
            continue
        lic = f.get("L", "")
        # apk records use SPDX; a few old packages use " and " / " or " in lower case
        lic = re.sub(r"\s+and\s+", " AND ", lic)
        lic = re.sub(r"\s+or\s+", " OR ", lic)
        if f["P"] == "alpine-baselayout-data" and not lic:
            lic = "GPL-2.0-only"
        text_dir = Path("/usr/share/licenses") / f["P"]
        out.append(
            {
                "type": "os", "name": f["P"], "version": f.get("V", ""), "license": OVERRIDES.get(f["P"], lic),
                "url": f.get("U", ""), "purl": f"pkg:apk/alpine/{f['P']}@{f.get('V', '')}", "_texts": read_texts(text_dir),
                "texts": [],
            }
        )  # fmt: skip
    return out


# ---- assembly --------------------------------------------------------------------------------------------------------


def fixed_components(version: str, asterisk_version: str, extras: dict | None = None) -> list[dict]:
    x = extras or {}
    return [
        {
            "type": "app", "name": "DialDeck", "version": version, "license": "MIT",
            "url": "https://github.com/mzac/dialdeck", "purl": f"pkg:github/mzac/dialdeck@{version}", "texts": [],
            "_texts": x.get("dialdeck", []),
            "note": "This project.",
        },
        {
            "type": "os", "name": "asterisk", "version": asterisk_version, "license": "GPL-2.0-only",
            "url": "https://www.asterisk.org/", "purl": f"pkg:apk/alpine/asterisk@{asterisk_version}", "texts": [],
            "note": "Runs as a separate, unmodified process (the Alpine package). Source code for this version: "
            + ASTERISK_SRC + " (and Alpine's aports/main/asterisk).",
            "source": ASTERISK_SRC,
        },
        {
            "type": "server", "name": "CPython", "version": platform.python_version(), "license": "PSF-2.0",
            "url": "https://www.python.org/", "purl": f"pkg:generic/cpython@{platform.python_version()}", "texts": [],
            "_texts": x.get("python", []),
        },
        {
            "type": "app", "name": "DialDeck ringtones", "version": version, "license": "CC0-1.0",
            "url": "https://github.com/mzac/dialdeck/tree/main/frontend/public/ringtones",
            "purl": f"pkg:generic/dialdeck-ringtones@{version}", "texts": [], "_texts": x.get("ringtones", []),
            "note": "Original sounds synthesized by tools/make_ringtones.py.",
        },
        {
            "type": "app", "name": "Noto Sans Arabic", "version": "2.012", "license": "OFL-1.1",
            "url": "https://github.com/notofonts/arabic", "purl": "pkg:generic/noto-sans-arabic@2.012", "texts": [],
            "_texts": x.get("fonts", []),
            "note": "Bundled font (frontend/public/fonts), used for Arabic text only. Never fetched from a third party.",
        },
    ]  # fmt: skip


def finish(components: list[dict]) -> tuple[list[dict], dict[str, str], list[str], list[str]]:
    """Move the texts into the shared table, and collect problems (unknown or non-allowlisted licences)."""
    table: dict[str, str] = {}
    problems: list[str] = []
    warnings: list[str] = []  # OS packages: `apk upgrade` can bring new licence strings, which must not break a rebuild
    seen: dict[tuple, dict] = {}
    for c in components:
        key = (c["type"], c["name"].lower())
        if c["type"] in ("web", "server"):
            key += (c.get("version", ""),)  # nested copies of a package at another version are separate components
        if key in seen:  # apk lists asterisk itself too: the hand-written entry wins on its note, the db on the rest
            seen[key].update({k: v for k, v in c.items() if k not in ("note", "source") and v})
            continue
        seen[key] = c
    out = list(seen.values())
    for c in out:
        for t in c.pop("_texts", []):
            h = hashlib.sha256(t.encode()).hexdigest()[:12]
            table[h] = t
            c["texts"].append(h)
        msg = ""
        if c.get("problem"):
            msg = c["problem"]
        elif not c["license"]:
            msg = "no detectable licence"
        elif not expr_ok(c["license"], ALLOWED[c["type"]]):
            msg = f"licence {c['license']!r} is not on the allowlist"
        if msg:
            (warnings if c["type"] == "os" else problems).append(f"{c['type']}/{c['name']} {c['version']}: {msg}")
    out.sort(key=lambda c: ({"app": 0, "server": 1, "web": 2, "os": 3}[c["type"]], c["name"].lower()))
    return out, table, problems, warnings


def report(problems: list[str], warnings: list[str] = ()) -> int:
    for w in warnings:
        print(f"LICENCE WARNING (OS package, not fatal): {w}", file=sys.stderr)
    for p in problems:
        print(f"LICENCE PROBLEM: {p}", file=sys.stderr)
    if problems:
        print(f"{len(problems)} component(s) need a fix: set a licence in tools/licenses.py OVERRIDES, or, if the "
              "licence is acceptable, add it to the allowlist in the same change.", file=sys.stderr)  # fmt: skip
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("npm")
    n.add_argument("--lock", type=Path, required=True)
    n.add_argument("--node-modules", type=Path)
    n.add_argument("--out", type=Path, required=True)
    b = sub.add_parser("build")
    b.add_argument("--requirements", type=Path, required=True)
    b.add_argument("--npm", type=Path)
    b.add_argument("--apk-db", type=Path, default=Path("/lib/apk/db/installed"))
    b.add_argument("--version", default="dev")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--license-file", type=Path, default=ROOT / "LICENSE", help="DialDeck's own licence text")
    b.add_argument("--ringtones", type=Path, help="directory holding the ringtones' LICENSE.txt")
    b.add_argument("--fonts", type=Path, help="directory holding the bundled fonts and their OFL.txt")
    b.add_argument("--texts", type=Path, default=HERE / "license-texts", help="standard SPDX texts for OS packages")
    c = sub.add_parser("check")
    c.add_argument("--requirements", type=Path, required=True)
    c.add_argument("--lock", type=Path, required=True)
    a = ap.parse_args(argv)

    if a.cmd == "npm":
        a.out.write_text(json.dumps(npm_components(a.lock, a.node_modules)))
        return 0
    if a.cmd == "check":
        comps = python_components(a.requirements) + npm_components(a.lock, None)
        _, _, problems, warnings = finish(comps)
        print(f"checked {len(comps)} components")
        return report(problems, warnings)

    extras = {
        "dialdeck": read_texts_file(a.license_file),
        "python": read_texts_file(Path(os.__file__).parent / "LICENSE.txt"),
        "ringtones": read_texts_file(a.ringtones / "LICENSE.txt") if a.ringtones else [],
        "fonts": read_texts_file(a.fonts / "OFL.txt") if a.fonts else [],
    }
    comps = fixed_components(a.version, "unknown", extras)  # first: the apk entry for asterisk fills in its real version
    comps += python_components(a.requirements)
    if a.npm:
        comps += json.loads(a.npm.read_text())
    if a.apk_db.is_file():
        for c in apk_components(a.apk_db):
            c["_texts"] += spdx_text_files(c["license"], a.texts)
            comps.append(c)
    out, table, problems, warnings = finish(comps)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(
        json.dumps(
            {
                "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "version": a.version,
                "components": out,
                "licenseTexts": table,
            },
            separators=(",", ":"),
        )
    )
    print(f"wrote {a.out}: {len(out)} components, {len(table)} licence texts")
    return report(problems, warnings)


if __name__ == "__main__":
    sys.exit(main())
