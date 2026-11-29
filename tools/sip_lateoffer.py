"""A stand-in PBX that sends a late-offer INVITE (no SDP) to a DialDeck line and answers in the ACK.

Some PBXs (seen with Asterisk 16) send the INVITE to a registered line without SDP: DialDeck's Asterisk then puts its
own offer in the 200 OK and gets the answer in the ACK. tools/e2e_lateoffer.py runs this in the demo PBX container's
network namespace (so the request comes from the PBX's address, like the real thing):

    docker run --rm --network container:<pbx> -v $PWD/tools:/tools dialdeck-e2e python /tools/sip_lateoffer.py \
        <line contact URI> [--video vp8|h264|none] [--hold 8]

Prints the SIP exchange and a last line `RESULT: up` (the call stayed up for --hold seconds, then this side hung up),
`RESULT: bye <Reason>` (DialDeck hung up) or `RESULT: failed <status>`. No RTP is sent (DialDeck's PBX leg has no RTP
timeout). Any re-INVITE from DialDeck is answered 200 with the same answer.
"""

import argparse
import random
import re
import socket
import time

ap = argparse.ArgumentParser()
ap.add_argument("uri")
ap.add_argument("--video", default="vp8", choices=("vp8", "h264", "none"))
ap.add_argument("--hold", type=float, default=8)
ap.add_argument("--port", type=int, default=5070)
args = ap.parse_args()

m = re.match(r"sip:[^@]+@([^:;>]+):?(\d+)?", args.uri)
if not m:
    raise SystemExit(f"bad URI {args.uri}")
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("0.0.0.0", args.port))
sock.connect((m[1], int(m[2] or 5060)))
sock.settimeout(1)
me = sock.getsockname()[0]
call_id = f"{random.getrandbits(64):x}@lateoffer"
from_tag = f"{random.getrandbits(32):x}"


def branch() -> str:
    return f"z9hG4bK{random.getrandbits(48):x}"


def send(msg: str) -> None:
    print(">>> " + msg.split("\r\n\r\n")[0].replace("\r\n", "\n    ") + "\n", flush=True)
    sock.send(msg.encode())


def request(method: str, cseq: int, to: str, body: str = "", br: str | None = None) -> str:
    ctype = "Content-Type: application/sdp\r\n" if body else ""
    return (
        f"{method} {args.uri} SIP/2.0\r\nVia: SIP/2.0/UDP {me}:{args.port};rport;branch={br or branch()}\r\n"
        f'From: "Late Offer" <sip:1001@{me}>;tag={from_tag}\r\nTo: {to}\r\nCall-ID: {call_id}\r\n'
        f"CSeq: {cseq} {method}\r\nContact: <sip:1001@{me}:{args.port}>\r\nMax-Forwards: 70\r\n"
        f"Allow: INVITE, ACK, CANCEL, BYE, UPDATE, INFO\r\nUser-Agent: dialdeck-e2e-lateoffer\r\n"
        f"{ctype}Content-Length: {len(body)}\r\n\r\n{body}"
    )


def header(msg: str, name: str) -> str:
    h = re.search(rf"(?im)^{name}:\s*(.*?)\s*$", msg)
    return h[1] if h else ""


def recv() -> str | None:
    try:
        data = sock.recv(65535).decode(errors="replace")
    except socket.timeout:
        return None
    print("<<< " + data.split("\r\n\r\n")[0].replace("\r\n", "\n    ") + "\n", flush=True)
    return data


def reply(req: str, code: str, body: str = "") -> None:
    vias = "\r\n".join(f"Via: {v.strip()}" for v in re.findall(r"(?im)^Via:\s*(.*)$", req))
    ctype = "Content-Type: application/sdp\r\n" if body else ""
    send(
        f"SIP/2.0 {code}\r\n{vias}\r\nFrom: {header(req, 'From')}\r\nTo: {header(req, 'To')}\r\nCall-ID: {call_id}\r\n"
        f"CSeq: {header(req, 'CSeq')}\r\nContact: <sip:1001@{me}:{args.port}>\r\n{ctype}Content-Length: {len(body)}\r\n\r\n{body}"
    )


to = f"<{args.uri.split(';')[0]}>"
inv_branch = branch()
send(request("INVITE", 1, to, br=inv_branch))  # no SDP: the late offer
offer = ""
deadline = time.time() + 60
while time.time() < deadline and not offer:
    data = recv()
    if not data:
        continue
    first = data.split("\r\n", 1)[0]
    if not first.startswith("SIP/2.0"):
        continue
    code = int(first.split()[1])
    if code >= 300:
        send(request("ACK", 1, header(data, "To"), br=inv_branch))
        print(f"RESULT: failed {code}", flush=True)
        raise SystemExit(1)
    if code == 200:
        to = header(data, "To")
        offer = data.split("\r\n\r\n", 1)[1]
if not offer:
    print("RESULT: failed no answer", flush=True)
    raise SystemExit(1)

answer = (
    f"v=0\r\no=- 1 1 IN IP4 {me}\r\ns=lateoffer\r\nc=IN IP4 {me}\r\nt=0 0\r\n"
    "m=audio 15000 RTP/AVP 0 101\r\na=rtpmap:0 PCMU/8000\r\na=rtpmap:101 telephone-event/8000\r\na=fmtp:101 0-16\r\n"
    "a=sendrecv\r\n"
)
want = {"vp8": "VP8", "h264": "H264"}.get(args.video)
for kind in re.findall(r"(?m)^m=(audio|video) ", offer)[1:]:
    pt = re.search(rf"(?m)^a=rtpmap:(\d+) {want}/90000", offer) if want else None
    if kind == "video" and pt:
        answer += f"m=video 15266 RTP/AVP {pt[1]}\r\na=rtpmap:{pt[1]} {want}/90000\r\na=sendrecv\r\n"
    else:
        answer += f"m={kind} 0 RTP/AVP 0\r\n"
send(request("ACK", 1, to, body=answer))  # the answer, in the ACK

end = time.time() + args.hold
while time.time() < end:
    data = recv()
    if not data or data.startswith("SIP/2.0"):
        continue
    method = data.split(" ", 1)[0]
    if method == "ACK":
        continue
    if method == "BYE":
        reply(data, "200 OK")
        print(f"RESULT: bye {header(data, 'Reason') or '-'}", flush=True)
        raise SystemExit(0)
    reply(data, "200 OK", answer if method == "INVITE" else "")
send(request("BYE", 2, to))
print("RESULT: up", flush=True)
