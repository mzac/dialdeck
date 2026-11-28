"""LDAP directory checks for tools/e2e.py (batch H2). Needs alice = admin (signed in, Phone page), bob = non-admin, admin API access, and
the fixtures container serving LDAP (demo/fixtures/ldap_fixture.py: `LdapFixture`, StartTLS on 3389 / LDAPS on 6636,
bind cn=reader,dc=example,dc=com / reader-pass, base ou=people,dc=example,dc=com; entry "Ed LDAP" = 1004).

Integrator: call from e2e.py's main():

    import e2e_ldap
    e2e_ldap.checks(browser, alice, bob, sys.modules[__name__])

Prerequisites (compose env on the dialdeck service, or set through the admin settings API as below):
OUTBOUND_ALLOWED_HOSTS includes `fixtures`, and the fixture certificate is passed as LDAP_CA_PEM (E2E_LDAP_CA_PEM env
of the runner, or the file named by E2E_LDAP_CA_FILE). LDAP_SERVER defaults to `fixtures`, port 3389 (override with
E2E_LDAP_HOST / E2E_LDAP_PORT).
"""

import os

from playwright.sync_api import expect


def checks(browser, alice, bob, h) -> None:
    try:
        _checks(browser, alice, bob, h)
    finally:
        # leave LDAP off so later modules and reruns start clean
        h.api(alice, "PUT", "/api/admin/settings", {"values": {"LDAP_SERVER": "", "LDAP_BIND_PASSWORD": ""}})


def _checks(browser, alice, bob, h) -> None:
    check = h.check
    host = os.environ.get("E2E_LDAP_HOST", "fixtures")
    port = int(os.environ.get("E2E_LDAP_PORT", "3389"))
    ca = os.environ.get("E2E_LDAP_CA_PEM", "")
    if not ca and os.environ.get("FIXTURES_CONTAINER"):  # the fixtures container generated the CA at start
        ca = h.sh(os.environ["FIXTURES_CONTAINER"], "cat /ca/ca.pem")
    if not ca and os.environ.get("E2E_LDAP_CA_FILE"):
        with open(os.environ["E2E_LDAP_CA_FILE"]) as f:
            ca = f.read()
    settings = {
        "LDAP_SERVER": host,
        "LDAP_PORT": port,
        "LDAP_TLS": "starttls",
        "LDAP_BIND_DN": "cn=reader,dc=example,dc=com",
        "LDAP_BIND_PASSWORD": "reader-pass",
        "LDAP_BASE_DN": "ou=people,dc=example,dc=com",
    }
    if ca:
        settings["LDAP_CA_PEM"] = ca
    status, _ = h.api(alice, "PUT", "/api/admin/settings", {"values": settings})
    check("admin saves the LDAP settings", status == 200, f"status={status}")

    status, res = h.api(alice, "POST", "/api/admin/ldap/test", {})
    check("LDAP test connection succeeds", status == 200 and (res or {}).get("ok") is True, f"{status} {res}")

    status, res = h.api(alice, "GET", "/api/directory/ldap?q=Ed")
    names = [p["name"] for p in (res or {}).get("results", [])]
    check("API search for 'Ed' finds Ed LDAP", status == 200 and "Ed LDAP" in names, f"{status} {names}")
    status, res = h.api(alice, "GET", "/api/directory/ldap?q=*")
    check("a wildcard query does not dump the directory", status == 200 and not (res or {}).get("results"), f"{res}")

    status, _ = h.api(bob, "POST", "/api/admin/ldap/test", {})
    check("non-admin gets 403 on the LDAP test", status == 403, f"status={status}")

    alice.reload()
    h.wait_ready(alice, 30)
    alice.get_by_role("button", name="Search").click()
    box = alice.get_by_label("Search everything")
    box.fill("Ed")
    try:
        alice.wait_for_timeout(1500)
        h.shot(alice, "73-ldap-search")
        expect(alice.get_by_role("group", name="Directory").get_by_text("Ed LDAP").first).to_be_visible(timeout=15000)
        row = alice.get_by_label("Result Ed LDAP 1004")
        check("search shows Directory · Ed LDAP · 1004", row.count() == 1)
    except AssertionError:
        check("search shows Directory · Ed LDAP · 1004", False)
    alice.keyboard.press("Escape")
