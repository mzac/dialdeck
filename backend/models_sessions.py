"""Signed-in devices (sessions) and push delivery health (batch E1)."""

import re
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite hands datetimes back naive: they are always UTC here."""
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class UserSession(Base):
    """One login (cookie). The JWT carries its id as `sid`; revoking the row signs that device out."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    label: Mapped[str] = mapped_column(String(64), default="")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    # Signed in with "Keep me signed in" (#91): the cookie and token last REMEMBER_ME_DAYS instead of SESSION_HOURS.
    remembered: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # How the login happened: password / passkey / oidc / proxy / provision ("" for sessions from before this column).
    # Only the first three count as a fresh sign-in for adding a passkey (a QR link is minted without re-auth).
    method: Mapped[str] = mapped_column(String(16), default="", server_default="")
    # Sign-in banner bookkeeping: sessions created after this moment are "new" to this device.
    alerts_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Set when the push service said this device's subscription is gone (404/410).
    push_expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PushHealth(Base):
    """Delivery bookkeeping for one push subscription (kept beside it so push_subscriptions stays unchanged)."""

    __tablename__ = "push_health"

    subscription_id: Mapped[int] = mapped_column(
        ForeignKey("push_subscriptions.id", ondelete="CASCADE"), primary_key=True
    )
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_fail_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[int | None] = mapped_column(Integer, nullable=True)  # HTTP status of the last attempt
    last_error: Mapped[str] = mapped_column(String(200), default="")
    fail_count: Mapped[int] = mapped_column(Integer, default=0)  # consecutive failures
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def ua_parts(ua: str) -> tuple[str, str]:
    """(browser, OS) from a User-Agent string; coarse on purpose."""
    ua = ua or ""
    if re.search(r"Edg(e|A|iOS)?/", ua):
        browser = "Edge"
    elif "OPR/" in ua or "Opera" in ua:
        browser = "Opera"
    elif re.search(r"Firefox/|FxiOS/", ua):
        browser = "Firefox"
    elif re.search(r"Chrome/|CriOS/", ua):
        browser = "Chrome"
    elif "Safari/" in ua:
        browser = "Safari"
    else:
        browser = "Browser"
    if "Android" in ua:
        os_ = "Android"
    elif re.search(r"iPhone|iPad|iPod", ua):
        os_ = "iOS"
    elif "Windows" in ua:
        os_ = "Windows"
    elif "CrOS" in ua:
        os_ = "ChromeOS"
    elif "Mac OS X" in ua or "Macintosh" in ua:
        os_ = "macOS"
    elif "Linux" in ua or "X11" in ua:
        os_ = "Linux"
    else:
        os_ = ""
    return browser, os_


def ua_summary(ua: str) -> str:
    browser, os_ = ua_parts(ua)
    return f"{browser} on {os_}" if os_ else browser
