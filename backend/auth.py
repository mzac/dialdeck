"""Password hashing, session tokens (JWT in an httpOnly cookie) and login throttling."""

import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from . import config
from .crypto import derive

COOKIE_NAME = "dialdeck_session"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def cookie_secure(request) -> bool:
    """Secure flag: forced by COOKIE_SECURE=true, otherwise automatic when the request is HTTPS."""
    return config.COOKIE_SECURE or request.url.scheme == "https"


def set_session_cookie(resp, request, user) -> None:
    resp.set_cookie(
        COOKIE_NAME,
        make_token(user.id, user.token_version),
        max_age=config.SESSION_HOURS * 3600,
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
        path="/",
    )


def make_token(user_id: int, token_version: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=config.SESSION_HOURS)
    return jwt.encode({"sub": str(user_id), "ver": token_version, "exp": exp}, derive("jwt"), algorithm="HS256")


def read_token(token: str) -> tuple[int, int] | None:
    try:
        data = jwt.decode(token, derive("jwt"), algorithms=["HS256"])
        return int(data["sub"]), int(data["ver"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


class LoginThrottle:
    """At most `limit` failed logins per key within `window` seconds."""

    def __init__(self, limit: int = 10, window: int = 300):
        self.limit, self.window = limit, window
        self.failures: dict[str, deque[float]] = defaultdict(deque)

    MAX_KEYS = 10000

    def _trim(self, key: str) -> int:
        q = self.failures.get(key)
        if q is None:
            return 0
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        if not q:
            del self.failures[key]
            return 0
        return len(q)

    def blocked(self, key: str) -> bool:
        return self._trim(key) >= self.limit

    def fail(self, key: str) -> None:
        self._trim(key)
        if len(self.failures) >= self.MAX_KEYS:  # drop the stalest entry rather than grow forever
            oldest = min(self.failures, key=lambda k: self.failures[k][-1])
            del self.failures[oldest]
        self.failures[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        self.failures.pop(key, None)


throttle = LoginThrottle()
# Per-username, whatever the source IP (stops IP-rotating guessers).
user_throttle = LoginThrottle(limit=30)
