"""Who answered an incoming call (shared lines: "answered elsewhere").

How the ids relate. `Uniqueid` in the DialDeckCallStart/End UserEvents is the UNIQUEID of the *inbound trunk channel*
(`pN-up`). The browser leg is a different channel that `Dial()` creates, with its own UNIQUEID and a SIP Call-ID that
Asterisk generates, so neither can be derived from the other. The dialplan therefore stores the trunk channel's
UNIQUEID in `DD_UID` and the Dial `b` handler (`ddpre`/`dduid` in `pN-in`) adds it to the browser leg's INVITE as
`X-DialDeck-Uid: <uniqueid>`. The websocket proxy (api/phone.py) sees that INVITE (Call-ID -> uniqueid) and the 2xx the
browser sends back, and so learns which user's socket answered. It reports it here; the history writer reads it.

A 2xx alone does not decide it: two members can answer within milliseconds and Asterisk bridges only one leg. A leg
counts as the answerer when Asterisk ACKs its 2xx; Asterisk tears the loser down with a BYE right after its ACK, which
drops that leg from the candidates (the winner is the first remaining one, whichever ACK came first).

The map is per process (one uvicorn worker), like the other in-memory state (websocket guards, throttles). With several
workers the answering socket and the AMI listener could be in different processes and rows would stay "answered".

In memory only and short-lived: a call is recorded within seconds of it ending, and a lost entry just means the rows
keep the plain "answered" they would have had before."""

import time
from collections import OrderedDict

TTL = 6 * 3600.0  # longer than any call we expect; the entry is only needed until the End event
MAX_ENTRIES = 2000

# uid -> candidates [(user id, time)] in ACK order: every leg Asterisk ACKed, minus those it tore down straight away
_by_uid: OrderedDict[str, list[tuple[int, float]]] = OrderedDict()


def _expire(now: float) -> None:
    while _by_uid and (len(_by_uid) > MAX_ENTRIES or _by_uid[next(iter(_by_uid))][0][1] < now - TTL):
        _by_uid.popitem(last=False)


def note(uniqueid: str, user_id: int) -> None:
    """A leg of this call was ACKed. Several can be (two members answering at once): `who` returns the first that was
    not retracted, so the order the ACKs arrived in does not matter."""
    if not uniqueid:
        return
    now = time.monotonic()
    _expire(now)
    cands = _by_uid.setdefault(uniqueid, [])
    if all(u != user_id for u, _ in cands):
        cands.append((user_id, now))


def who(uniqueid: str) -> int | None:
    cands = _by_uid.get(uniqueid)
    if not cands or cands[0][1] < time.monotonic() - TTL:
        return None
    return cands[0][0]


def retract(uniqueid: str, user_id: int) -> None:
    """This user's leg lost the race and was torn down right after its ACK."""
    cands = [c for c in _by_uid.get(uniqueid, []) if c[0] != user_id]
    if cands:
        _by_uid[uniqueid] = cands
    else:
        _by_uid.pop(uniqueid, None)


def forget(uniqueid: str) -> None:
    _by_uid.pop(uniqueid, None)
