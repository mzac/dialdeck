"""Request/response models. Anything that ends up in an Asterisk config file is validated strictly here."""

import ipaddress
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

HOST_RE = re.compile(
    r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)
SIP_USER_RE = re.compile(r"^[A-Za-z0-9._~+\-!$%*]{1,64}$")
DISPLAY_RE = re.compile(r"^[\w .,'()\-]{0,64}$")
USERNAME_RE = re.compile(r"^[a-z0-9._-]{2,32}$")
CODECS = ("ulaw", "alaw", "g722", "opus")


def _host(v: str) -> str:
    v = v.strip().strip("[]")
    if ":" in v:  # only a bare IPv6 literal may contain colons (put ports in the Port field)
        try:
            return str(ipaddress.IPv6Address(v))
        except ValueError:
            raise ValueError("hostname or IP only; put the port in the Port field") from None
    if len(v) > 253 or not HOST_RE.match(v):
        raise ValueError("must be a hostname or IP address")
    return v


def _secret(v: str) -> str:
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError("control characters are not allowed")
    if v != v.strip():
        raise ValueError("leading/trailing spaces are not allowed")
    return v


# ---- auth / users -------------------------------------------------------------------


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    is_disabled: bool
    must_change_password: bool
    last_login_at: datetime | None = None
    lines_total: int | None = None  # only set by GET /api/users
    lines_registered: int | None = None
    totp_enabled: bool = False  # only set by GET /api/users

    model_config = {"from_attributes": True}


class UserCreate(BaseModel):
    username: str
    password: str = Field(min_length=1, max_length=256)
    role: Literal["admin", "user"] = "user"
    must_change_password: bool = False  # ask the user to pick their own password at first sign-in

    @field_validator("username")
    @classmethod
    def _u(cls, v: str) -> str:
        v = v.strip().lower()
        if not USERNAME_RE.match(v):
            raise ValueError("2-32 characters: a-z, 0-9, dot, dash, underscore")
        return v


class UserUpdate(BaseModel):
    role: Literal["admin", "user"] | None = None
    is_disabled: bool | None = None
    password: str | None = Field(default=None, min_length=1, max_length=256)
    must_change_password: bool | None = None


# ---- SIP profiles -------------------------------------------------------------------


class ProfileBase(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    is_default: bool = False
    is_enabled: bool = True
    server_host: str
    server_port: int = Field(default=5060, ge=1, le=65535)
    transport: Literal["udp", "tcp"] = "udp"
    username: str
    auth_username: str = ""
    domain: str = ""
    display_name: str = ""
    codecs: list[Literal["ulaw", "alaw", "g722", "opus"]] = Field(default_factory=lambda: ["ulaw", "alaw"])
    expiry: int = Field(default=3600, ge=60, le=86400)

    @field_validator("server_host")
    @classmethod
    def _sh(cls, v: str) -> str:
        return _host(v)

    @field_validator("domain")
    @classmethod
    def _d(cls, v: str) -> str:
        return _host(v) if v.strip() else ""

    @field_validator("username")
    @classmethod
    def _user(cls, v: str) -> str:
        if not SIP_USER_RE.match(v):
            raise ValueError("letters, digits and . _ ~ + - ! $ % * only")
        return v

    @field_validator("auth_username")
    @classmethod
    def _auser(cls, v: str) -> str:
        if v and not SIP_USER_RE.match(v):
            raise ValueError("letters, digits and . _ ~ + - ! $ % * only")
        return v

    @field_validator("display_name")
    @classmethod
    def _dn(cls, v: str) -> str:
        if not DISPLAY_RE.match(v):
            raise ValueError("letters, digits, spaces and . , ' ( ) - only")
        return v.strip()

    @field_validator("codecs")
    @classmethod
    def _codecs(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("pick at least one codec")
        return list(dict.fromkeys(v))


class ProfileCreate(ProfileBase):
    password: str = Field(min_length=1, max_length=128)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return _secret(v)


class ProfileUpdate(ProfileBase):
    password: str | None = Field(default=None, max_length=128)  # None/"" = keep the saved one

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str | None) -> str | None:
        return _secret(v) if v else None


class ProfileOut(BaseModel):
    """Never includes the SIP password, only whether one is set."""

    id: int
    owner_id: int
    label: str
    is_default: bool
    is_enabled: bool
    server_host: str
    server_port: int
    transport: str
    username: str
    auth_username: str
    domain: str
    display_name: str
    codecs: list[str]
    expiry: int
    has_password: bool
    needs_password: bool = False  # saved password can't be decrypted (SECRET_KEY changed): re-enter it
