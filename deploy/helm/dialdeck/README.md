# DialDeck Helm chart

Runs DialDeck (browser SIP phone, one container) on any Kubernetes >= 1.27: Talos, AKS, EKS, GKE, k3s, bare metal.
Platform differences live only in values (`examples/`), never in the templates.

## Why you need a load balancer IP

The web UI (HTTPS + the `/ws-sip` WebSocket) goes through an **Ingress**. Call audio does not: browsers send RTP
straight to a *range* of UDP ports on DialDeck, and SIP must reach your PBX path. Those must reach the pod directly,
so the chart publishes them with a **LoadBalancer** Service and DialDeck must tell browsers that Service's IP
(`EXTERNAL_IP`). Hence three steps:

1. **Reserve a static IP** on your platform (cloud static IP, Elastic IP, MetalLB pool address).
2. **Set it in values**: the platform's annotation or `loadBalancerIP`, and the same address as `externalIP`
   (or leave `externalIP` empty and set `networking.autoDiscoverExternalIP: true`).
3. **Install.**

## Quick start

The chart is published as an OCI artifact next to the image:

| Channel | Chart | Image it runs |
|---|---|---|
| Stable (from v1.0.0) | `oci://ghcr.io/mzac/charts/dialdeck --version X.Y.Z` | `ghcr.io/mzac/dialdeck:X.Y.Z` |
| Edge (every push to `main`) | `oci://ghcr.io/mzac/charts/dialdeck --devel` | `ghcr.io/mzac/dialdeck:edge` |

```bash
# Grab an example values file and edit the IP/host in it first
curl -fsSLO https://raw.githubusercontent.com/mzac/dialdeck/main/deploy/helm/dialdeck/examples/talos-metallb.yaml

# Edge build (until v1.0.0 is out); for a release use --version X.Y.Z instead of --devel
helm install dialdeck oci://ghcr.io/mzac/charts/dialdeck --devel \
  -n dialdeck --create-namespace -f talos-metallb.yaml

# Or straight from a checkout of this repository
helm install dialdeck ./deploy/helm/dialdeck -n dialdeck --create-namespace -f deploy/helm/dialdeck/examples/talos-metallb.yaml
```

Edge charts are versioned `<chart version>-edge.<build>` and run the moving `:edge` tag. The chart's `appVersion` in this
repository is `edge` (the publish workflow sets the real version for release tags), and with `image.pullPolicy` empty
the moving `latest`/`edge` tags use `Always`, so a pod restart pulls the newest image. `helm upgrade dialdeck oci://ghcr.io/mzac/charts/dialdeck --devel
--reuse-values` moves to the newest edge chart.

Examples (copy one, edit the IP/host): `aks.yaml`, `eks.yaml`, `gke.yaml`, `talos-metallb.yaml`, `k3s.yaml`,
`nodeport.yaml`, `hostnetwork.yaml`, and `gateway-api.yaml` (HTTPRoute instead of an Ingress). Each header explains how to reserve the IP.

| Mode (`networking.mode`) | Pod Security | Use when |
|---|---|---|
| `loadBalancer` (default) | works under `restricted` | you have a load balancer (cloud, MetalLB, Cilium, k3s ServiceLB) |
| `nodePort` | works under `restricted` | no load balancer; RTP range must be inside 30000-32767 |
| `hostNetwork` | needs a `privileged` namespace | simple single-node/LAN setups. **Not for Talos defaults** |

In `loadBalancer`/`nodePort` mode the pod is Pod Security `restricted` compliant (non-root, seccomp RuntimeDefault, no
privilege escalation, all capabilities dropped, read-only root filesystem, no hostPath/hostPort).

## Key values

| Value | Default | Notes |
|---|---|---|
| `image.repository` / `tag` / `digest` | `ghcr.io/mzac/dialdeck` / chart appVersion (`edge` in the repo) / empty | pin a release tag, or add `digest: sha256:...` (renders `repo:tag@digest`, or `repo@digest` without a tag) |
| `image.pullPolicy` | empty | empty = `Always` for the moving `latest`/`edge` tags (without a digest), else `IfNotPresent` |
| `networking.mode` | `loadBalancer` | `nodePort`, `hostNetwork` |
| `networking.service.annotations` / `loadBalancerIP` / `loadBalancerClass` | empty | the static IP goes here |
| `networking.split` | `false` | separate `-sip` and `-rtp` Services (`sipService`, `rtpService`); both must share one IP |
| `networking.sipSourceRanges` | empty | **restrict SIP to your PBX/provider CIDRs.** Applied to the SIP Service (`split: true`) and to the NetworkPolicy; see "Restrict SIP" below |
| `networking.externalTrafficPolicy` | `Local` | keeps client source IPs (needed by ICE/RTP) |
| `networking.autoDiscoverExternalIP` | `false` | init container reads the Service address into `EXTERNAL_IP` |
| `networking.maxRtpPorts` | `500` | rendering fails above it |
| `sip.port` | `5060` | SIP_PORT (UDP+TCP) |
| `rtp.start` / `rtp.end` | `10000` / `10039` | 40 ports is about 20 calls; fits AWS NLB's 50-listener quota |
| `externalIP` | empty | must equal the load balancer / node IP |
| `secret.*` | generated `SECRET_KEY` | `existingSecret` (required for GitOps), `secretKey`, `allowGeneratedKey`, `adminPassword` |
| `persistence.*` | 1Gi RWO PVC | `existingClaim`, `storageClass` |
| `ingress.*` / `httpRoute.*` | disabled | Ingress or Gateway API HTTPRoute, see below |
| `cookieSecure`, `forwardedAllowIPs`, `env`, `envFrom` | `true`, empty, `LOG_LEVEL` | env vars lock the matching GUI setting |
| `networkPolicy.*` | disabled | HTTP from `ingressNamespace`, `gatewayNamespace`, `namespaceSelectors`; SIP only from `networking.sipSourceRanges` (else `mediaCIDRs`); RTP from `mediaCIDRs` + the SIP sources |
| `command` | empty | empty = the image's own CMD (has every uvicorn flag); setting it replaces it |

### Restrict SIP

Only your PBX or SIP provider needs to reach the SIP port; browsers use WebSocket and RTP. An open SIP port lets
anyone on the internet probe the gateway. Set `networking.sipSourceRanges: ["203.0.113.10/32"]` and:

- with `networking.split: true`, the chart applies them as `loadBalancerSourceRanges` on the SIP-only Service while the
  RTP Service (browsers, any address) stays open (both Services must share one external IP, see the values comments);
- with `networkPolicy.enabled: true`, SIP ingress is allowed only from those CIDRs (needs `externalTrafficPolicy: Local`,
  the default, so the client address is preserved);
- the default combined Service cannot limit one port, so use the NetworkPolicy and/or your cloud/host firewall there.

Replicas are fixed at **1** (SQLite and SIP registrations live in the pod; `Recreate` strategy). There is no
`replicaCount`.

## Platform notes

- **AKS**: static public IP in the node resource group; annotation `service.beta.kubernetes.io/azure-load-balancer-ipv4`.
  UDP and mixed protocols are supported.
- **EKS**: UDP needs an NLB via the AWS Load Balancer Controller (`loadBalancerClass: service.k8s.aws/nlb`), Elastic IP
  via `aws-load-balancer-eip-allocations`. An NLB has a default quota of **50 listeners** (one per port), so keep
  `rtp` at <= 40 ports or raise the quota. An Elastic IP cannot be shared by two NLBs: keep the combined Service.
- **GKE**: regional static IP in `loadBalancerIP`; the passthrough Network LB handles UDP.
- **Talos / bare metal**: MetalLB (`metallb.universe.tf/loadBalancerIPs`) or Cilium LB IPAM. Talos enforces Pod Security
  `baseline`, which forbids hostNetwork, hence the LoadBalancer default.
- **k3s**: ServiceLB (klipper) gives the node IP and opens one host port per Service port; keep the range small, or use
  MetalLB for a stable IP.
- `externalTrafficPolicy: Local` makes the cloud health check use the Service's `healthCheckNodePort`; only the node
  running the pod is healthy. That is expected with one replica.

## HTTPS, Ingress and WebSockets

Browsers allow the microphone only on `https://` (or localhost). Enable `ingress` with TLS (cert-manager annotation
`cert-manager.io/cluster-issuer`). `/ws-sip` is a WebSocket: raise proxy timeouts (ingress-nginx
`proxy-read-timeout`/`proxy-send-timeout: "3600"`). Set `forwardedAllowIPs` to the ingress controller's pod CIDR.

### Gateway API (HTTPRoute)

Instead of an Ingress, set `httpRoute.enabled: true`, point `httpRoute.parentRefs` at your Gateway (it provides the HTTPS
listener and certificate) and list `httpRoute.hostnames`; see `examples/gateway-api.yaml`. The chart renders a
`gateway.networking.k8s.io/v1` HTTPRoute to the `http` Service. `/ws-sip` needs no special rule: WebSocket upgrades
pass through Gateway API implementations (reported working with Traefik v3.7, Gateway API v1.6). What can matter is
**idle and request timeouts** for long calls: use `httpRoute.timeouts` (`request: 0s`, Gateway API >= 1.2) or the
implementation's own policy (Envoy Gateway `BackendTrafficPolicy`, Traefik `respondingTimeouts`, ...) so the socket is
not cut. With `networkPolicy.enabled`, add the Gateway's data plane namespace via `networkPolicy.gatewayNamespace`
(or any `namespaceSelectors`). `kubeconform` does not know HTTPRoute: pass a CRD schema location (see below).

## Secrets and backup

`SECRET_KEY` (encrypts saved SIP passwords) is generated on first `helm install` and kept across upgrades (`lookup`),
and the Secret survives `helm uninstall`.

> **GitOps (Argo CD, Flux) and `helm template`: use `secret.existingSecret`.** `lookup` returns nothing when a tool
> only renders the chart, so every render would generate a *new* key: the Secret would be permanently out of sync and
> the next sync would overwrite `SECRET_KEY`, making every saved SIP password undecryptable. The chart therefore
> **refuses to render** with `secret.create=true`, no `secretKey` and no cluster visible. Create the Secret once:
>
> ```bash
> kubectl -n dialdeck create secret generic dialdeck-secret \
>   --from-literal=SECRET_KEY="$(openssl rand -base64 48)"
> # values: secret: { existingSecret: dialdeck-secret }
> ```
>
> A normal `helm install`/`upgrade` against a cluster is unaffected. For throwaway renders (CI lint, previews) set
> `secret.secretKey` to any string of 32+ characters, or `secret.allowGeneratedKey=true`.

Back it up:

```bash
kubectl -n dialdeck get secret dialdeck -o jsonpath='{.data.SECRET_KEY}' | base64 -d
kubectl -n dialdeck exec deploy/dialdeck -- python -m backend.cli backup --out /data/backup.tar.gz
```


## Upgrades

`helm upgrade` recreates the pod (Recreate): a short outage and SIP re-registration. Changing `sip.port`, `rtp.*` or
`externalIP` rewrites the Service and restarts the pod. With `autoDiscoverExternalIP` the address is read at pod start,
so delete the pod after a load balancer IP change.

## Validate without a cluster

```bash
# --set secret.secretKey=...: without a cluster the chart cannot generate/keep a SECRET_KEY (see "Secrets and backup")
helm lint deploy/helm/dialdeck -f deploy/helm/dialdeck/examples/aks.yaml --set secret.secretKey=ci-dummy-key-not-for-production-use
helm template dialdeck deploy/helm/dialdeck -f deploy/helm/dialdeck/examples/aks.yaml --set secret.secretKey=ci-dummy-key-not-for-production-use \
  | kubeconform -strict -kubernetes-version 1.30.0 -
# HTTPRoute (examples/gateway-api.yaml): add the Gateway API CRD schemas
#   kubeconform -strict -schema-location default \
#     -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' ...
```

## Chart changes

**0.2.0**
- `image.digest` (`repo:tag@digest` / `repo@digest`); one image helper for the app and init containers;
  `app.kubernetes.io/version` is the tag without `@digest`, sanitised to a valid label (it used to break every object
  when the digest was put into `image.tag`).
- `secret.create` with no key now **fails to render** when the cluster is not visible (GitOps/`helm template`) instead
  of generating a throwaway key; new `secret.allowGeneratedKey`; documented `secret.existingSecret` for Argo CD/Flux.
- The container no longer overrides the image command in `autoDiscoverExternalIP` mode: the image entrypoint sources
  `/run/dialdeck/env` itself, so `--ws-max-size 65536` and every other CMD flag apply in all modes. `command` is now
  empty by default (set it only to replace the image CMD). Needs an image built from this change (current `edge`).
- `httpRoute.*` (Gateway API), `examples/gateway-api.yaml`, `networkPolicy.gatewayNamespace` / `namespaceSelectors`.
- `appVersion` is `edge` in the repo; `image.pullPolicy` is empty and means `Always` for `latest`/`edge`
  (without a digest), `IfNotPresent` otherwise.
