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
set `COOKIE_SECURE=true`. It must pass WebSocket upgrades on `/ws-sip` and keep them open for long calls.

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

## Registration problems

The header shows two dots: **this browser → DialDeck** and **DialDeck → your PBX**. **More → Connection status**
shows details.

- Browser dot red: HTTPS/WebSocket problem, or the session expired. Reload the page.
- PBX dot red, *Rejected*: wrong username or password.
- PBX dot yellow, stays *Unregistered*: wrong server/port, the PBX can't be reached, or the PBX doesn't allow this host's IP.

## Kubernetes

Call audio uses a *range* of UDP ports, and Kubernetes Services can't expose port ranges. Two options:

**1. `hostNetwork` (default, `deploy/kubernetes`).** The pod uses the node's network directly, which is the usual way
to run VoIP on Kubernetes. Browsers reach audio on the node's IP. Pin the pod to a node (nodeSelector) if you
forward ports from a router.

```bash
kubectl apply -k deploy/kubernetes
kubectl -n dialdeck create secret generic dialdeck --from-literal=SECRET_KEY="$(openssl rand -base64 48)"
```

**2. LoadBalancer (`deploy/kubernetes-loadbalancer`).** No hostNetwork. A LoadBalancer Service (e.g. MetalLB) lists
all 100 RTP ports. Set `EXTERNAL_IP` in the ConfigMap to the Service's external IP.

```bash
kubectl apply -k deploy/kubernetes-loadbalancer
```

Either way: **one replica only** (`strategy: Recreate`). SQLite and the SIP registrations live in that pod. Edit the
Ingress host and TLS before applying. The manifests run as non-root with a read-only root filesystem.

## Backup

Back up the `/data` volume (database) **and** your `SECRET_KEY` (or `/data/secret.key`). Without the key, saved SIP
passwords can't be decrypted and must be entered again. Asterisk's generated config lives in `/tmp` inside the
container and is rebuilt on every start, so there's nothing to back up there.
