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

Edge charts are versioned `0.1.0-edge.<build>` and run the moving `:edge` tag, so add `--set image.pullPolicy=Always`
to get the newest image whenever the pod restarts. `helm upgrade dialdeck oci://ghcr.io/mzac/charts/dialdeck --devel
--reuse-values` moves to the newest edge chart.

Examples (copy one, edit the IP/host): `aks.yaml`, `eks.yaml`, `gke.yaml`, `talos-metallb.yaml`, `k3s.yaml`,
`nodeport.yaml`, `hostnetwork.yaml`. Each header explains how to reserve the IP.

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
| `image.repository` / `tag` | `ghcr.io/mzac/dialdeck` / chart appVersion (`latest`) | pin a release tag in production |
| `networking.mode` | `loadBalancer` | `nodePort`, `hostNetwork` |
| `networking.service.annotations` / `loadBalancerIP` / `loadBalancerClass` | empty | the static IP goes here |
| `networking.split` | `false` | separate `-sip` and `-rtp` Services (`sipService`, `rtpService`); both must share one IP |
| `networking.externalTrafficPolicy` | `Local` | keeps client source IPs (needed by ICE/RTP) |
| `networking.autoDiscoverExternalIP` | `false` | init container reads the Service address into `EXTERNAL_IP` |
| `networking.maxRtpPorts` | `500` | rendering fails above it |
| `sip.port` | `5060` | SIP_PORT (UDP+TCP) |
| `rtp.start` / `rtp.end` | `10000` / `10039` | 40 ports is about 20 calls; fits AWS NLB's 50-listener quota |
| `externalIP` | empty | must equal the load balancer / node IP |
| `secret.*` | generated `SECRET_KEY` | `existingSecret`, `adminPassword` |
| `persistence.*` | 1Gi RWO PVC | `existingClaim`, `storageClass` |
| `ingress.*` | disabled | see below |
| `cookieSecure`, `forwardedAllowIPs`, `env`, `envFrom` | `true`, empty, `LOG_LEVEL` | env vars lock the matching GUI setting |
| `networkPolicy.*` | disabled | HTTP from the ingress namespace; SIP/RTP from `mediaCIDRs` |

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

## Secrets and backup

`SECRET_KEY` (encrypts saved SIP passwords) is generated on first install and kept across upgrades (`lookup`), and the
Secret survives `helm uninstall`. Back it up:

```bash
kubectl -n dialdeck get secret dialdeck -o jsonpath='{.data.SECRET_KEY}' | base64 -d
kubectl -n dialdeck exec deploy/dialdeck -- python -m backend.cli backup --out /data/backup.tar.gz
```

`helm template` / `--dry-run` cannot see the cluster and show a throwaway key; use `secret.existingSecret` with GitOps.

## Upgrades

`helm upgrade` recreates the pod (Recreate): a short outage and SIP re-registration. Changing `sip.port`, `rtp.*` or
`externalIP` rewrites the Service and restarts the pod. With `autoDiscoverExternalIP` the address is read at pod start,
so delete the pod after a load balancer IP change.

## Validate without a cluster

```bash
helm lint deploy/helm/dialdeck -f deploy/helm/dialdeck/examples/aks.yaml
helm template dialdeck deploy/helm/dialdeck -f deploy/helm/dialdeck/examples/aks.yaml | kubeconform -strict -kubernetes-version 1.30.0 -
```
