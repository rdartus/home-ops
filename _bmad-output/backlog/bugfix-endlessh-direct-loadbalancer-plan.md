---
ticket: 2
title: 'Expose endlessh through a dedicated MetalLB LoadBalancer'
type: 'bugfix'
created: '2026-11-30'
status: done
route: 'oneshot'
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The endlessh SSH tarpit receives no traffic: its `IngressRouteTCP` is forced into the `network` namespace by the `traefik-resources` Flux Kustomization while the `endlessh` Service lives in `default`, and Traefik forbids cross-namespace references. Even if the route were fixed, Traefik would proxy the TCP stream so endlessh (which has no PROXY protocol support) would only log the Traefik pod IP, making CrowdSec bans useless.

**Approach:** Remove endlessh from Traefik entirely and expose it with its own MetalLB `LoadBalancer` Service on `192.168.1.6:22` (target port 2222) with `externalTrafficPolicy: Local` so real client IPs reach endlessh logs and the existing CrowdSec acquisition. Remove the Traefik `ssh` entrypoint and the broken `IngressRouteTCP`, make the endlessh Flux Kustomization depend on `metallb-resources` instead of Traefik, and apply small hardening (no service account token, resource bounds, `MAXCLIENTS=512`). The home router forward for port 22 must be retargeted to `192.168.1.6` by the user.

</frozen-after-approval>

## Implementation Notes

- `kubernetes/apps/default/endlessh/app/helm-values.yaml`: Service switched to LoadBalancer on 192.168.1.6 (annotation key `metallb.universe.tf/loadBalancerIPs`, consistent with Traefik and CNPG), `externalTrafficPolicy: Local`, port `ssh` 22 -> 2222; `automountServiceAccountToken: false`; env `MAXCLIENTS=512`, `TZ`; requests 5m/16Mi, memory limit 64Mi.
- Removed `kubernetes/apps/network/traefik/resources/endelesshIngressRoute.yaml` and its kustomization entry; removed the Traefik `ssh` entrypoint.
- `kubernetes/apps/default/endlessh/ks.yaml`: dependency `traefik` replaced by `metallb-resources`.
- README MetalLB line updated; Flux graph regeneration (pre-existing pg-restore-test drift) committed separately.
- Verified: rendered app-template 5.3.0 output, `validate-kustomization-paths.sh --all`, `flux-preflight.sh`. 192.168.1.6 did not answer ping or TCP/22 before the change.
- Rollout order: Traefik stops exposing :22 when the change reconciles, so the router forward must be switched from 192.168.1.4:22 to 192.168.1.6:22 right after the push.

## Review Triage Log

- Deprecated linuxserver/endlessh image — medium, real (upstream README) but pre-existing; deferred.
- No container securityContext — medium, real; s6-overlay root needs live testing; deferred. Node default RuntimeDefault seccomp already applies (Talos `defaultRuntimeSeccompProfileEnabled`).
- README says MetalLB exposes one IP; router step undocumented — low, real; patched README line.
- 192.168.1.6 pinned but not reserved — low, real; deferred to MetalLB pool/VIP work.
- Annotation key inconsistent with repo — low, real; patched to `metallb.universe.tf/loadBalancerIPs`.
- No probes — low, pre-existing (app-template defaults); rejected, TCP probe would pollute CrowdSec input.
- Stale commented endlessh Gateway listener in Traefik values / duplicate targetPort help — low; duplicate help trimmed, Gateway comment block left (part of a larger commented example).
- README diff mixes unrelated graph drift — low, real; committed separately.
- Confusing books/paperless dependencies — low, pre-existing; deferred.
- Validation scripts not run — false; both scripts were run and passed.

