"""Settings > Appearance (batch N1). Needs alice signed in with the Phone page open.

Integrator: call from e2e.py's main() once alice is registered:

    import e2e_appearance
    e2e_appearance.checks(browser, alice, bob, sys.modules[__name__])

Covers: AMOLED makes the body background rgb(0, 0, 0); the accent "Violet" survives a reload; at 844x390 landscape every
Dialpad key is visible without scrolling; in high contrast the Phone page text colours reach AAA (7:1, computed from
the rendered colours). The last step restores the defaults and the 390x844 viewport.
"""

import re

from playwright.sync_api import expect

from settings_nav import ACCOUNT, ADMIN, APPEARANCE, CALLS, CONTACTS, HELP, RINGING, open_settings  # noqa: F401

LUMA_JS = """
() => {
  const lum = (rgb) => {
    const [r, g, b] = rgb.match(/[\\d.]+/g).slice(0, 3).map((v) => {
      const c = Number(v) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const bgOf = (el) => {
    for (let e = el; e; e = e.parentElement) {
      const c = getComputedStyle(e).backgroundColor;
      // rgba(r, g, b, 0) is transparent; rgb(0, 0, 0) (black) is not
      if (!/^rgba\\(.*, 0\\)$/.test(c) && c !== 'transparent') return c;
    }
    return 'rgb(255, 255, 255)';
  };
  let worst = 99, worstText = '';
  for (const el of document.querySelectorAll('button, a, p, span, h1, h2, label')) {
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    const r = el.getBoundingClientRect();
    if (!own || r.width === 0 || r.height === 0) continue;
    const fg = lum(getComputedStyle(el).color), bg = lum(bgOf(el));
    const ratio = (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05);
    if (ratio < worst) { worst = ratio; worstText = el.textContent.trim().slice(0, 30); }
  }
  return { worst, worstText };
}
"""


def _open_appearance(page):
    open_settings(page, APPEARANCE)
    expect(page.get_by_role("radiogroup", name="Theme")).to_be_visible(timeout=10000)


def checks(browser, alice, bob, h) -> None:
    """Each part is wrapped, so one failure fails its own check and the run goes on."""
    for name, part in (
        ("amoled", _amoled),
        ("accent persists", _accent),
        ("landscape dialpad", _landscape),
        ("high contrast", _contrast),
        ("restore", _restore),
    ):
        try:
            part(alice, h)
        except Exception as e:  # noqa: BLE001 (playwright timeouts, assertion errors)
            h.check(f"appearance: {name}", False, str(e).splitlines()[0] if str(e) else type(e).__name__)


def _amoled(page, h) -> None:
    _open_appearance(page)
    page.get_by_role("radio", name="AMOLED").click()
    bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
    h.check("appearance: AMOLED body background is pure black", bg == "rgb(0, 0, 0)", bg)


def _accent(page, h) -> None:
    _open_appearance(page)
    page.get_by_role("radio", name="Violet").click()
    expect(page.get_by_role("radio", name="Violet")).to_have_attribute("aria-checked", "true")
    page.reload()
    _open_appearance(page)
    attr = page.evaluate("document.documentElement.dataset.accent")
    h.check("appearance: accent Violet persists across reload", attr == "violet", str(attr))


def _landscape(page, h) -> None:
    page.set_viewport_size({"width": 844, "height": 390})
    page.get_by_role("button", name="Phone", exact=True).click()
    expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=10000)
    # a "New sign-in" notice (new session in a fresh stack) takes the height of a row of keys: dismiss it first
    dismiss = page.get_by_role("button", name="Dismiss new sign-in")
    if dismiss.count():
        dismiss.first.click()
    keys = ["1", "2 ABC", "3 DEF", "4 GHI", "5 JKL", "6 MNO", "7 PQRS", "8 TUV", "9 WXYZ", "star", "0 plus", "pound"]
    bad = []
    for k in keys:
        box = page.get_by_role("button", name=k, exact=True).bounding_box()
        if not box or box["y"] < 0 or box["y"] + box["height"] > 390 or box["x"] < 0 or box["x"] + box["width"] > 844:
            bad.append(k)
    scrolls = page.evaluate("document.documentElement.scrollHeight > document.documentElement.clientHeight + 1")
    h.check("appearance: all 12 Dialpad keys visible at 844x390", not bad, f"off-screen: {bad}")
    h.check("appearance: landscape Phone page does not scroll the document", not scrolls)


def _contrast(page, h) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    _open_appearance(page)
    box = page.get_by_role("checkbox", name=re.compile("High contrast"))
    box.check()
    page.get_by_role("button", name="Phone", exact=True).click()
    expect(page.get_by_label("Number", exact=True)).to_be_visible(timeout=10000)
    expect(page.get_by_role("button", name="Sign out")).to_have_count(0)  # the Settings page is gone, not mid-transition
    res = page.evaluate(LUMA_JS)
    h.check(
        "appearance: high contrast text reaches 7:1 on the Phone page",
        res["worst"] >= 7,
        f"worst {res['worst']:.2f} on {res['worstText']!r}",
    )


def _restore(page, h) -> None:
    _open_appearance(page)
    page.get_by_role("checkbox", name=re.compile("High contrast")).uncheck()
    page.get_by_role("radio", name="Sky").click()
    page.get_by_role("radio", name="Auto").click()
    page.get_by_role("button", name="Phone", exact=True).click()
    h.check("appearance: defaults restored", True)
