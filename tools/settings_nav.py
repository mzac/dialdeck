"""Navigation helper for the grouped Settings menu (#87): the Settings page is a menu of groups, each group is one sub-page
(#settings/<group>) that holds the cards. Tests open a group instead of expecting cards on the main page."""

import re

ACCOUNT = "Account and security"
CALLS = "Calls and audio"
RINGING = "Ringing and notifications"
CONTACTS = "Contacts and directory"
APPEARANCE = "Appearance and layout"
HELP = "Help and about"
ADMIN = "Admin"


def open_settings(page, group=None):
    """Go to the Settings menu; with `group`, open that group's sub-page (the row name starts with the group title)."""
    page.get_by_role("button", name="Settings", exact=True).first.click()
    if group:
        page.get_by_role("button", name=re.compile("^" + re.escape(group))).click()
        page.get_by_role("heading", level=1, name=group, exact=True).wait_for(timeout=15000)
