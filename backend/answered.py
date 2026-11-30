"""Who answered an incoming call (shared lines: "answered elsewhere").

How the ids relate. `Uniqueid` in the DialDeckCallStart/End UserEvents is the UNIQUEID of the *inbound trunk channel*
(`pN-up`). The browser leg is a different channel that `Dial()` creates, with its own UNIQUEID and a SIP Call-ID that
Asterisk generates, so neither can be derived from the other. The dialplan therefore stores the trunk channel's
UNIQUEID in `DD_UID` and the Dial `b` handler (`ddpre`/`dduid` in `pN-in`) adds it to the browser leg's INVITE as
`X-DialDeck-Uid: <uniqueid>`. The websocket proxy (api/phone.py) sees that INVITE (Call-ID -> uniqueid) and the 2xx the
browser sends back, and so learns which user's socket answered. It reports it here; the history writer reads it.

In memory only and short-lived: a call is recorded within seconds of it ending, and a lost entry just means the rows
keep the plain "answered" they would have had before."""

import time
from collections import OrderedDict

TTL = 6 * 3600.0  # longer than any call we expect; the entry is only needed until the End event
MAX_ENTRIES = 2000

_by_uid: OrderedDict[str, tuple[int, float]] = OrderedDict()


def _expire(now: float) -> None:
    while _by_uid and (len(_by_uid) > MAX_ENTRIES or next(iter(_by_uid.values()))[1] < now - TTL):
        _by_uid.popitem(last=False)


def note(uniqueid: str, user_id: int) -> None:
    """The first socket to answer wins (a second 2xx for the same call would be a retransmission or a fork)."""
    if not uniqueid:
        return
    now = time.monotonic()
    _expire(now)
    _by_uid.setdefault(uniqueid, (user_id, now))


def who(uniqueid: str) -> int | None:
    entry = _by_uid.get(uniqueid)
    if entry is None or entry[1] < time.monotonic() - TTL:
        return None
    return entry[0]


def forget(uniqueid: str) -> None:
    _by_uid.pop(uniqueid, None)
