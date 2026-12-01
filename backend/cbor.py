"""Minimal CBOR decoder for WebAuthn (attestation objects and COSE keys). Decode only; no encoder.

Strict on purpose: major types 0-5 and 7 (false/true/null only), definite lengths only, nesting depth <= MAX_DEPTH,
input <= MAX_BYTES, map keys must be int/str/bytes and unique, no floats, no tags, no indefinite lengths.
Anything else raises CborError.
"""

MAX_BYTES = 16 * 1024
MAX_DEPTH = 6


class CborError(ValueError):
    pass


def _head(data: bytes, pos: int) -> tuple[int, int, int]:
    """(major type, argument, new position)."""
    if pos >= len(data):
        raise CborError("truncated")
    ib = data[pos]
    major, info = ib >> 5, ib & 0x1F
    pos += 1
    if info < 24:
        return major, info, pos
    if info in (24, 25, 26, 27):
        n = 1 << (info - 24)
        if pos + n > len(data):
            raise CborError("truncated")
        return major, int.from_bytes(data[pos : pos + n], "big"), pos + n
    raise CborError("indefinite or reserved length")


def _item(data: bytes, pos: int, depth: int):
    if depth > MAX_DEPTH:
        raise CborError("too deeply nested")
    major, arg, pos = _head(data, pos)
    if major == 0:
        return arg, pos
    if major == 1:
        return -1 - arg, pos
    if major in (2, 3):
        if arg > len(data) - pos:
            raise CborError("truncated")
        raw = bytes(data[pos : pos + arg])
        pos += arg
        if major == 2:
            return raw, pos
        try:
            return raw.decode("utf-8"), pos
        except UnicodeDecodeError as e:
            raise CborError("bad utf-8") from e
    if major == 4:
        if arg > len(data) - pos:  # every element takes at least one byte
            raise CborError("truncated")
        out = []
        for _ in range(arg):
            v, pos = _item(data, pos, depth + 1)
            out.append(v)
        return out, pos
    if major == 5:
        if arg > (len(data) - pos) // 2:
            raise CborError("truncated")
        m: dict = {}
        for _ in range(arg):
            k, pos = _item(data, pos, depth + 1)
            if not isinstance(k, (int, str, bytes)) or isinstance(k, bool):
                raise CborError("unsupported map key")
            if k in m:
                raise CborError("duplicate map key")
            m[k], pos = _item(data, pos, depth + 1)
        return m, pos
    if major == 7:
        if arg == 20:
            return False, pos
        if arg == 21:
            return True, pos
        if arg == 22:
            return None, pos
    raise CborError("unsupported type")


def decode_prefix(data: bytes) -> tuple[object, int]:
    """Decode the first item of `data` and return (value, bytes consumed). authData embeds a COSE key followed by
    optional extension data, so the caller needs to know where the key ends."""
    if len(data) > MAX_BYTES:
        raise CborError("too large")
    return _item(bytes(data), 0, 0)


def decode(data: bytes):
    value, used = decode_prefix(data)
    if used != len(data):
        raise CborError("trailing bytes")
    return value
