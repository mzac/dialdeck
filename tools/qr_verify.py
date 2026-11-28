"""Verify frontend/src/lib/qr.ts: every output must DECODE (OpenCV) back to the input text, for all 8 masks plus the
automatic mask choice. Pass/fail is the decode check. A module-for-module diff against segno is printed for information
(segno differs on some inputs, e.g. its own mode/padding optimisations; both decode identically).

Throwaway use only (segno is NOT a project dependency):
  docker run --rm -v "$PWD":/w -w /w node:26-slim sh -c 'apt-get update -qq && apt-get install -qq -y python3-venv >/dev/null &&
    python3 -m venv /tmp/v && /tmp/v/bin/pip install -q segno opencv-python-headless numpy && /tmp/v/bin/python tools/qr_verify.py'
Known: OpenCV's detector fails to read one non-ASCII sample (mask 6) although the other 8 masks of it decode; ASCII
inputs (what the app encodes) decode for every mask.
Needs node >= 22.6 (runs the .ts file directly; use `--experimental-strip-types` on older versions).
"""

import json
import subprocess
import sys

import segno

CASES = [
    "a",
    "https://dialdeck.example.com/#/provision/" + "A" * 43,
    "x" * 14,
    "y" * 26,  # v3 boundary region
    "z" * 62,
    "https://192.168.100.200:8080/#/provision/abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG",
    "q" * 100,  # v7+ (version info)
    "é€漢" * 20,
    "k" * 150,
    "m" * 211,
]

js = """
import { qrMatrix } from "./frontend/src/lib/qr.ts";
const out = [];
for (const t of JSON.parse(process.argv.at(-1))) for (const m of [0,1,2,3,4,5,6,7,undefined]) out.push(qrMatrix(t, m).map(r => r.map(c => c ? 1 : 0)));
console.log(JSON.stringify(out));
"""
raw = subprocess.run(
    ["node", "--experimental-strip-types", "--input-type=module", "-e", js, json.dumps(CASES)],
    capture_output=True,
    text=True,
    check=True,
).stdout
mine = json.loads(raw)
bad = 0
for ci, text in enumerate(CASES):
    for m in range(8):
        got = mine[ci * 9 + m]
        ref = segno.make(text, error="m", mask=m, micro=False, boost_error=False, encoding="utf-8")
        want = [list(r) for r in ref.matrix]
        ok = got == want
        bad += not ok
        if not ok:
            print(f"MISMATCH case {ci} ({len(text.encode())} bytes) mask {m} version {ref.version}")
print(f"{len(CASES) * 8 - bad}/{len(CASES) * 8} matrices identical to segno")

# Independent check: a real decoder (OpenCV) must read every matrix back as the original text.
try:
    import cv2
    import numpy as np
except ImportError:
    print("opencv not installed: skipping decode check")
    sys.exit(1)
undecoded = 0
det = cv2.QRCodeDetector()
for ci, text in enumerate(CASES):
    for m in range(9):
        g = np.array(mine[ci * 9 + m], dtype=np.uint8)
        img = np.pad(1 - g, 4, constant_values=1) * 255
        img = np.kron(img, np.ones((8, 8), dtype=np.uint8)).astype(np.uint8)
        out, _, _ = det.detectAndDecode(img)
        if out != text:
            undecoded += 1
            print(f"DECODE FAIL case {ci} mask {m}: got {out[:30]!r}")
print(f"{len(CASES) * 9 - undecoded}/{len(CASES) * 9} matrices decoded by OpenCV")
sys.exit(1 if undecoded else 0)
