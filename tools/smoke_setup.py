"""Prepare a fresh demo stack for the standalone smoke (tools/e2e_webkit.py): first-run admin password change and the
1001 line, over plain HTTP with the standard library only (no browser). BASE_URL may include a BASE_PATH.

    BASE_URL=http://localhost:18080/dd python3 tools/smoke_setup.py
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

BASE = os.getenv("BASE_URL", "http://localhost:8080").rstrip("/")
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def call(method: str, path: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, method=method, data=data, headers={"Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=20) as r:
            return r.status, json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:200]


def main() -> int:
    for _ in range(30):  # the stack is --wait'ed, but the first request can still race the app start
        try:
            if call("GET", "/ready")[0] == 200:
                break
        except OSError:
            pass
        time.sleep(2)
    st, out = call("POST", "/api/auth/login", {"username": "admin", "password": "admin"})
    print("login", st)
    if st != 200:
        return 1
    st, out = call("POST", "/api/auth/change-password", {"current_password": "admin", "new_password": "admin-pass-1"})
    print("change-password", st)
    if st != 200:
        return 1
    profile = {"label": "Demo PBX", "server_host": "pbx", "username": "1001", "password": "demo-1001", "display_name": "Alice"}
    st, out = call("POST", "/api/profiles", profile)
    print("profile", st, out if st >= 300 else "")
    return 0 if st in (200, 201) else 1


if __name__ == "__main__":
    sys.exit(main())
