# Deployment

DialDeck needs two things from the network:

| Port | What | Notes |
|---|---|---|
| `8000/tcp` | Web UI, API and the phone's WebSocket (`/ws-sip`) | Put HTTPS in front of it |
| `10000-10099/udp` | Call audio (RTP) between browsers, DialDeck and your PBX | Must reach the host directly. It doesn't go through the reverse proxy |
| `5060/udp+tcp` | SIP from your PBX (incoming calls) | Publish 1:1 with `SIP_PORT`. Only your PBX needs to reach it; firewall it from everything else |

With Docker bridge networking, set `EXTERNAL_IP` to the host's IP. DialDeck then gives your PBX that address
(not the container's internal one) for both incoming calls and audio. Symptom when it's missing: outgoing calls
work, incoming calls never ring, or calls have no audio.

## HTTPS is required

Browsers only grant microphone access on secure pages (`https://` or `http://localhost`). Use any reverse proxy and
pass `X-Forwarded-Proto` and put the proxy's IP in `FORWARDED_ALLOW_IPS`. DialDeck then marks the session cookie
`Secure` and sends HSTS automatically (`COOKIE_SECURE=true` forces the cookie flag). It must pass WebSocket upgrades on `/ws-sip` and keep them open for long calls.

### Caddy

```
phone.example.com {
    reverse_proxy dialdeck:8000
}
```

### nginx

```nginx
server {
    listen 443 ssl;
    server_name phone.example.com;
    # ssl_certificate ...;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;
    }
}
```

### Traefik (labels)

```yaml
labels:
  - traefik.enable=true
  - traefik.http.routers.dialdeck.rule=Host(`phone.example.com`)
  - traefik.http.routers.dialdeck.tls.certresolver=letsencrypt
  - traefik.http.services.dialdeck.loadbalancer.server.port=8000
```

A self-signed certificate works only after each user accepts the browser warning. Use a real certificate (Let's
Encrypt) or an internal CA your devices trust.

## Hosting under a sub-path

To serve DialDeck at `https://example.com/dialdeck` instead of a dedicated host name, set `BASE_PATH=/dialdeck`
(letters, digits, `.`, `_`, `-`) and, optionally, `PUBLIC_URL=https://example.com/dialdeck` (reserved for upcoming features such as passkeys, QR
and bookmarklet links, webhook payloads; currently unused). The app serves everything (UI, `/api`, `/ws-sip`, the service worker and
the session cookie) under that prefix, so the proxy must **forward the prefix unchanged, not strip it**, and must pass
WebSocket upgrades on `<prefix>/ws-sip`. Visit `https://example.com/dialdeck/` (with the trailing slash). After
changing `BASE_PATH` an old root-scope service worker is unregistered automatically on the next page load. OIDC
users must register the redirect URL `https://example.com/dialdeck/api/auth/oidc/callback`.

A sub-path is not a security boundary: other apps co-hosted on the same origin can script DialDeck (it exposes
`window.dialdeck` hooks and shares cookies and storage with them). Use a dedicated hostname for isolation.

### nginx

```nginx
location /dialdeck/ {
    proxy_pass http://127.0.0.1:8080;   # no URI part: the prefix is passed through
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 3600s;
}
```

### Traefik (labels)

```yaml
labels:
  - traefik.enable=true
  - traefik.http.routers.dialdeck.rule=Host(`example.com`) && PathPrefix(`/dialdeck`)
  - traefik.http.routers.dialdeck.tls.certresolver=letsencrypt
  - traefik.http.services.dialdeck.loadbalancer.server.port=8000
```

(Do not add a StripPrefix middleware.)

### Caddy

```
example.com {
    handle /dialdeck* {
        reverse_proxy dialdeck:8000
    }
}
```

## Running on the same host as a PBX (FreePBX, Asterisk, 3CX…)

This works. DialDeck's Asterisk runs inside the container and its internal ports (HTTP/WebSocket 8088, AMI 5038)
are bound to the container's own loopback, so they don't clash with a PBX on the host. What can clash are the ports
DialDeck **publishes on the host**:

| DialDeck default | Typical PBX on the host | Clash? | What to do |
|---|---|---|---|
| `5060/udp+tcp`: SIP from your PBX | PBX listens on `5060` | **Yes** | Set `SIP_PORT=5070` and publish `5070:5070/udp` + `5070:5070/tcp` |
| `10000-10099/udp`: call audio | Asterisk/FreePBX default RTP `10000-20000` | **Yes**, overlaps | Move DialDeck: `RTP_START=30000`, `RTP_END=30099`, publish `30000-30099:30000-30099/udp` (or shrink the PBX's range) |
| `8080` web | PBX web GUI (80/443, sometimes 8080) | Sometimes | Publish another port, e.g. `8443:8000` behind your proxy |
| internal `8088` / `5038` | FreePBX uses 8088/8089 (WebRTC) and 5038 (AMI) | Only with `network_mode: host` or Kubernetes `hostNetwork` | Set `ASTERISK_HTTP_PORT=18088`, `ASTERISK_AMI_PORT=15038` |

Then:

- In the DialDeck account, use the **host's LAN IP** as the SIP server (not `localhost`/`127.0.0.1`: inside the
  container that's the container itself).
- Set `EXTERNAL_IP` to the same host IP.
- In the PBX, allow the extension to register from the host IP (FreePBX: check the firewall/fail2ban "trusted"
  zone and the extension's *Permit/Deny*). With bridge networking the PBX sees DialDeck's traffic coming from the
  host's IP or the Docker gateway.
- `SIP_PORT`, `RTP_START`/`RTP_END` and `EXTERNAL_IP` can also be changed later from **Settings → Server settings**
  (DialDeck restarts its phone engine when no calls are active).

Example `docker run` next to a FreePBX on the same machine:

```bash
docker run -d --name dialdeck --restart unless-stopped \
  -p 8443:8000 -p 5070:5070/udp -p 5070:5070/tcp -p 30000-30099:30000-30099/udp \
  -e SIP_PORT=5070 -e RTP_START=30000 -e RTP_END=30099 -e EXTERNAL_IP=192.168.1.10 \
  -e SECRET_KEY="$(openssl rand -base64 48)" -v dialdeck-data:/data ghcr.io/mzac/dialdeck:latest
```

## Restrict SIP to your PBX

SIP (`5060/udp+tcp`) is only for your PBX or provider talking to DialDeck; browsers never use it (they use the
WebSocket and the RTP range). An internet-reachable SIP port gets scanned within hours. **Allow it only from the PBX/provider IPs.**

- **Docker / compose:** bind it to one address or filter in the host firewall. Docker bypasses `ufw`/`firewalld`
  INPUT rules for published ports, so use the `DOCKER-USER` chain:
  `iptables -I DOCKER-USER -p udp --dport 5060 ! -s <PBX-IP> -j DROP` (and `-p tcp`). Behind a router, only forward 5060 from the PBX.
  Also publish the web port on `127.0.0.1:8080:8000` when a reverse proxy runs on the same host.
- **Kubernetes (Helm):** set `networking.sipSourceRanges: ["<PBX-IP>/32"]`. With `networking.split: true` they become
  `loadBalancerSourceRanges` on the SIP-only Service while the RTP Service stays open for browsers. With
  `networkPolicy.enabled: true`, SIP ingress is allowed only from those CIDRs. The default combined Service
  carries RTP as well and cannot restrict one port, so combine it with the NetworkPolicy or a cloud firewall.
- **Kustomize / hostNetwork:** SIP is open on the node; restrict it with a node firewall. Prefer the chart.

Compose also runs the container with `read_only: true` (only `/data` and a RAM `/tmp` are writable), no capabilities
and `no-new-privileges`. `docker-compose.demo.yml` is a demo with a known admin password: never expose it.

## NAT and `EXTERNAL_IP`

Browsers send audio straight to DialDeck's UDP ports. DialDeck tells them where using its own IP addresses, plus
`EXTERNAL_IP` if set.

- **Same LAN, Docker on Linux:** usually works without anything set.
- **Browsers on the internet / other networks:** set `EXTERNAL_IP` to the public IP and forward the UDP range to the host.
- **Stubborn networks (hotel Wi-Fi, some mobile carriers):** add a TURN server (`TURN_URL`, `TURN_USERNAME`, `TURN_PASSWORD`).
- **Docker host networking** (`network_mode: host`) avoids Docker's NAT entirely. It's simplest for VoIP, but Asterisk then shares the host's network.

## No audio / one-way audio: check in this order

1. **`EXTERNAL_IP` is wrong or missing** when browsers are outside your LAN.
2. **The UDP range isn't published/forwarded.** It must match `RTP_START`–`RTP_END` exactly, on Docker *and* on your router or firewall.
3. **Restrictive network on the browser side.** Configure TURN.
4. **SIP ALG on your router** is mangling DialDeck → PBX traffic. Turn it off.

Run `docker exec dialdeck ast -rx "core show channels"` during a call, or set `LOG_LEVEL=DEBUG` to see every call
step in `docker logs dialdeck`.

## Video through your PBX

Video is a per-account opt-in (Accounts → Edit → Video calls). DialDeck's Asterisk passes VP8/H.264 through untouched
and never transcodes, so the PBX and the phone at the other end must agree on one of those codecs. What your PBX needs:

- **Allow VP8 (and/or H.264) on both extensions** and allow at least one video stream. Asterisk/FreePBX: `allow=ulaw,
  alaw,vp8,h264` and `max_video_streams=1` (the default) on both PJSIP endpoints; `direct_media=no` is fine.
- **Pass keyframe requests on.** When a picture freezes (a lost packet, a slow device), the receiving browser asks for
  a new keyframe with an RTCP PLI. DialDeck's Asterisk turns it into an RTCP **FIR** towards your PBX, and an Asterisk
  PBX relays that to the sender the same way, so the picture recovers within a second or two (the e2e suite checks
  this through the demo PBX). Asterisk does it out of the box over plain RTP/AVP, as long as RTCP gets through: it uses
  the RTP port + 1 on both sides, so keep the whole UDP range open, not just even ports. For codecs it has no RTCP
  path for (older Asterisk: anything but VP8) it sends a SIP INFO `picture_fast_update` instead, which DialDeck's
  Asterisk also understands. A PBX that drops RTCP and sends no INFO leaves a frozen picture frozen until the sender's next
  keyframe.
- **Late offers are fine.** Some PBXs (seen with Asterisk 16) send the call to DialDeck without SDP and answer in the
  ACK. DialDeck handles that for audio and video; `tools/e2e_lateoffer.py` tests it.
- **No video RTP timeout on the PBX side.** A video stream is silent while the camera is off or when the call was
  answered "audio only". If your PBX hangs up calls with `rtp_timeout`, either raise it well above your longest
  camera-off time or make sure it only applies to audio. (DialDeck itself does not use Asterisk's `rtp_timeout` on
  video accounts: Asterisk times every stream with it and counts no packets on a bundled WebRTC video stream, which hung
  up every video call after 60 s. DialDeck reaps dead browser calls from the audio packet count instead.)

On iPhone/iPad (Safari), **Answer with video** answers first and turns the camera on a moment later: answering with the
camera already on was hung up straight after the answer on iOS. The caller sees your picture about a second later.

Check a call with `docker exec dialdeck ast -rx "core show channel PJSIP/p1-up-..."` (the `NativeFormats` line shows
`vp8` or `h264` on both legs) and `rtcp set debug on` (look for `Received an RTCP Fast Update Request`).

## Registration problems

The header shows two dots: **this browser → DialDeck** and **DialDeck → your PBX**. **Settings → Connection status**
shows details.

- Browser dot red: HTTPS/WebSocket problem, or the session expired. Reload the page.
- PBX dot red, *Rejected*: wrong username or password.
- PBX dot yellow, stays *Unregistered*: wrong server/port, the PBX can't be reached, or the PBX doesn't allow this host's IP.
- **DNS SRV (provider publishes only SRV records):** the Alpine image's Asterisk cannot read nameservers from
  `/etc/resolv.conf` (musl has no glibc resolver state), so it logs *"no local system nameservers configured,
  resorting to system resolution"* at start-up and cannot do SRV/NAPTR lookups itself. DialDeck does the SRV lookup
  instead: when an account's server is a **domain name** and the **Port field is empty**, DialDeck queries
  `_sip._udp.<domain>` (UDP accounts) or `_sip._tcp.<domain>` (TCP accounts) using the nameservers in
  `/etc/resolv.conf` (Docker's `127.0.0.11` and Kubernetes cluster DNS work), picks a target by priority and weight
  (RFC 2782) and sends the account's traffic there through an outbound proxy, while the domain stays in the
  From/To/Request-URI. **Settings > Connection status** (Diagnostics) shows *"Server found via DNS SRV: target:port"*.
  The result is cached for the record's TTL (5 minutes to 1 hour) and looked up again when registration fails; the
  account's config is rewritten only when the answer changes. Without an SRV record the account behaves as before
  (domain on port 5060 through an A/AAAA lookup). An **IP address, or any explicit port, never uses SRV**: type the
  port to pin it. Accounts saved before this feature count as having an explicit port. NAPTR and TLS (`_sips._tcp`)
  are not supported (DialDeck has no TLS SIP transport). SRV targets that resolve to loopback, link-local or
  multicast addresses are ignored. This lookup goes to the system's own resolver, like Asterisk's, and is not an
  outbound HTTP request, so it is not subject to `OUTBOUND_ALLOWED_HOSTS`.
- **Calls from my provider don't arrive (registration is green, the phone never rings):** each account only accepts
  incoming calls from the address(es) its server name resolves to (A/AAAA records, or the SRV target), plus the admin
  setting **Settings > Network & NAT > Trusted upstream networks** (`UPSTREAM_TRUSTED_NETS`, CIDRs or addresses
  separated by commas). Many providers and PBX clusters send calls from addresses other than the one the name
  resolves to, and Docker's userland proxy can show the bridge gateway as the source: add those networks there, e.g.
  `203.0.113.0/24, 198.51.100.7`. The calls are rejected before they reach the dialplan (set `LOG_LEVEL=DEBUG` and look
  for *Not match Endpoint ACL*). A change is picked up within 30 seconds. `0.0.0.0/0` switches the source check off.
  The ACL applies to **every** request on the account's endpoint, not only the first INVITE: a BYE or re-INVITE that
  arrives from another address of the provider's SBC pool is refused too, which can leave a call hanging on the other
  end or lose its audio changes. For SRV accounts all targets of the SRV record are allowed, not only the one in use.
  Refusals in the last hour are listed, per source address, under **Status > Setup checks** (admin) with the advice to add
  that network to *Trusted upstream networks*.
- **"Phone connection refused" / the phone dot stays red behind a reverse proxy:** the phone WebSocket and every
  state-changing API call must come from the same origin as the page. If the proxy rewrites the `Host` header (for
  example to the container name) and DialDeck does not trust it, the browser's `Origin` no longer matches and the
  request is refused (WebSocket close 4403, or HTTP 403 *Cross-site request blocked*). The server log then has a warning
  such as `phone WebSocket refused: Origin='https://dd.example.com' Host='dialdeck:8000' X-Forwarded-Host=None ...`
  listing what it saw. Fix it by keeping the original `Host` on the proxy (`proxy_set_header Host $host;`, Caddy and
  Traefik do), or by setting `PUBLIC_URL` to the public address, and by putting the proxy's IP in
  `FORWARDED_ALLOW_IPS` so `X-Forwarded-Host` is honoured.
- **Caller names:** incoming caller names keep printable ASCII and UTF-8 text (accents, other scripts) but lose
  control characters (bytes 0x00-0x1F and 0x7F), and numbers are reduced to `0-9 A-Z a-z + * # . _ -`, before
  anything else sees them (a caller can otherwise smuggle line breaks into the phone server's events).
- **Call forwarding by the PBX (SIP 3xx / Diversion):** DialDeck never follows a redirect (`Dial(...,i)`), so a PBX
  that answers with *302 Moved* ends the call instead of forwarding it; forward on the PBX side (it then sends a new
  call). DialDeck also no longer sends a `Diversion` header upstream (`send_diversion=no`).
- The browser leg (`pN-web`) only accepts SIP from the local app (127.0.0.1), never from the network.

## Kubernetes

Use the **Helm chart** in `deploy/helm/dialdeck` (recommended; details in its [README](../deploy/helm/dialdeck/README.md)).
It runs on Talos, AKS, EKS, GKE, k3s and bare metal with only values changed; per-platform files are in
`deploy/helm/dialdeck/examples/`.

**Why a load balancer IP?** The web UI (HTTPS and the `/ws-sip` WebSocket) goes through an Ingress. Call audio does
not: browsers send RTP straight to a *range* of UDP ports on DialDeck, and SIP must reach the pod directly. Kubernetes
Services can't expose port ranges, so the chart lists every port in a **LoadBalancer** Service, and DialDeck must tell
browsers that Service's IP (`EXTERNAL_IP`). The default `networking.mode: loadBalancer` also runs under Pod Security
`restricted` (Talos enforces `baseline` by default, which forbids `hostNetwork`).

1. **Reserve a static IP** on your platform (AKS static public IP, EKS Elastic IP, GKE regional static IP, a free
   address in your MetalLB/Cilium pool).
2. **Put it in values**: the platform annotation or `loadBalancerIP` under `networking.service`, plus the same address
   as `externalIP`. Or leave `externalIP` empty and set `networking.autoDiscoverExternalIP: true`: an init container
   reads the Service's address and starts the app with `EXTERNAL_IP` set (a small namespaced Role allows it).
3. **Install**:

```bash
# Published chart (edge until v1.0.0; then --version X.Y.Z). Or use ./deploy/helm/dialdeck from a checkout.
helm install dialdeck oci://ghcr.io/mzac/charts/dialdeck --devel -n dialdeck --create-namespace \
  -f talos-metallb.yaml      # copy from deploy/helm/dialdeck/examples/: aks / eks / gke / k3s / nodeport / hostnetwork
kubectl -n dialdeck get svc dialdeck-rtp                   # wait for EXTERNAL-IP
```

| Platform | Static IP via | Notes |
|---|---|---|
| AKS | `service.beta.kubernetes.io/azure-load-balancer-ipv4` | UDP and mixed TCP/UDP fine |
| EKS | AWS Load Balancer Controller NLB, `aws-load-balancer-eip-allocations` | NLB quota is 50 listeners: the default RTP range is 40 ports (about 20 calls); raise the quota before widening |
| GKE | `loadBalancerIP` (regional static IP) | passthrough Network LB |
| Talos / bare metal | MetalLB `metallb.universe.tf/loadBalancerIPs`, or Cilium LB IPAM | no listener limit: use 100 ports |
| k3s | ServiceLB gives the node IP (autodiscovery finds it), or MetalLB | ServiceLB opens a host port per entry |
| no LB at all | `networking.mode: nodePort`, RTP range inside 30000-32767 | `externalIP` = a node IP |
| single host/LAN | `networking.mode: hostNetwork` | **needs a namespace labelled `pod-security.kubernetes.io/enforce=privileged`; not for Talos defaults** |

Details worth knowing:

- `externalTrafficPolicy: Local` (default) preserves client source IPs for ICE/RTP; cloud health checks then use the
  Service's health-check node port, so only the node running the pod is healthy. That is expected with one replica.
- RTP range: `rtp.start`/`rtp.end` default to 10000-10039 (about 20 simultaneous calls). Rendering fails above
  `networking.maxRtpPorts` (500).
- Some platforms won't mix TCP and UDP in one load balancer: set `networking.split: true` for separate `-sip` and
  `-rtp` Services. Both **must** end up on the same IP (MetalLB `allow-shared-ip`, the same Azure/GCP static IP).
- Ingress: enable `ingress` with TLS (cert-manager `cert-manager.io/cluster-issuer`). Browsers allow the microphone
  only over HTTPS. Raise proxy timeouts for `/ws-sip` (ingress-nginx `proxy-read-timeout: "3600"`) and set
  `forwardedAllowIPs` to the ingress controller's pod CIDR.
- **One replica only** (`Recreate` strategy): SQLite and the SIP registrations live in the pod. The chart has no
  `replicaCount`.
- `SECRET_KEY` is generated on first `helm install` and kept across upgrades (via `lookup`); back it up (see the chart
  README and below). **With Argo CD, Flux or any tool that only renders the chart (`helm template`), use
  `secret.existingSecret`**: `lookup` sees nothing there, so every render would generate a new key, overwrite it on
  every sync and break all saved SIP passwords (the chart now refuses to render in that case). Create it once:
  `kubectl -n dialdeck create secret generic dialdeck-secret --from-literal=SECRET_KEY="$(openssl rand -base64 48)"`,
  then `secret.existingSecret: dialdeck-secret`.
- Gateway API instead of an Ingress: `httpRoute.enabled` + `httpRoute.parentRefs` (`examples/gateway-api.yaml`);
  `/ws-sip` needs nothing special beyond idle/request timeouts for long calls. NetworkPolicy:
  `networkPolicy.gatewayNamespace`.
- Pin by digest with `image.digest: sha256:...` (optionally with `image.tag`). With an empty `image.pullPolicy`,
  `latest`/`edge` are pulled `Always`, fixed tags and digests `IfNotPresent`.

The older kustomize manifests are still available: `kubectl apply -k deploy/kubernetes` (hostNetwork) or
`deploy/kubernetes-loadbalancer` (LoadBalancer with the RTP ports listed); create the `dialdeck` Secret yourself.
They suit clusters that allow `hostNetwork`. Edit the Ingress host and TLS before applying.

## Backup

```bash
docker exec dialdeck python -m backend.cli backup --out /data/backup.tar.gz
docker exec dialdeck python -m backend.cli restore /path/to/backup.tar.gz   # with DialDeck stopped
```

The archive has a consistent copy of the database, `secret.key`, the push (VAPID) key and a manifest. Admins can
also download an encrypted copy over HTTP if you set `ADMIN_BACKUP_HTTP=true` (off by default; see
[security.md](security.md)). Add `--passphrase` (or `BACKUP_PASSPHRASE`) to the CLI to encrypt it too. **It contains the encryption key, so it exposes every saved SIP
password: store it like a password vault.** If you set `SECRET_KEY` in the environment, it is not in the archive;
back that value up separately, since without it saved SIP passwords can't be decrypted. Asterisk's generated config
lives in `/tmp` inside the container and is rebuilt on every start, so there's nothing to back up there. In
Kubernetes use `--passphrase` and delete the archive from the pod after copying it (the chart's `NOTES.txt` shows
the commands). Pre-upgrade copies `dialdeck.db.bak-v*` in `/data` are limited to the newest two.
Details in [security.md](security.md).

## Health checks and image tags

`/health` is plain liveness. `/ready` also checks SQLite and Asterisk and returns 503 naming the failing check; the
Docker `HEALTHCHECK` and the Kubernetes readiness probe use it. Run `ghcr.io/mzac/dialdeck:latest` for tagged
releases, or `:edge` to follow `main` (`:X.Y.Z` and `:sha-xxxxxxx` pin an exact build).

## Single sign-on

Forward-auth header sign-in (Authelia, Authentik, oauth2-proxy) and OIDC are configured with environment variables.
See [security.md](security.md). For header auth, set `AUTH_PROXY_HEADER` and `AUTH_PROXY_TRUSTED_IPS` (your proxy's IPs, never `*`) and make sure only your proxy can reach
port 8000 and that it strips client-supplied copies of the header.
