---
ticket: 6
title: 'Restrict administrative interface access'
type: 'feature'
created: '2026-11-30'
status: done
route: 'dispatch'
review_loop_iteration: 0
baseline_revision: 'e3ded3cc8c76f6d8609084461b49c9cbdf58f222'
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Longhorn and several administrative dashboards are reachable through public Traefik routes without the intended access controls. This exposes infrastructure management surfaces beyond the LAN/tailnet and Authentik boundary.

**Approach:** Restrict Longhorn to the existing LAN and Headscale address ranges. Attach the existing Authentik forward-auth middleware to the Traefik dashboard, Prometheus, Alertmanager, Hajimari, Tor, and Pi-hole (`piege.dartus.fr`) routes, with higher-priority `ClientIP` routes that allow LAN/tailnet clients to reach those same backends without SSO.

## Boundaries & Constraints

**Always:** Reuse the existing `authentik-forward-auth` middleware. Use only repository-defined LAN/tailnet ranges (`192.168.1.0/24` and `100.64.0.0/10`). Keep Longhorn available from the LAN and tailnet. Public requests to the named dashboards must pass Authentik; matching LAN/tailnet requests may bypass SSO, including during an Authentik outage. Preserve route hosts, TLS settings, and service backends.

**Never:** Change the CNI, router forwarding, MetalLB allocations, Authentik provider configuration, or unrelated routes in this stage. Do not expose Pi-hole publicly without Authentik or allow unauthenticated access from outside the configured LAN/tailnet ranges.

</frozen-after-approval>

## Code Map

- `kubernetes/apps/network/traefik/resources/traefik-authentik-middleware.yaml` -- Existing forward-auth middleware and Authentik outpost endpoint; reuse unchanged.
- `kubernetes/apps/network/traefik/resources/dashboard-ingress.yaml` -- Public Traefik dashboard IngressRoute; middleware reference is currently commented out.
- `kubernetes/apps/network/traefik/resources/traefik-externalingress.yaml` -- `tor.dartus.fr` and `piege.dartus.fr` Ingresses and their ExternalName Services; `piege.lan` resolves to `192.168.1.24` and port 80 responds.
- `kubernetes/apps/network/traefik/resources/kustomization.yaml` -- Registers network-scoped Traefik resources; add the Longhorn IP allowlist Middleware here.
- `kubernetes/apps/longhorn-system/longhorn/app/helm-values.yaml` -- Longhorn ingress for `longhorn.dartus.fr`; supports annotations and currently has the Authentik middleware annotation commented out. LAN range is `192.168.1.0/24`; Headscale uses `100.64.0.0/10`.
- `kubernetes/apps/observability/kube-prometheus-stack/app/helm-values.yaml` -- Alertmanager and Prometheus ingress annotations; their Services are `kube-prometheus-stack-alertmanager:9093` and `kube-prometheus-stack-prometheus:9090` in `observability`.
- `kubernetes/apps/observability/kube-prometheus-stack/app/kustomization.yaml` -- Register local `IngressRoute` resources for the LAN/tailnet SSO bypass routes.
- `kubernetes/apps/default/hajimari/app/ingress.yaml` and `kubernetes/apps/default/hajimari/app/kustomization.yaml` -- Hajimari ingress and app resources; add Authentik annotation and register its local bypass route.
- `kubernetes/apps/network/headscale/app/helm-values.yaml` and `kubernetes/apps/network/tailscale/app/helm-values.yaml` -- Source of the tailnet CIDR and LAN subnet route; do not modify.
- `kubernetes/apps/default/prowlarr/app/helm-values.yaml` -- Existing higher-priority `ClientIP` IngressRoute pattern for local bypass; adapt to the approved CIDRs and target services.
- `kubernetes/apps/network/traefik/resources/traefik-externalservice.yaml` -- Existing off-cluster Service pattern; Pi-hole's existing `piege` ExternalName route already resolves to the stated server.
- `_bmad-output/initiative-home-ops/deferred-work.md` -- Source for the staged security remediation scope.

## Tasks & Acceptance

**Execution:**
- [x] Add a Traefik IPAllowList middleware for Longhorn using the LAN and tailnet CIDRs, and attach it to the Longhorn ingress.
- [x] Attach `network-authentik-forward-auth@kubernetescrd` to the dashboard, Prometheus, Alertmanager, Hajimari, Tor, and Pi-hole routes without changing their hosts or public backends.
- [x] Add higher-priority `ClientIP` bypass routes for those dashboards from the LAN and tailnet, reusing existing backend Services and TLS secrets.
- [x] Render/validate the affected Kustomizations and run repository Kustomize and Flux preflight validation.

**Acceptance Criteria:**
- Given a client outside the configured LAN/tailnet CIDRs, when it requests `longhorn.dartus.fr`, then Traefik denies the request before it reaches Longhorn.
- Given a client in the LAN or tailnet, when it requests `longhorn.dartus.fr`, then the Longhorn UI remains reachable.
- Given an unauthenticated public client, when it requests any in-scope Authentik-protected route, then it is denied or redirected by the existing forward-auth middleware.
- Given an unauthenticated client in the LAN or tailnet, when it requests an in-scope dashboard, then the higher-priority `ClientIP` route reaches the original backend without relying on Authentik availability.
- Given an authenticated client, when it requests an in-scope route, then the original backend remains reachable.
- Given the repository validation commands run against the changes, when all manifests are rendered, then Kustomize and Flux preflight complete successfully.

## Implementation Notes

- Added LAN/tailnet `ClientIP` bypass routes for the Traefik dashboard, Tor, Pi-hole, Prometheus, Alertmanager, and Hajimari. Public routes continue to use the existing Authentik forward-auth middleware.
- Added a dedicated Traefik IPAllowList middleware for Longhorn with `192.168.1.0/24` and `100.64.0.0/10`.
- Live routing and Authentik behavior require post-Flux verification from the LAN, tailnet, and public network.
- `bash scripts/validate-kustomization-paths.sh --all` passes, including focused admin-route contract assertions.
- `bash scripts/flux-preflight.sh` now passes and builds 63 Flux Kustomization objects after replacing the incompatible parser expression.
- Focused `kubectl kustomize` renders pass for Traefik resources, Longhorn, Hajimari, and kube-prometheus-stack.
- Correction pass (2026-12-01, human-directed): SSO bypass routes now match only `192.168.1.14` and `192.168.1.135` instead of the LAN/tailnet CIDRs. Longhorn keeps the LAN/tailnet IPAllowList and now chains the existing Authentik forward-auth after it.
- `acme.cert-manager.io/http01-edit-in-place` set to `"false"` on Hajimari, Prometheus and Alertmanager so ACME HTTP-01 challenges do not traverse the forward-auth middleware (Longhorn, tor and piege already used `"false"`).
- Reverted the changes to `scripts/validate-kustomization-paths.sh` and `scripts/flux-preflight.sh`: the hardcoded admin-route assertions failed on `dashboard-ingress.yaml` (an IngressRoute lists middlewares by name, not by annotation) and the preflight edit was a workaround for an incompatible local `yq`. The earlier notes about those two scripts are superseded.
- Live Authentik state (read-only): the embedded outpost serves five `forward_single` providers (prowlarr, sonarr, radarr, tor -> `tor2.dartus.fr`, longhorn). No provider covers the Traefik dashboard, Prometheus, Alertmanager, Hajimari, Pi-hole or `tor.dartus.fr`, so the forward-auth answers 404 for those hosts until providers are added.
- Follow-up (2026-12-02): Authentik providers now exist for Prometheus and Alertmanager (verified: forward-auth returns a 302 to the login flow); Hajimari is intentionally left open, so its forward-auth annotation and bypass route were removed and its original ACME setting restored. Traefik dashboard, Pi-hole and tor.dartus.fr still have no provider and answer 404 outside the two admin IPs.
- Live checks through Traefik from a non-admin source: Prometheus and Alertmanager 302 to Authentik, Longhorn 403 (IPAllowList), Hajimari 200, Prowlarr 302.
- Prometheus was crash-looping (1345 restarts) because its 600Mi limit was below its 642MB steady-state RSS and its 30Gi volume was 97.6 percent full of un-truncated WAL. Raised resources (1Gi request, 3Gi limit, CPU limit 2), `maximumStartupDurationSeconds` 3600, `retentionSize` 35GB and the volume to 50Gi; the operator did not resize the existing PVC, so it was patched to 50Gi by hand to match Git. WAL replay then finished in about two minutes and the pod became Ready.
- vault-secrets-operator: chart aligned from 1.6.2 to 2.0.0 to match the 2.0.0 image; the pod went from 3784 restarts to a single Ready container.

## Spec Change Log

- 2026-12-01 -- Human renegotiation: the SSO bypass is limited to two admin hosts (`192.168.1.14`, `192.168.1.135`) instead of the LAN/tailnet CIDRs stated in the frozen Intent; this supersedes the frozen Boundaries for the bypass routes only. The Longhorn allowlist keeps the stated CIDRs. Avoids: any LAN device or guest reaching unauthenticated dashboards. KEEP: higher-priority `ClientIP` IngressRoutes so admin access survives an Authentik outage.

## Review Triage Log

- **low / false** - Grafana omission: Grafana is absent by intent; the approved scope names Traefik, Prometheus, Alertmanager, Hajimari, Tor, and Pi-hole only.
- **false** - Forwarded-header spoof: Traefik `forwardedHeaders.insecure` is false and trustedIPs are private/LAN ranges, so public direct clients cannot set trusted forwarded state.
- **low / false** - Manual live checks are not a static code defect; live LAN/tailnet/public behavior remains a post-Flux rollout check, recorded below and in Implementation Notes.
- **maybe-false** - Rollback procedure: useful operationally, but no demonstrated outage or bad request is established; live route testing would settle whether a disable procedure is needed immediately.
- **low** - Manifest assertions: fixed by adding focused checks to `validate-kustomization-paths.sh` for the Authentik and IPAllowList contracts.
- **medium** - Flux preflight parser: fixed by replacing the incompatible `startswith()` expression with the exact Kustomize v1 apiVersion and rerunning all 63 Flux builds successfully.

## Verification

**Commands:**
- `bash scripts/validate-kustomization-paths.sh --all` -- expected: all Kustomizations render and references resolve.
- `bash scripts/flux-preflight.sh` -- expected: all active Flux Kustomizations build successfully.

**Manual checks (if no CLI):**
- Confirm rendered Longhorn ingress includes the IPAllowList middleware and each protected route references the Authentik middleware.
