"""DNS SRV client: crafted responses (compression, loops, truncation, NXDOMAIN, junk)."""

import struct

import pytest

from backend import dnssrv
from backend.dnssrv import DnsError, build_query, parse_response, query_srv

NAME = "_sip._udp.example.com"
QID = 0x1234


def name_wire(name: str) -> bytes:
    return b"".join(bytes([len(x)]) + x.encode() for x in name.split(".")) + b"\x00"


def header(an=1, flags=0x8180, qd=1, qid=QID):
    return struct.pack("!HHHHHH", qid, flags, qd, an, 0, 0)


def question(name=NAME):
    return name_wire(name) + struct.pack("!HH", 33, 1)


def srv_rr(owner: bytes, prio, weight, port, target: bytes, ttl=300):
    rdata = struct.pack("!HHH", prio, weight, port) + target
    return owner + struct.pack("!HHIH", 33, 1, ttl, len(rdata)) + rdata


def test_build_query_and_validation():
    q = build_query(NAME, QID)
    assert q[:2] == b"\x12\x34" and q.endswith(struct.pack("!HH", 33, 1))
    for bad in ("", "a b.example.com", "x\n.example.com", "a" * 64 + ".com", "bad..com"):
        with pytest.raises(ValueError):
            build_query(bad, 1)


def test_plain_response_with_compression_pointer():
    # owner = pointer to the question name (offset 12); target = "sip" + pointer to "example.com" inside the question
    example_off = 12 + len(name_wire("_sip._udp")) - 1
    target = b"\x03sip" + struct.pack("!H", 0xC000 | example_off)
    rr = srv_rr(b"\xc0\x0c", 10, 60, 5070, target, ttl=120)
    ans, trunc = parse_response(header() + question() + rr, QID, NAME)
    assert not trunc
    assert ans.records[0].target == "sip.example.com" and ans.records[0].port == 5070 and ans.ttl == 120


def test_nxdomain_and_nodata_are_empty_answers():
    assert parse_response(header(an=0, flags=0x8183) + question(), QID, NAME)[0].records == ()
    assert parse_response(header(an=0) + question(), QID, NAME)[0].records == ()


def test_root_target_means_no_service():
    rr = srv_rr(b"\xc0\x0c", 0, 0, 0, b"\x00")
    assert parse_response(header() + question() + rr, QID, NAME)[0].records == ()


def test_servfail_raises():
    with pytest.raises(DnsError):
        parse_response(header(an=0, flags=0x8182) + question(), QID, NAME)


def test_truncated_flag_reported():
    _, trunc = parse_response(header(an=0, flags=0x8380) + question(), QID, NAME)
    assert trunc


@pytest.mark.parametrize(
    "mutate",
    [
        lambda m: m[:10],  # short header
        lambda m: m[:2] + b"\x00\x00" + m[4:],  # not a response
        lambda m: b"\xff\xff" + m[2:],  # id mismatch
        lambda m: m[:-3],  # record cut off
        lambda m: m[:6] + b"\xff\xff" + m[8:],  # absurd answer count
    ],
)
def test_malformed_rejected(mutate):
    msg = header() + question() + srv_rr(b"\xc0\x0c", 1, 1, 5060, name_wire("sip.example.com"))
    with pytest.raises(DnsError):
        parse_response(mutate(msg), QID, NAME)


def test_pointer_loop_and_forward_pointer_rejected():
    pos_target = len(header() + question()) + 2 + 10 + 6
    self_ptr = struct.pack("!H", 0xC000 | pos_target)  # the target points at itself
    with pytest.raises(DnsError):
        parse_response(header() + question() + srv_rr(b"\xc0\x0c", 1, 1, 5060, self_ptr), QID, NAME)
    fwd = struct.pack("!H", 0xC000 | (pos_target + 40))
    with pytest.raises(DnsError):
        parse_response(header() + question() + srv_rr(b"\xc0\x0c", 1, 1, 5060, fwd) + b"\x00" * 60, QID, NAME)


def test_pointer_chain_limit():
    # each pointer points at the one before it: a valid (backward) chain, but longer than MAX_POINTERS
    body = b"\x00"
    for i in range(dnssrv.MAX_POINTERS + 2):
        body += struct.pack("!H", 0xC000 | (0 if i == 0 else 1 + 2 * (i - 1)))
    with pytest.raises(DnsError):
        dnssrv._read_name(body, len(body) - 2)


def test_overlong_name_and_bad_label_type():
    with pytest.raises(DnsError):
        dnssrv._read_name((b"\x3f" + b"a" * 63) * 5 + b"\x00", 0)
    with pytest.raises(DnsError):
        dnssrv._read_name(b"\x41" + b"a" * 65 + b"\x00", 0)


def test_question_mismatch_rejected():
    with pytest.raises(DnsError):
        parse_response(header(an=0) + question("_sip._tcp.example.com"), QID, NAME)


def test_record_cap():
    rrs = b"".join(srv_rr(b"\xc0\x0c", i, 1, 5060, name_wire(f"h{i}.example.com")) for i in range(100))
    ans, _ = parse_response(header(an=100) + question() + rrs, QID, NAME)
    assert len(ans.records) == dnssrv.MAX_RECORDS


def test_query_falls_back_to_tcp_on_truncation_and_next_server(monkeypatch):
    monkeypatch.setattr(dnssrv.secrets, "randbelow", lambda n: QID)
    full = header() + question() + srv_rr(b"\xc0\x0c", 1, 1, 5060, name_wire("sip.example.com"))
    calls = []

    def udp(server, q, timeout):
        calls.append(("udp", server))
        if server == "10.0.0.1":
            raise TimeoutError("no answer")
        return header(an=0, flags=0x8380) + question()

    def tcp(server, q, timeout):
        calls.append(("tcp", server))
        return full

    ans = query_srv(NAME, ["10.0.0.1", "10.0.0.2"], udp=udp, tcp=tcp)
    assert ans.records[0].target == "sip.example.com"
    assert calls == [("udp", "10.0.0.1"), ("udp", "10.0.0.2"), ("tcp", "10.0.0.2")]


def test_all_servers_failing_raises():
    def udp(*a):
        raise OSError("down")

    with pytest.raises(DnsError):
        query_srv(NAME, ["10.0.0.1"], udp=udp)


def test_read_nameservers(tmp_path):
    f = tmp_path / "resolv.conf"
    f.write_text(
        "# c\nsearch svc.cluster.local\nnameserver 127.0.0.11\nnameserver fe80::1%eth0\nnameserver junk\n"
        "nameserver 127.0.0.11\nnameserver 10.0.0.1\nnameserver 10.0.0.2\n"
    )
    assert dnssrv.read_nameservers(f) == ["127.0.0.11", "fe80::1", "10.0.0.1"]
    assert dnssrv.read_nameservers(tmp_path / "missing") == ["127.0.0.1"]
