import pytest

from backend import cbor


def test_decodes_the_basics():
    assert cbor.decode(bytes.fromhex("a201020341ff")) == {1: 2, 3: b"\xff"}  # {1: 2, 3: h'ff'}
    assert cbor.decode(bytes.fromhex("2a")) == -11
    assert cbor.decode(bytes.fromhex("1903e8")) == 1000
    assert cbor.decode(bytes.fromhex("63616263")) == "abc"
    assert cbor.decode(bytes.fromhex("83010203")) == [1, 2, 3]
    assert cbor.decode(bytes.fromhex("f5")) is True and cbor.decode(bytes.fromhex("f6")) is None


def test_decode_prefix_reports_the_length():
    value, used = cbor.decode_prefix(bytes.fromhex("a1010200"))
    assert value == {1: 2} and used == 3


@pytest.mark.parametrize(
    "hexdata",
    [
        "",  # empty
        "a1",  # truncated map
        "5a00000010ff",  # byte string longer than the input
        "7f6161ff",  # indefinite-length text
        "9f01ff",  # indefinite-length array
        "a201020102",  # duplicate key
        "a1f50102",  # bool key
        "c101",  # tag
        "f90000",  # float16
        "fb0000000000000000",  # float64
        "f7",  # undefined
        "62c328",  # invalid utf-8
        "810100",  # trailing byte after a complete item
    ],
)
def test_malformed_input_is_refused(hexdata):
    with pytest.raises(cbor.CborError):
        cbor.decode(bytes.fromhex(hexdata))


def test_depth_and_size_limits():
    deep = b"\x81" * (cbor.MAX_DEPTH + 2) + b"\x00"
    with pytest.raises(cbor.CborError):
        cbor.decode(deep)
    ok = b"\x81" * cbor.MAX_DEPTH + b"\x00"
    cbor.decode(ok)
    with pytest.raises(cbor.CborError):
        cbor.decode(b"\x59\x40\x01" + b"\x00" * 0x4001)  # 16 KB + 1 of payload
    huge_claim = b"\x9b" + (2**40).to_bytes(8, "big")
    with pytest.raises(cbor.CborError):
        cbor.decode(huge_claim)  # must not try to allocate or loop
